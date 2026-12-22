"""Structured data models for Whims dictionary entries and vocabulary curation."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from typing import Any


def utc_now_iso() -> str:
    """Return the current UTC timestamp in ISO 8601 format with microsecond precision."""
    return datetime.now(UTC).isoformat(timespec="microseconds")


@dataclass(slots=True)
class Sense:
    """A single definition sense under a part of speech."""

    part_of_speech: str
    definition: str
    example: str = ""
    synonyms: list[str] = field(default_factory=list)
    antonyms: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Sense:
        return cls(
            part_of_speech=str(data.get("part_of_speech", "word")).strip() or "word",
            definition=str(data.get("definition", "")).strip(),
            example=str(data.get("example", "")).strip(),
            synonyms=[str(s).strip() for s in data.get("synonyms", []) if str(s).strip()],
            antonyms=[str(a).strip() for a in data.get("antonyms", []) if str(a).strip()],
        )


@dataclass(slots=True)
class WordEntry:
    """A rich, structured dictionary entry returned by the hybrid engine."""

    word: str
    phonetic: str = ""
    audio_url: str = ""
    etymology: str = ""
    senses: list[Sense] = field(default_factory=list)
    source: str = "wordnet"  # curated | enriched | wordnet | fallback | not_found
    enriched: bool = False
    lemma: str = ""
    shelf: str = ""
    suggestions: list[str] = field(default_factory=list)
    related: list[str] = field(default_factory=list)
    updated_at: str = field(default_factory=utc_now_iso)

    @property
    def found(self) -> bool:
        return bool(self.senses)

    @property
    def primary_definition(self) -> str:
        return self.senses[0].definition if self.senses else "No definition found."

    @property
    def primary_pos(self) -> str:
        return self.senses[0].part_of_speech if self.senses else ""

    @property
    def all_synonyms(self) -> list[str]:
        seen: set[str] = set()
        out: list[str] = []
        for sense in self.senses:
            for syn in sense.synonyms:
                key = syn.lower()
                if key != self.word.lower() and key not in seen:
                    seen.add(key)
                    out.append(syn)
        for rel in self.related:
            key = rel.lower()
            if key != self.word.lower() and key not in seen:
                seen.add(key)
                out.append(rel)
        return out[:16]

    @property
    def all_antonyms(self) -> list[str]:
        seen: set[str] = set()
        out: list[str] = []
        for sense in self.senses:
            for ant in sense.antonyms:
                key = ant.lower()
                if key != self.word.lower() and key not in seen:
                    seen.add(key)
                    out.append(ant)
        return out[:12]

    @property
    def source_label(self) -> str:
        return {
            "curated": "Curated",
            "enriched": "Enriched · Cached",
            "wordnet": "Offline · WordNet",
            "fallback": "Offline · Webster",
            "not_found": "Not Found",
        }.get(self.source, self.source.title())

    def grouped_senses(self, max_per_pos: int = 3) -> list[tuple[str, list[Sense]]]:
        """Group senses by part of speech while preserving first-seen order."""
        groups: dict[str, list[Sense]] = {}
        for sense in self.senses:
            pos = sense.part_of_speech.lower().strip() or "word"
            bucket = groups.setdefault(pos, [])
            if len(bucket) < max_per_pos:
                bucket.append(sense)
        return list(groups.items())

    def to_plain_text(self) -> str:
        """Render the entry cleanly for clipboard copy."""
        lines = [self.word]
        if self.phonetic:
            lines[0] += f"  {self.phonetic}"
        if self.lemma and self.lemma.lower() != self.word.lower():
            lines.append(f"(base form: {self.lemma})")
        for pos, senses in self.grouped_senses(max_per_pos=4):
            lines.append(f"\n[{pos}]")
            for idx, s in enumerate(senses, 1):
                lines.append(f"{idx}. {s.definition}")
                if s.example:
                    lines.append(f'   "{s.example}"')
        if self.all_synonyms:
            lines.append(f"\nSynonyms: {', '.join(self.all_synonyms[:8])}")
        if self.etymology:
            lines.append(f"\nOrigin: {self.etymology}")
        return "\n".join(lines).strip()

    def to_markdown(self) -> str:
        """Render the entry cleanly as Markdown for notes or export."""
        header = f"### {self.word}"
        if self.phonetic:
            header += f" `{self.phonetic}`"
        lines = [header]
        if self.lemma and self.lemma.lower() != self.word.lower():
            lines.append(f"*Base form:* `{self.lemma}`")
        for pos, senses in self.grouped_senses(max_per_pos=5):
            lines.append(f"\n**{pos}**")
            for idx, s in enumerate(senses, 1):
                lines.append(f"{idx}. {s.definition}")
                if s.example:
                    lines.append(f'   > *"{s.example}"*')
        if self.all_synonyms:
            lines.append(f"\n**Synonyms:** {', '.join(self.all_synonyms[:10])}")
        if self.all_antonyms:
            lines.append(f"**Antonyms:** {', '.join(self.all_antonyms[:8])}")
        if self.etymology:
            lines.append(f"\n**Origin:** {self.etymology}")
        return "\n".join(lines).strip()

    def to_json(self) -> str:
        return json.dumps(
            {
                "word": self.word,
                "phonetic": self.phonetic,
                "audio_url": self.audio_url,
                "etymology": self.etymology,
                "senses": [s.to_dict() for s in self.senses],
                "source": self.source,
                "enriched": self.enriched,
                "lemma": self.lemma,
                "shelf": self.shelf,
                "suggestions": self.suggestions,
                "related": self.related,
                "updated_at": self.updated_at,
            },
            ensure_ascii=False,
        )

    @classmethod
    def from_json(cls, raw: str) -> WordEntry:
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise ValueError("Invalid WordEntry JSON payload")
        return cls(
            word=str(data.get("word", "")).strip(),
            phonetic=str(data.get("phonetic", "")).strip(),
            audio_url=str(data.get("audio_url", "")).strip(),
            etymology=str(data.get("etymology", "")).strip(),
            senses=[
                Sense.from_dict(s)
                for s in data.get("senses", [])
                if isinstance(s, dict) and str(s.get("definition", "")).strip()
            ],
            source=str(data.get("source", "wordnet")),
            enriched=bool(data.get("enriched", False)),
            lemma=str(data.get("lemma", "")).strip(),
            shelf=str(data.get("shelf", "")).strip(),
            suggestions=[str(x) for x in data.get("suggestions", []) if str(x).strip()],
            related=[str(x) for x in data.get("related", []) if str(x).strip()],
            updated_at=str(data.get("updated_at", utc_now_iso())),
        )


@dataclass(slots=True)
class Collection:
    """User-curated vocabulary collection."""

    id: int
    name: str
    accent: str = "#A78BFA"
    description: str = ""
    word_count: int = 0


@dataclass(slots=True)
class SavedWord:
    """A word saved in the user's Vault with notes and SM-2 scheduling."""

    word: str
    summary: str
    part_of_speech: str = ""
    phonetic: str = ""
    collection_id: int | None = None
    collection_name: str = "Favorites"
    note: str = ""
    mastered: bool = False
    interval_days: int = 0
    ease_factor: float = 2.5
    repetitions: int = 0
    next_review_at: str = field(default_factory=utc_now_iso)
    created_at: str = field(default_factory=utc_now_iso)


@dataclass(slots=True)
class HistoryItem:
    """A recorded lookup entry in the user's local history."""

    id: int
    word: str
    summary: str
    part_of_speech: str
    source_app: str
    lookup_count: int
    looked_up_at: str


@dataclass(slots=True)
class DailyStats:
    """Aggregate usage statistics displayed in Whims Studio."""

    lookups_today: int = 0
    total_lookups: int = 0
    saved_count: int = 0
    mastered_count: int = 0
    due_reviews: int = 0
    streak_days: int = 0
    cached_entries: int = 0


DEFAULT_IGNORED_APPS: list[str] = [
    "1password.exe",
    "bitwarden.exe",
    "keepass.exe",
    "keepassxc.exe",
    "dashlane.exe",
    "lastpass.exe",
    "enpass.exe",
]


@dataclass(slots=True)
class AppSettings:
    """Persistent user preferences for Whims."""

    theme: str = "dark"  # dark | light
    popup_style: str = "acrylic"  # acrylic | translucent | solid
    popup_opacity: float = 0.88
    font_scale: float = 1.0
    auto_dismiss_seconds: int = 5  # 0 = stay open until click / Esc
    lookup_hotkey: str = "ctrl+shift+d"
    studio_hotkey: str = "ctrl+shift+w"
    online_enrichment: bool = True
    cache_audio: bool = True
    private_mode: bool = False
    start_minimized: bool = False
    show_etymology_in_popup: bool = False
    ignored_apps: list[str] = field(default_factory=lambda: list(DEFAULT_IGNORED_APPS))

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AppSettings:
        def _clamp_float(val: Any, lo: float, hi: float, default: float) -> float:
            try:
                num = float(val)
            except (TypeError, ValueError):
                return default
            return max(lo, min(hi, num))

        def _clamp_int(val: Any, lo: int, hi: int, default: int) -> int:
            try:
                num = int(val)
            except (TypeError, ValueError):
                return default
            return max(lo, min(hi, num))

        raw_theme = str(data.get("theme", "dark")).strip().lower()
        theme_map = {
            "dark": "dark",
            "light": "light",
            "obsidian": "dark",
            "midnight": "dark",
            "sage": "dark",
            "paper": "light",
        }
        theme = theme_map.get(raw_theme, "dark")
        style = str(data.get("popup_style", "acrylic"))
        if style not in {"acrylic", "translucent", "solid"}:
            style = "acrylic"
        ignored = data.get("ignored_apps", DEFAULT_IGNORED_APPS)
        if not isinstance(ignored, list):
            ignored = list(DEFAULT_IGNORED_APPS)

        return cls(
            theme=theme,
            popup_style=style,
            popup_opacity=_clamp_float(data.get("popup_opacity", 0.88), 0.72, 1.0, 0.88),
            font_scale=_clamp_float(data.get("font_scale", 1.0), 0.85, 1.35, 1.0),
            auto_dismiss_seconds=_clamp_int(data.get("auto_dismiss_seconds", 5), 0, 60, 5),
            lookup_hotkey=str(data.get("lookup_hotkey", "ctrl+shift+d")).strip().lower()
            or "ctrl+shift+d",
            studio_hotkey=str(data.get("studio_hotkey", "ctrl+shift+w")).strip().lower()
            or "ctrl+shift+w",
            online_enrichment=bool(data.get("online_enrichment", True)),
            cache_audio=bool(data.get("cache_audio", True)),
            private_mode=bool(data.get("private_mode", False)),
            start_minimized=bool(data.get("start_minimized", False)),
            show_etymology_in_popup=bool(data.get("show_etymology_in_popup", False)),
            ignored_apps=[str(a).strip().lower() for a in ignored if str(a).strip()],
        )
