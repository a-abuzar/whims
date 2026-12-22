"""Thread-safe SQLite storage for Whims cache, history, vault, reviews, and settings."""

from __future__ import annotations

import csv
import io
import json
import sqlite3
import threading
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from .config import get_database_path
from .logger import log
from .models import (
    AppSettings,
    Collection,
    DailyStats,
    HistoryItem,
    SavedWord,
    WordEntry,
    utc_now_iso,
)

SCHEMA_VERSION = 1

DEFAULT_COLLECTIONS: list[tuple[str, str, str]] = [
    ("Favorites", "#A78BFA", "Words worth keeping close"),
    ("Reading", "#38BDF8", "Discovered while reading books & articles"),
    ("Writing", "#34D399", "Sharp words to weave into your prose"),
]


def _parse_iso(ts: str) -> datetime:
    try:
        dt = datetime.fromisoformat(ts)
        return dt if dt.tzinfo else dt.replace(tzinfo=UTC)
    except ValueError:
        return datetime.now(UTC)


class WhimsStore:
    """Thread-safe local SQLite repository for Whims."""

    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = db_path or get_database_path()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(
            str(self.db_path),
            check_same_thread=False,
            timeout=10.0,
        )
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL;")
            self._conn.execute("PRAGMA foreign_keys=ON;")
            self._conn.execute("PRAGMA busy_timeout=5000;")
            self._init_schema()

    def _init_schema(self) -> None:
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS meta (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS entries_cache (
                word_key TEXT PRIMARY KEY,
                word TEXT NOT NULL,
                payload TEXT NOT NULL,
                source TEXT NOT NULL,
                enriched INTEGER NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_cache_word
                ON entries_cache(word COLLATE NOCASE);

            CREATE TABLE IF NOT EXISTS collections (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE COLLATE NOCASE,
                accent TEXT NOT NULL DEFAULT '#A78BFA',
                description TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS saved_words (
                word_key TEXT PRIMARY KEY,
                word TEXT NOT NULL,
                summary TEXT NOT NULL DEFAULT '',
                part_of_speech TEXT NOT NULL DEFAULT '',
                phonetic TEXT NOT NULL DEFAULT '',
                collection_id INTEGER REFERENCES collections(id) ON DELETE SET NULL,
                note TEXT NOT NULL DEFAULT '',
                mastered INTEGER NOT NULL DEFAULT 0,
                interval_days INTEGER NOT NULL DEFAULT 0,
                ease_factor REAL NOT NULL DEFAULT 2.5,
                repetitions INTEGER NOT NULL DEFAULT 0,
                next_review_at TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_saved_next_review
                ON saved_words(next_review_at);

            CREATE TABLE IF NOT EXISTS history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                word_key TEXT NOT NULL UNIQUE,
                word TEXT NOT NULL,
                summary TEXT NOT NULL DEFAULT '',
                part_of_speech TEXT NOT NULL DEFAULT '',
                source_app TEXT NOT NULL DEFAULT '',
                lookup_count INTEGER NOT NULL DEFAULT 1,
                looked_up_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_history_time
                ON history(looked_up_at DESC);

            CREATE TABLE IF NOT EXISTS daily_activity (
                day TEXT PRIMARY KEY,
                lookup_count INTEGER NOT NULL DEFAULT 0,
                review_count INTEGER NOT NULL DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            """
        )
        now = utc_now_iso()
        self._conn.execute(
            "INSERT OR REPLACE INTO meta(key, value) VALUES ('schema_version', ?)",
            (str(SCHEMA_VERSION),),
        )
        for name, accent, desc in DEFAULT_COLLECTIONS:
            self._conn.execute(
                """
                INSERT OR IGNORE INTO collections(name, accent, description, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (name, accent, desc, now),
            )
        self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # ------------------------------------------------------------------
    # Dictionary entry cache
    # ------------------------------------------------------------------
    def get_cached_entry(self, word: str) -> WordEntry | None:
        key = word.strip().lower()
        if not key:
            return None
        with self._lock:
            row = self._conn.execute(
                "SELECT payload FROM entries_cache WHERE word_key = ?",
                (key,),
            ).fetchone()
        if not row:
            return None
        try:
            return WordEntry.from_json(row["payload"])
        except (ValueError, json.JSONDecodeError) as exc:
            log.warning(f"Corrupt cache entry removed: {exc}")
            with self._lock:
                self._conn.execute("DELETE FROM entries_cache WHERE word_key = ?", (key,))
                self._conn.commit()
            return None

    def put_cached_entry(self, entry: WordEntry) -> None:
        if not entry.word or not entry.found:
            return
        key = entry.word.strip().lower()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO entries_cache(word_key, word, payload, source, enriched, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(word_key) DO UPDATE SET
                    word = excluded.word,
                    payload = excluded.payload,
                    source = excluded.source,
                    enriched = excluded.enriched,
                    updated_at = excluded.updated_at
                """,
                (
                    key,
                    entry.word,
                    entry.to_json(),
                    entry.source,
                    1 if entry.enriched else 0,
                    entry.updated_at or utc_now_iso(),
                ),
            )
            self._conn.commit()

    def search_cached_words(self, prefix: str, limit: int = 8) -> list[str]:
        q = prefix.strip().lower()
        if not q:
            return []
        escaped = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT word FROM entries_cache
                WHERE word_key LIKE ? ESCAPE '\\'
                ORDER BY enriched DESC, length(word) ASC, word ASC
                LIMIT ?
                """,
                (f"{escaped}%", limit),
            ).fetchall()
        return [str(r["word"]) for r in rows]

    def clear_cache(self) -> int:
        with self._lock:
            cur = self._conn.execute("DELETE FROM entries_cache")
            self._conn.commit()
            return cur.rowcount

    # ------------------------------------------------------------------
    # History & daily stats
    # ------------------------------------------------------------------
    def record_lookup(self, entry: WordEntry, source_app: str = "") -> None:
        if not entry.word or not entry.found:
            return
        key = entry.word.strip().lower()
        now = utc_now_iso()
        today = date.today().isoformat()
        summary = entry.primary_definition[:220]
        pos = entry.primary_pos
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO history(word_key, word, summary, part_of_speech, source_app, lookup_count, looked_up_at)
                VALUES (?, ?, ?, ?, ?, 1, ?)
                ON CONFLICT(word_key) DO UPDATE SET
                    word = excluded.word,
                    summary = excluded.summary,
                    part_of_speech = excluded.part_of_speech,
                    source_app = CASE WHEN excluded.source_app != '' THEN excluded.source_app ELSE history.source_app END,
                    lookup_count = history.lookup_count + 1,
                    looked_up_at = excluded.looked_up_at
                """,
                (key, entry.word, summary, pos, source_app.strip()[:64], now),
            )
            self._conn.execute(
                """
                INSERT INTO daily_activity(day, lookup_count, review_count)
                VALUES (?, 1, 0)
                ON CONFLICT(day) DO UPDATE SET
                    lookup_count = lookup_count + 1
                """,
                (today,),
            )
            self._conn.commit()

    def get_history(self, query: str = "", limit: int = 120) -> list[HistoryItem]:
        q = query.strip().lower()
        with self._lock:
            if q:
                escaped = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
                rows = self._conn.execute(
                    """
                    SELECT id, word, summary, part_of_speech, source_app, lookup_count, looked_up_at
                    FROM history
                    WHERE word_key LIKE ? ESCAPE '\\' OR lower(summary) LIKE ? ESCAPE '\\'
                    ORDER BY looked_up_at DESC, id DESC
                    LIMIT ?
                    """,
                    (f"%{escaped}%", f"%{escaped}%", limit),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    """
                    SELECT id, word, summary, part_of_speech, source_app, lookup_count, looked_up_at
                    FROM history
                    ORDER BY looked_up_at DESC, id DESC
                    LIMIT ?
                    """,
                    (limit,),
                ).fetchall()
        return [
            HistoryItem(
                id=int(r["id"]),
                word=str(r["word"]),
                summary=str(r["summary"]),
                part_of_speech=str(r["part_of_speech"]),
                source_app=str(r["source_app"]),
                lookup_count=int(r["lookup_count"]),
                looked_up_at=str(r["looked_up_at"]),
            )
            for r in rows
        ]

    def delete_history_item(self, word: str) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM history WHERE word_key = ?", (word.strip().lower(),))
            self._conn.commit()

    def clear_history(self) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM history")
            self._conn.commit()

    def get_stats(self) -> DailyStats:
        today = date.today().isoformat()
        now_iso = utc_now_iso()
        with self._lock:
            row_today = self._conn.execute(
                "SELECT lookup_count FROM daily_activity WHERE day = ?",
                (today,),
            ).fetchone()
            lookups_today = int(row_today["lookup_count"]) if row_today else 0
            total_lookups = int(
                self._conn.execute("SELECT COALESCE(SUM(lookup_count), 0) AS c FROM history").fetchone()["c"]
            )
            saved_count = int(self._conn.execute("SELECT COUNT(*) AS c FROM saved_words").fetchone()["c"])
            mastered_count = int(
                self._conn.execute("SELECT COUNT(*) AS c FROM saved_words WHERE mastered = 1").fetchone()["c"]
            )
            due_reviews = int(
                self._conn.execute(
                    "SELECT COUNT(*) AS c FROM saved_words WHERE mastered = 0 AND next_review_at <= ?",
                    (now_iso,),
                ).fetchone()["c"]
            )
            cached_entries = int(
                self._conn.execute("SELECT COUNT(*) AS c FROM entries_cache").fetchone()["c"]
            )
            active_days = [
                str(r["day"])
                for r in self._conn.execute(
                    """
                    SELECT day FROM daily_activity
                    WHERE lookup_count > 0 OR review_count > 0
                    ORDER BY day DESC
                    LIMIT 365
                    """
                ).fetchall()
            ]

        streak = 0
        expected = date.today()
        active_set = set(active_days)
        if expected.isoformat() not in active_set:
            expected = expected - timedelta(days=1)
        while expected.isoformat() in active_set:
            streak += 1
            expected = expected - timedelta(days=1)

        return DailyStats(
            lookups_today=lookups_today,
            total_lookups=total_lookups,
            saved_count=saved_count,
            mastered_count=mastered_count,
            due_reviews=due_reviews,
            streak_days=streak,
            cached_entries=cached_entries,
        )

    # ------------------------------------------------------------------
    # Collections & Vault
    # ------------------------------------------------------------------
    def list_collections(self) -> list[Collection]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT c.id, c.name, c.accent, c.description, COUNT(s.word_key) AS word_count
                FROM collections c
                LEFT JOIN saved_words s ON s.collection_id = c.id
                GROUP BY c.id
                ORDER BY c.id ASC
                """
            ).fetchall()
        return [
            Collection(
                id=int(r["id"]),
                name=str(r["name"]),
                accent=str(r["accent"]),
                description=str(r["description"]),
                word_count=int(r["word_count"]),
            )
            for r in rows
        ]

    def create_collection(self, name: str, accent: str = "#A78BFA", description: str = "") -> Collection | None:
        clean = name.strip()
        if not clean:
            return None
        with self._lock:
            try:
                cur = self._conn.execute(
                    "INSERT INTO collections(name, accent, description, created_at) VALUES (?, ?, ?, ?)",
                    (clean[:40], accent, description.strip()[:120], utc_now_iso()),
                )
                self._conn.commit()
                return Collection(id=int(cur.lastrowid), name=clean[:40], accent=accent, description=description.strip()[:120])
            except sqlite3.IntegrityError:
                return None

    def delete_collection(self, collection_id: int) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM collections WHERE id = ?", (collection_id,))
            self._conn.commit()

    def _default_collection_id(self) -> int | None:
        row = self._conn.execute(
            "SELECT id FROM collections ORDER BY id ASC LIMIT 1"
        ).fetchone()
        return int(row["id"]) if row else None

    def is_saved(self, word: str) -> bool:
        key = word.strip().lower()
        if not key:
            return False
        with self._lock:
            row = self._conn.execute(
                "SELECT 1 FROM saved_words WHERE word_key = ?",
                (key,),
            ).fetchone()
        return row is not None

    def save_word(
        self,
        entry: WordEntry,
        collection_id: int | None = None,
        note: str | None = None,
    ) -> None:
        if not entry.word:
            return
        key = entry.word.strip().lower()
        now = utc_now_iso()
        with self._lock:
            target_col = collection_id if collection_id is not None else self._default_collection_id()
            existing = self._conn.execute(
                "SELECT collection_id, note FROM saved_words WHERE word_key = ?",
                (key,),
            ).fetchone()
            final_col = target_col if (existing is None or collection_id is not None) else existing["collection_id"]
            final_note = note if note is not None else (str(existing["note"]) if existing else "")
            self._conn.execute(
                """
                INSERT INTO saved_words(
                    word_key, word, summary, part_of_speech, phonetic,
                    collection_id, note, mastered, interval_days, ease_factor,
                    repetitions, next_review_at, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, 0, 0, 2.5, 0, ?, ?)
                ON CONFLICT(word_key) DO UPDATE SET
                    word = excluded.word,
                    summary = excluded.summary,
                    part_of_speech = excluded.part_of_speech,
                    phonetic = CASE WHEN excluded.phonetic != '' THEN excluded.phonetic ELSE saved_words.phonetic END,
                    collection_id = ?,
                    note = ?
                """,
                (
                    key,
                    entry.word,
                    entry.primary_definition[:240],
                    entry.primary_pos,
                    entry.phonetic,
                    final_col,
                    final_note,
                    now,
                    now,
                    final_col,
                    final_note,
                ),
            )
            self._conn.commit()
        self.put_cached_entry(entry)

    def remove_saved_word(self, word: str) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM saved_words WHERE word_key = ?", (word.strip().lower(),))
            self._conn.commit()

    def update_word_note(self, word: str, note: str) -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE saved_words SET note = ? WHERE word_key = ?",
                (note.strip()[:1000], word.strip().lower()),
            )
            self._conn.commit()

    def set_word_collection(self, word: str, collection_id: int | None) -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE saved_words SET collection_id = ? WHERE word_key = ?",
                (collection_id, word.strip().lower()),
            )
            self._conn.commit()

    def set_word_mastered(self, word: str, mastered: bool) -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE saved_words SET mastered = ? WHERE word_key = ?",
                (1 if mastered else 0, word.strip().lower()),
            )
            self._conn.commit()

    def get_saved_word(self, word: str) -> SavedWord | None:
        key = word.strip().lower()
        with self._lock:
            r = self._conn.execute(
                """
                SELECT s.*, COALESCE(c.name, 'Unfiled') AS collection_name
                FROM saved_words s
                LEFT JOIN collections c ON c.id = s.collection_id
                WHERE s.word_key = ?
                """,
                (key,),
            ).fetchone()
        return self._row_to_saved(r) if r else None

    def list_saved_words(
        self,
        *,
        collection_id: int | None = None,
        mastered_only: bool = False,
        query: str = "",
        sort_by: str = "recent",
    ) -> list[SavedWord]:
        clauses: list[str] = []
        params: list[Any] = []
        if collection_id is not None:
            clauses.append("s.collection_id = ?")
            params.append(collection_id)
        if mastered_only:
            clauses.append("s.mastered = 1")
        if query.strip():
            escaped = query.strip().lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            clauses.append("(s.word_key LIKE ? ESCAPE '\\' OR lower(s.summary) LIKE ? ESCAPE '\\' OR lower(s.note) LIKE ? ESCAPE '\\')")
            like = f"%{escaped}%"
            params.extend([like, like, like])

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        # Note: order safely using whitelist
        order_sql = {
            "alpha": "s.word COLLATE NOCASE ASC",
            "review": "s.next_review_at ASC",
            "recent": "s.created_at DESC",
        }.get(sort_by, "s.created_at DESC")

        with self._lock:
            rows = self._conn.execute(
                f"""
                SELECT s.*, COALESCE(c.name, 'Unfiled') AS collection_name
                FROM saved_words s
                LEFT JOIN collections c ON c.id = s.collection_id
                {where_sql}
                ORDER BY {order_sql}
                """,
                params,
            ).fetchall()
        return [self._row_to_saved(r) for r in rows]

    @staticmethod
    def _row_to_saved(r: sqlite3.Row) -> SavedWord:
        return SavedWord(
            word=str(r["word"]),
            summary=str(r["summary"]),
            part_of_speech=str(r["part_of_speech"]),
            phonetic=str(r["phonetic"]),
            collection_id=int(r["collection_id"]) if r["collection_id"] is not None else None,
            collection_name=str(r["collection_name"]),
            note=str(r["note"]),
            mastered=bool(r["mastered"]),
            interval_days=int(r["interval_days"]),
            ease_factor=float(r["ease_factor"]),
            repetitions=int(r["repetitions"]),
            next_review_at=str(r["next_review_at"]),
            created_at=str(r["created_at"]),
        )

    # ------------------------------------------------------------------
    # Spaced Repetition (SM-2 lite)
    # ------------------------------------------------------------------
    def get_due_reviews(self, limit: int = 25) -> list[SavedWord]:
        now_iso = utc_now_iso()
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT s.*, COALESCE(c.name, 'Unfiled') AS collection_name
                FROM saved_words s
                LEFT JOIN collections c ON c.id = s.collection_id
                WHERE s.mastered = 0 AND s.next_review_at <= ?
                ORDER BY s.next_review_at ASC
                LIMIT ?
                """,
                (now_iso, limit),
            ).fetchall()
        return [self._row_to_saved(r) for r in rows]

    def record_review(self, word: str, quality: int) -> tuple[int, str]:
        """Apply SM-2 lite scheduling. quality: 1=Again, 2=Hard, 3=Good, 4=Easy.

        Returns (new_interval_days, next_review_iso).
        """
        key = word.strip().lower()
        saved = self.get_saved_word(key)
        if not saved:
            return 0, utc_now_iso()

        reps = saved.repetitions
        interval = saved.interval_days
        ease = saved.ease_factor

        if quality <= 1:
            reps = 0
            interval = 0
            next_dt = datetime.now(UTC) + timedelta(minutes=10)
            ease = max(1.3, ease - 0.2)
        elif quality == 2:
            interval = 1 if interval < 1 else max(1, round(interval * 1.2))
            next_dt = datetime.now(UTC) + timedelta(days=interval)
            ease = max(1.3, ease - 0.12)
            reps = max(1, reps)
        elif quality == 3:
            if reps == 0:
                interval = 1
            elif reps == 1:
                interval = 3
            else:
                interval = max(4, round(interval * ease))
            reps += 1
            next_dt = datetime.now(UTC) + timedelta(days=interval)
        else:
            interval = 4 if reps == 0 else max(7, round(max(interval, 2) * ease * 1.3))
            reps += 1
            ease = min(3.0, ease + 0.15)
            next_dt = datetime.now(UTC) + timedelta(days=interval)

        next_iso = next_dt.isoformat(timespec="seconds")
        today = date.today().isoformat()
        with self._lock:
            self._conn.execute(
                """
                UPDATE saved_words
                SET repetitions = ?, interval_days = ?, ease_factor = ?, next_review_at = ?
                WHERE word_key = ?
                """,
                (reps, interval, round(ease, 3), next_iso, key),
            )
            self._conn.execute(
                """
                INSERT INTO daily_activity(day, lookup_count, review_count)
                VALUES (?, 0, 1)
                ON CONFLICT(day) DO UPDATE SET
                    review_count = review_count + 1
                """,
                (today,),
            )
            self._conn.commit()
        return interval, next_iso

    # ------------------------------------------------------------------
    # Settings
    # ------------------------------------------------------------------
    def load_settings(self) -> AppSettings:
        with self._lock:
            row = self._conn.execute(
                "SELECT value FROM settings WHERE key = 'app_settings'"
            ).fetchone()
        if not row:
            return AppSettings()
        try:
            data = json.loads(row["value"])
            if isinstance(data, dict):
                return AppSettings.from_dict(data)
        except json.JSONDecodeError:
            log.warning("Settings JSON corrupt; falling back to defaults.")
        return AppSettings()

    def save_settings(self, settings: AppSettings) -> None:
        raw = json.dumps(settings.to_dict(), ensure_ascii=False)
        with self._lock:
            self._conn.execute(
                "INSERT OR REPLACE INTO settings(key, value) VALUES ('app_settings', ?)",
                (raw,),
            )
            self._conn.commit()

    # ------------------------------------------------------------------
    # Exports (Markdown, CSV, Anki TSV, JSON Backup)
    # ------------------------------------------------------------------
    def export_vault(self, fmt: str) -> str:
        words = self.list_saved_words(sort_by="alpha")
        if fmt == "md":
            lines = ["# Whims Vocabulary Vault", ""]
            for w in words:
                meta = " · ".join(p for p in [w.part_of_speech, w.phonetic, w.collection_name] if p)
                lines.append(f"## {w.word}")
                if meta:
                    lines.append(f"*{meta}*")
                lines.append(f"\n{w.summary}")
                if w.note:
                    lines.append(f"\n> **Note:** {w.note}")
                lines.append("")
            return "\n".join(lines).strip() + "\n"

        if fmt == "csv":
            buf = io.StringIO()
            writer = csv.writer(buf)
            writer.writerow(["Word", "POS", "Phonetic", "Definition", "Collection", "Note", "Mastered"])
            for w in words:
                writer.writerow([w.word, w.part_of_speech, w.phonetic, w.summary, w.collection_name, w.note, w.mastered])
            return buf.getvalue()

        if fmt == "anki":
            lines = []
            for w in words:
                front = f"{w.word} {w.phonetic}".strip()
                back = f"[{w.part_of_speech}] {w.summary}" if w.part_of_speech else w.summary
                if w.note:
                    back += f" | Note: {w.note}"
                safe_front = front.replace("\t", " ").replace("\n", " ")
                safe_back = back.replace("\t", " ").replace("\n", " ")
                tag = w.collection_name.replace(" ", "_")
                lines.append(f"{safe_front}\t{safe_back}\twhims::{tag}")
            return "\n".join(lines) + ("\n" if lines else "")

        # JSON backup
        return json.dumps(
            {
                "exported_at": utc_now_iso(),
                "version": SCHEMA_VERSION,
                "collections": [
                    {"name": c.name, "accent": c.accent, "description": c.description}
                    for c in self.list_collections()
                ],
                "saved_words": [
                    {
                        "word": w.word,
                        "summary": w.summary,
                        "part_of_speech": w.part_of_speech,
                        "phonetic": w.phonetic,
                        "collection_name": w.collection_name,
                        "note": w.note,
                        "mastered": w.mastered,
                    }
                    for w in words
                ],
            },
            indent=2,
            ensure_ascii=False,
        )
