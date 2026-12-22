"""Offline-first hybrid dictionary engine with WordNet, curated lexicon, and live API enrichment."""

from __future__ import annotations

import contextlib
import difflib
import json
import os
import re
import threading
from collections.abc import Callable
from urllib.parse import quote

import nltk
import requests
from nltk.corpus import wordnet as wn
from nltk.stem import WordNetLemmatizer

from .config import MAX_JSON_BYTES, get_dictionary_path, get_nltk_data_dir
from .curated import CURATED_INDEX, get_curated_entry, search_curated
from .logger import log
from .models import Sense, WordEntry, utc_now_iso
from .storage import WhimsStore

FALLBACK_JSON_URL = "https://raw.githubusercontent.com/adambom/dictionary/master/dictionary.json"
FREE_DICT_API_URL = "https://api.dictionaryapi.dev/api/v2/entries/en/{word}"
DATAMUSE_REL_URL = "https://api.datamuse.com/words?rel_syn={word}&max=8"
DATAMUSE_SUG_URL = "https://api.datamuse.com/sug?s={word}&max=6"

_POS_MAP = {
    "n": "noun",
    "v": "verb",
    "a": "adjective",
    "s": "adjective",
    "r": "adverb",
}

_STRIP_CHARS = ".,!?;:—–\"'“”‘’()[]{}<>\n\r\t "

# Common UK -> US spelling swaps for smart offline fallback
_UK_US_PAIRS: list[tuple[str, str]] = [
    ("ise", "ize"),
    ("isation", "ization"),
    ("our", "or"),
    ("re", "er"),
    ("yse", "yze"),
    ("logue", "log"),
    ("ae", "e"),
    ("oe", "e"),
]


def normalize_query(raw: str) -> str:
    """Clean selected or typed text into a safe lookup term (single word or short phrase)."""
    if not raw:
        return ""
    cleaned = re.sub(r"\s+", " ", raw.strip()).strip(_STRIP_CHARS)
    # Remove trailing possessive markers
    if cleaned.lower().endswith(("'s", "’s")) and len(cleaned) > 2:
        cleaned = cleaned[:-2].strip(_STRIP_CHARS)
    # Cap overly long clipboard selections gracefully
    if len(cleaned) > 72:
        return ""
    words = cleaned.split(" ")
    if len(words) > 5:
        return ""
    # Reject strings with no alphabetic characters
    if not any(ch.isalpha() for ch in cleaned):
        return ""
    return cleaned


def _spelling_variants(word: str) -> list[str]:
    low = word.lower()
    variants: list[str] = []
    for uk, us in _UK_US_PAIRS:
        if uk in low and len(low) > len(uk) + 2:
            cand = low.replace(uk, us)
            if cand != low and cand not in variants:
                variants.append(cand)
        if us in low and len(low) > len(us) + 2:
            cand = low.replace(us, uk)
            if cand != low and cand not in variants:
                variants.append(cand)
    return variants[:4]


class DictionaryService:
    """Hybrid offline-first dictionary with permanent SQLite enrichment cache."""

    def __init__(self, store: WhimsStore | None = None) -> None:
        self.store = store
        self.fallback_dict_path = get_dictionary_path()
        self.nltk_data_dir = str(get_nltk_data_dir())
        if self.nltk_data_dir not in nltk.data.path:
            nltk.data.path.append(self.nltk_data_dir)
        self.fallback_data: dict[str, str] = {}
        self.lemmatizer: WordNetLemmatizer | None = None
        self._wordnet_ready = False
        self._vocab_index: list[str] = []
        self._init_lock = threading.Lock()
        self._enrich_inflight: set[str] = set()
        self._enrich_lock = threading.Lock()

    @property
    def is_wordnet_ready(self) -> bool:
        return self._wordnet_ready

    def ensure_ready(
        self,
        *,
        allow_download: bool = True,
        on_progress: Callable[[str], None] | None = None,
    ) -> None:
        """Prepare offline WordNet and optional Webster fallback safely without blocking UI."""
        with self._init_lock:
            self._prepare_wordnet(allow_download=allow_download, on_progress=on_progress)
            if self.fallback_dict_path.exists():
                self._load_fallback_dictionary()
            elif allow_download and not self._wordnet_ready:
                if on_progress:
                    on_progress("Downloading fallback dictionary...")
                try:
                    self._download_fallback_dictionary()
                    self._load_fallback_dictionary()
                except (requests.RequestException, OSError) as exc:
                    log.warning(f"Fallback dictionary unavailable: {exc}")
            self._build_vocab_index()
            if on_progress:
                on_progress("Dictionary ready")

    def _prepare_wordnet(
        self,
        *,
        allow_download: bool,
        on_progress: Callable[[str], None] | None = None,
    ) -> None:
        found = False
        for resource in ("corpora/wordnet", "corpora/wordnet.zip"):
            try:
                nltk.data.find(resource, paths=[self.nltk_data_dir, *nltk.data.path])
                found = True
                break
            except LookupError:
                continue

        if not found and allow_download:
            if on_progress:
                on_progress("Downloading WordNet offline corpus...")
            try:
                nltk.download("wordnet", download_dir=self.nltk_data_dir, quiet=True)
                nltk.download("omw-1.4", download_dir=self.nltk_data_dir, quiet=True)
                found = True
                log.info("WordNet corpus download completed.")
            except Exception as exc:  # noqa: BLE001 - NLTK raises diverse network/SSL/IO errors
                log.warning(f"WordNet download skipped or failed: {exc}")

        if found:
            try:
                self.lemmatizer = WordNetLemmatizer()
                wn.synsets("test")
                self._wordnet_ready = True
                log.info("WordNet corpus ready.")
            except Exception as exc:  # noqa: BLE001 - corrupt zip or missing corpus edge case
                log.warning(f"WordNet failed to preload: {exc}")
                self._wordnet_ready = False

    def _download_fallback_dictionary(self) -> None:
        log.info("Downloading fallback dictionary.json...")
        with requests.get(FALLBACK_JSON_URL, timeout=30) as resp:
            resp.raise_for_status()
            data = resp.json()
        if not isinstance(data, dict):
            raise ValueError("Fallback dictionary payload is not a JSON object")
        tmp = self.fallback_dict_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.fallback_dict_path)
        log.info("Fallback dictionary download completed.")

    def _load_fallback_dictionary(self) -> None:
        try:
            raw = self.fallback_dict_path.read_text(encoding="utf-8")
            parsed = json.loads(raw)
            if not isinstance(parsed, dict):
                raise ValueError("Expected JSON object")
            self.fallback_data = {str(k): str(v) for k, v in parsed.items()}
            log.info(f"Loaded fallback dictionary with {len(self.fallback_data)} entries.")
        except (OSError, json.JSONDecodeError, ValueError) as exc:
            log.error(f"Fallback dictionary is malformed or inaccessible: {exc}. Deleting.")
            self.fallback_data = {}
            if self.fallback_dict_path.exists():
                with contextlib.suppress(OSError):
                    os.remove(self.fallback_dict_path)

    def _build_vocab_index(self) -> None:
        words: set[str] = {entry.word.lower() for entry in CURATED_INDEX.values()}
        if self._wordnet_ready:
            try:
                for lemma in wn.all_lemma_names():
                    if "_" not in lemma and 2 <= len(lemma) <= 28:
                        words.add(lemma.lower())
            except Exception as exc:  # noqa: BLE001
                log.warning(f"Could not index WordNet lemmas: {exc}")
        if self.fallback_data:
            for k in list(self.fallback_data.keys())[:40000]:
                if len(k) <= 28:
                    words.add(k.lower())
        self._vocab_index = sorted(words)

    def repair_wordnet(self, on_progress: Callable[[str], None] | None = None) -> bool:
        """Re-download and reload the local WordNet corpus on demand."""
        self.ensure_ready(allow_download=True, on_progress=on_progress)
        return self._wordnet_ready

    # ------------------------------------------------------------------
    # Instant offline-first lookup
    # ------------------------------------------------------------------
    def lookup_entry(self, raw_word: str) -> WordEntry:
        """Return the best immediately available structured entry (zero network lag)."""
        cleaned = normalize_query(raw_word)
        if not cleaned:
            return WordEntry(word=raw_word.strip()[:40], source="not_found")

        low = cleaned.lower()

        # 1. SQLite cache (enriched entries always win immediately)
        if self.store:
            cached = self.store.get_cached_entry(low)
            if cached and cached.found:
                return cached

        # 2. Built-in curated literary lexicon (rich IPA, examples, etymology, synonyms)
        curated = get_curated_entry(low)
        if curated:
            return curated

        # 3. Direct WordNet lookup (fast, offline, structured senses + examples + synonyms)
        wn_entry = self._lookup_wordnet(low, display_word=cleaned)
        if wn_entry:
            return wn_entry

        # 4. Direct Webster fallback JSON
        fb_entry = self._lookup_fallback(cleaned)
        if fb_entry:
            return fb_entry

        # 5. Morphological lemmatization (e.g., running -> run, analyses -> analysis)
        lemma_entry = self._lookup_lemmatized(low)
        if lemma_entry:
            return lemma_entry

        # 6. UK <-> US spelling normalization
        for variant in _spelling_variants(low):
            cur = get_curated_entry(variant)
            if cur:
                return WordEntry(
                    word=cleaned,
                    phonetic=cur.phonetic,
                    etymology=cur.etymology,
                    senses=cur.senses,
                    source="curated",
                    enriched=True,
                    lemma=cur.word,
                    shelf=cur.shelf,
                )
            wn_v = self._lookup_wordnet(variant, display_word=cleaned, lemma=variant)
            if wn_v:
                return wn_v
            fb_v = self._lookup_fallback(variant, display_word=cleaned, lemma=variant)
            if fb_v:
                return fb_v

        # 7. Hyphenated / multi-word phrase normalization (check underscore form in WordNet)
        if " " in low or "-" in low:
            underscored = re.sub(r"[\s-]+", "_", low)
            wn_phrase = self._lookup_wordnet(underscored, display_word=cleaned)
            if wn_phrase:
                return wn_phrase

        # 8. Not found locally -> return fuzzy offline suggestions
        return WordEntry(
            word=cleaned,
            source="not_found",
            suggestions=self.suggest_words(low, limit=6),
        )

    def lookup(self, word: str) -> str:
        """Backward-compatible plain-text lookup helper."""
        entry = self.lookup_entry(word)
        if not entry.found:
            return "No definition found."
        lines: list[str] = []
        if entry.lemma and entry.lemma.lower() != entry.word.lower():
            lines.append(f"({entry.lemma})")
        for idx, sense in enumerate(entry.senses[:3], 1):
            if sense.part_of_speech and sense.part_of_speech != "word":
                lines.append(f"{idx}. [{sense.part_of_speech}] {sense.definition}")
            else:
                lines.append(sense.definition)
        return "\n".join(lines)

    def _lookup_lemmatized(self, word_lower: str) -> WordEntry | None:
        if not self.lemmatizer:
            return None
        for pos in ("v", "n", "a", "r"):
            try:
                lemma = self.lemmatizer.lemmatize(word_lower, pos)
            except LookupError:
                return None
            if lemma and lemma != word_lower:
                cur = get_curated_entry(lemma)
                if cur:
                    return WordEntry(
                        word=word_lower,
                        phonetic=cur.phonetic,
                        etymology=cur.etymology,
                        senses=cur.senses,
                        source="curated",
                        enriched=True,
                        lemma=cur.word,
                    )
                wn_e = self._lookup_wordnet(lemma, display_word=word_lower, lemma=lemma)
                if wn_e:
                    return wn_e
                fb_e = self._lookup_fallback(lemma, display_word=word_lower, lemma=lemma)
                if fb_e:
                    return fb_e
        return None

    def _lookup_wordnet(
        self,
        lookup_key: str,
        *,
        display_word: str,
        lemma: str = "",
    ) -> WordEntry | None:
        if not self._wordnet_ready:
            return None
        try:
            synsets = wn.synsets(lookup_key)
        except LookupError:
            return None
        if not synsets:
            return None

        senses: list[Sense] = []
        seen_defs: set[str] = set()
        pos_counts: dict[str, int] = {}

        for syn in synsets:
            pos = _POS_MAP.get(syn.pos(), "word")
            if pos_counts.get(pos, 0) >= 3:
                continue
            raw_def = syn.definition().strip()
            if not raw_def:
                continue
            def_text = raw_def[0].upper() + raw_def[1:]
            if not def_text.endswith("."):
                def_text += "."
            dedupe_key = f"{pos}:{def_text.lower()}"
            if dedupe_key in seen_defs:
                continue
            seen_defs.add(dedupe_key)

            examples = syn.examples()
            example_text = ""
            if examples:
                ex = examples[0].strip()
                example_text = ex[0].upper() + ex[1:]
                if not example_text.endswith((".", "!", "?")):
                    example_text += "."

            syns: list[str] = []
            ants: list[str] = []
            for lem in syn.lemmas():
                name = lem.name().replace("_", " ")
                if name.lower() != lookup_key.replace("_", " ") and name not in syns:
                    syns.append(name)
                for ant in lem.antonyms():
                    ant_name = ant.name().replace("_", " ")
                    if ant_name not in ants:
                        ants.append(ant_name)

            senses.append(
                Sense(
                    part_of_speech=pos,
                    definition=def_text,
                    example=example_text,
                    synonyms=syns[:6],
                    antonyms=ants[:4],
                )
            )
            pos_counts[pos] = pos_counts.get(pos, 0) + 1
            if len(senses) >= 9:
                break

        if not senses:
            return None

        return WordEntry(
            word=display_word,
            senses=senses,
            source="wordnet",
            enriched=False,
            lemma=lemma,
        )

    def _lookup_fallback(
        self,
        word: str,
        *,
        display_word: str | None = None,
        lemma: str = "",
    ) -> WordEntry | None:
        if not self.fallback_data:
            return None
        for variant in (word, word.lower(), word.upper(), word.title()):
            if variant in self.fallback_data:
                raw_def = self.fallback_data[variant].strip()
                if not raw_def:
                    continue
                return WordEntry(
                    word=display_word or word,
                    senses=[Sense(part_of_speech="word", definition=raw_def)],
                    source="fallback",
                    enriched=False,
                    lemma=lemma,
                )
        return None

    # ------------------------------------------------------------------
    # Autocomplete & fuzzy typo recovery
    # ------------------------------------------------------------------
    def autocomplete(self, prefix: str, limit: int = 8) -> list[str]:
        q = prefix.strip().lower()
        if not q:
            return []
        results: list[str] = []
        seen: set[str] = set()

        def _add(items: list[str]) -> None:
            for item in items:
                k = item.lower()
                if k not in seen:
                    seen.add(k)
                    results.append(item)
                if len(results) >= limit:
                    return

        if self.store:
            _add(self.store.search_cached_words(q, limit=limit))
        _add(search_curated(q, limit=limit))
        if len(results) < limit and self._vocab_index:
            matches = [w for w in self._vocab_index if w.startswith(q)][:limit]
            _add(matches)
        return results[:limit]

    def suggest_words(self, word: str, limit: int = 6) -> list[str]:
        q = word.strip().lower()
        if not q:
            return []
        pool = self._vocab_index if self._vocab_index else list(CURATED_INDEX.keys())
        # Filter pool to nearby lengths first for ultra-fast difflib matching
        narrowed = [w for w in pool if abs(len(w) - len(q)) <= 3 and w[:1] == q[:1]]
        if len(narrowed) < 40:
            narrowed = [w for w in pool if abs(len(w) - len(q)) <= 3]
        return difflib.get_close_matches(q, narrowed, n=limit, cutoff=0.68)

    # ------------------------------------------------------------------
    # Background live enrichment (Free Dictionary API + Datamuse)
    # ------------------------------------------------------------------
    def enrich_async(
        self,
        base_entry: WordEntry,
        on_enriched: Callable[[WordEntry], None],
    ) -> None:
        """Enrich an entry in the background with IPA, audio, examples, etymology & synonyms."""
        target = (base_entry.lemma or base_entry.word).strip().lower()
        if not target or base_entry.enriched:
            return
        with self._enrich_lock:
            if target in self._enrich_inflight:
                return
            self._enrich_inflight.add(target)

        def _worker() -> None:
            try:
                enriched = self._fetch_enriched_entry(target, base_entry)
                if enriched and enriched.found:
                    if self.store:
                        self.store.put_cached_entry(enriched)
                    on_enriched(enriched)
                elif not base_entry.found:
                    sugs = self._fetch_datamuse_suggestions(target)
                    if sugs:
                        merged = WordEntry(
                            word=base_entry.word,
                            source="not_found",
                            suggestions=sugs,
                        )
                        on_enriched(merged)
            finally:
                with self._enrich_lock:
                    self._enrich_inflight.discard(target)

        threading.Thread(target=_worker, daemon=True).start()

    def force_enrich(self, entry: WordEntry) -> WordEntry | None:
        """Synchronously fetch enriched data (used by Refresh button in Studio)."""
        target = (entry.lemma or entry.word).strip().lower()
        if not target:
            return None
        enriched = self._fetch_enriched_entry(target, entry)
        if enriched and enriched.found and self.store:
            self.store.put_cached_entry(enriched)
        return enriched

    def _fetch_enriched_entry(self, target: str, base_entry: WordEntry) -> WordEntry | None:
        url = FREE_DICT_API_URL.format(word=quote(target, safe=""))
        try:
            with requests.get(url, timeout=5, headers={"Accept": "application/json"}) as resp:
                if resp.status_code == 404:
                    return None
                resp.raise_for_status()
                raw = resp.content
                if len(raw) > MAX_JSON_BYTES:
                    return None
                payload = json.loads(raw.decode("utf-8"))
        except (requests.RequestException, json.JSONDecodeError, UnicodeDecodeError) as exc:
            log.info(f"Online enrichment skipped: {exc}")
            return None

        parsed = _parse_free_dictionary_payload(payload, display_word=base_entry.word, base_entry=base_entry)
        if not parsed:
            return None

        # Top up related synonyms via Datamuse if entry is sparse
        if len(parsed.all_synonyms) < 4:
            parsed.related = self._fetch_datamuse_synonyms(target)
        return parsed

    def _fetch_datamuse_synonyms(self, target: str) -> list[str]:
        try:
            with requests.get(DATAMUSE_REL_URL.format(word=quote(target, safe="")), timeout=3.5) as resp:
                resp.raise_for_status()
                items = resp.json()
            if isinstance(items, list):
                return [
                    str(it["word"]).strip()
                    for it in items
                    if isinstance(it, dict) and str(it.get("word", "")).strip()
                ][:8]
        except (requests.RequestException, ValueError):
            pass
        return []

    def _fetch_datamuse_suggestions(self, target: str) -> list[str]:
        try:
            with requests.get(DATAMUSE_SUG_URL.format(word=quote(target, safe="")), timeout=3.5) as resp:
                resp.raise_for_status()
                items = resp.json()
            if isinstance(items, list):
                return [
                    str(it["word"]).strip()
                    for it in items
                    if isinstance(it, dict) and str(it.get("word", "")).strip()
                ][:6]
        except (requests.RequestException, ValueError):
            pass
        return []


def _parse_free_dictionary_payload(
    payload: object,
    *,
    display_word: str,
    base_entry: WordEntry,
) -> WordEntry | None:
    if not isinstance(payload, list) or not payload:
        return None
    record = payload[0]
    if not isinstance(record, dict):
        return None

    phonetic = str(record.get("phonetic") or "").strip()
    audio_url = ""
    for ph in record.get("phonetics", []) if isinstance(record.get("phonetics"), list) else []:
        if not isinstance(ph, dict):
            continue
        if not phonetic and ph.get("text"):
            phonetic = str(ph["text"]).strip()
        cand_audio = str(ph.get("audio") or "").strip()
        if cand_audio.startswith("//"):
            cand_audio = "https:" + cand_audio
        if cand_audio and (not audio_url or "-us." in cand_audio.lower()):
            audio_url = cand_audio

    etymology = str(record.get("origin") or "").strip()
    senses: list[Sense] = []
    pos_counts: dict[str, int] = {}

    for meaning in record.get("meanings", []) if isinstance(record.get("meanings"), list) else []:
        if not isinstance(meaning, dict):
            continue
        pos = str(meaning.get("partOfSpeech") or "word").strip().lower()
        meaning_syns = [str(s).strip() for s in meaning.get("synonyms", []) if str(s).strip()]
        meaning_ants = [str(a).strip() for a in meaning.get("antonyms", []) if str(a).strip()]

        for d in meaning.get("definitions", []) if isinstance(meaning.get("definitions"), list) else []:
            if not isinstance(d, dict) or pos_counts.get(pos, 0) >= 3:
                continue
            def_text = str(d.get("definition") or "").strip()
            if not def_text:
                continue
            example = str(d.get("example") or "").strip()
            d_syns = [str(s).strip() for s in d.get("synonyms", []) if str(s).strip()]
            d_ants = [str(a).strip() for a in d.get("antonyms", []) if str(a).strip()]
            merged_syns = list(dict.fromkeys(d_syns + meaning_syns))[:6]
            merged_ants = list(dict.fromkeys(d_ants + meaning_ants))[:4]
            senses.append(
                Sense(
                    part_of_speech=pos,
                    definition=def_text,
                    example=example,
                    synonyms=merged_syns,
                    antonyms=merged_ants,
                )
            )
            pos_counts[pos] = pos_counts.get(pos, 0) + 1

    if not senses:
        return None

    # Merge fallback synonyms/antonyms from WordNet if API lacked them
    if base_entry.found and len(senses[0].synonyms) < 2 and base_entry.all_synonyms:
        senses[0].synonyms = list(dict.fromkeys(senses[0].synonyms + base_entry.all_synonyms[:5]))[:6]
    if base_entry.found and not senses[0].antonyms and base_entry.all_antonyms:
        senses[0].antonyms = base_entry.all_antonyms[:4]

    return WordEntry(
        word=display_word or str(record.get("word") or "").strip(),
        phonetic=phonetic or base_entry.phonetic,
        audio_url=audio_url or base_entry.audio_url,
        etymology=etymology or base_entry.etymology,
        senses=senses,
        source="enriched",
        enriched=True,
        lemma=base_entry.lemma,
        updated_at=utc_now_iso(),
    )
