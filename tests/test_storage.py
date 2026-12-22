"""Tests for WhimsStore SQLite persistence, collections, SM-2 reviews, stats, and exports."""

import json

import pytest

from whims.models import AppSettings, Sense, WordEntry
from whims.storage import WhimsStore


@pytest.fixture
def store(tmp_path):
    s = WhimsStore(tmp_path / "whims_test.db")
    yield s
    s.close()


def _sample_entry(word: str = "ephemeral", defn: str = "Lasting a very short time.") -> WordEntry:
    return WordEntry(
        word=word,
        phonetic="/ɪˈfem.ər.əl/",
        senses=[Sense(part_of_speech="adjective", definition=defn, example="An ephemeral bloom.")],
        source="curated",
        enriched=True,
    )


def test_cache_roundtrip_and_corrupt_eviction(store):
    entry = _sample_entry()
    store.put_cached_entry(entry)
    loaded = store.get_cached_entry("EPHEMERAL")
    assert loaded is not None
    assert loaded.word == "ephemeral"
    assert loaded.primary_definition == "Lasting a very short time."

    # Corrupt row manually and verify graceful eviction
    with store._lock:
        store._conn.execute(
            "INSERT OR REPLACE INTO entries_cache(word_key, word, payload, source, enriched, updated_at) "
            "VALUES ('broken', 'broken', '{not-json', 'enriched', 1, '2026-01-01')"
        )
        store._conn.commit()
    assert store.get_cached_entry("broken") is None
    assert store.clear_cache() == 1


def test_history_and_stats_streak(store):
    e1 = _sample_entry("lucid", "Expressed clearly.")
    e2 = _sample_entry("cogent", "Clear and convincing.")
    store.record_lookup(e1, source_app="Code.exe")
    store.record_lookup(e1, source_app="Code.exe")
    store.record_lookup(e2, source_app="msedge.exe")

    hist = store.get_history()
    assert len(hist) == 2
    assert hist[0].word == "cogent"
    assert hist[1].lookup_count == 2

    assert len(store.get_history(query="convincing")) == 1

    stats = store.get_stats()
    assert stats.lookups_today == 3
    assert stats.total_lookups == 3
    assert stats.streak_days >= 1

    store.delete_history_item("cogent")
    assert len(store.get_history()) == 1
    store.clear_history()
    assert store.get_history() == []


def test_collections_and_vault_exports(store):
    cols = store.list_collections()
    assert {c.name for c in cols} >= {"Favorites", "Reading", "Writing"}

    custom = store.create_collection("Design", accent="#38BDF8")
    assert custom is not None
    assert store.create_collection("design") is None  # unique case-insensitive

    entry = _sample_entry("liminal", "Occupying a threshold.")
    store.save_word(entry, collection_id=custom.id, note="Great architectural metaphor.")
    assert store.is_saved("LIMINAL")

    saved = store.get_saved_word("liminal")
    assert saved is not None
    assert saved.collection_name == "Design"
    assert saved.note == "Great architectural metaphor."

    store.set_word_mastered("liminal", True)
    assert len(store.list_saved_words(mastered_only=True)) == 1

    md = store.export_vault("md")
    assert "## liminal" in md
    csv_out = store.export_vault("csv")
    assert "liminal" in csv_out
    anki = store.export_vault("anki")
    assert "whims::Design" in anki
    js = json.loads(store.export_vault("json"))
    assert js["saved_words"][0]["word"] == "liminal"

    store.remove_saved_word("liminal")
    assert not store.is_saved("liminal")


def test_sm2_spaced_repetition_progression(store):
    entry = _sample_entry("alacrity", "Brisk and cheerful readiness.")
    store.save_word(entry)

    due = store.get_due_reviews()
    assert len(due) == 1

    interval_good1, _ = store.record_review("alacrity", 3)
    assert interval_good1 == 1
    assert store.get_due_reviews() == []

    interval_good2, _ = store.record_review("alacrity", 3)
    assert interval_good2 == 3

    interval_easy, _ = store.record_review("alacrity", 4)
    assert interval_easy >= 7

    interval_again, _ = store.record_review("alacrity", 1)
    assert interval_again == 0


def test_settings_clamping_and_persistence(store):
    s = AppSettings.from_dict(
        {
            "theme": "invalid_theme",
            "popup_opacity": 0.1,
            "font_scale": 9.0,
            "auto_dismiss_seconds": -5,
            "online_enrichment": False,
        }
    )
    assert s.theme == "dark"
    assert s.popup_opacity == 0.72
    assert s.font_scale == 1.35
    assert s.auto_dismiss_seconds == 0
    assert not s.online_enrichment

    # Legacy v2.0 theme names migrate cleanly to monochrome dark/light
    assert AppSettings.from_dict({"theme": "obsidian"}).theme == "dark"
    assert AppSettings.from_dict({"theme": "paper"}).theme == "light"

    s.theme = "light"
    store.save_settings(s)
    reloaded = store.load_settings()
    assert reloaded.theme == "light"
    assert not reloaded.online_enrichment
