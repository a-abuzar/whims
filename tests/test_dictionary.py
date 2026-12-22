"""Tests for the hybrid offline-first dictionary engine."""

from unittest.mock import MagicMock, patch

import pytest

from whims.dictionary import (
    DictionaryService,
    _parse_free_dictionary_payload,
    normalize_query,
)
from whims.models import Sense, WordEntry
from whims.storage import WhimsStore


@pytest.fixture
def temp_dict_service(tmp_path):
    store = WhimsStore(tmp_path / "whims.db")
    with (
        patch("whims.dictionary.get_dictionary_path", return_value=tmp_path / "dictionary.json"),
        patch("whims.dictionary.get_nltk_data_dir", return_value=tmp_path / "nltk_data"),
    ):
        service = DictionaryService(store=store)
        service.lemmatizer = MagicMock()
        service.lemmatizer.lemmatize.side_effect = lambda word, pos: word
        yield service
    store.close()


def test_normalize_query_edges():
    assert normalize_query('  "Hello,"  ') == "Hello"
    assert normalize_query("writer's") == "writer"
    assert normalize_query("author’s") == "author"
    assert normalize_query("12345") == ""
    assert normalize_query("one two three four five six") == ""
    assert normalize_query("a" * 80) == ""
    assert normalize_query("state of the art") == "state of the art"


def test_lookup_curated_instant(temp_dict_service):
    entry = temp_dict_service.lookup_entry("Serendipity!")
    assert entry.found
    assert entry.source == "curated"
    assert entry.enriched
    assert entry.phonetic
    assert "fortuity" in entry.all_synonyms


def test_lookup_fallback_exact(temp_dict_service):
    temp_dict_service.fallback_data = {"Zyzzy": "A playful test entry"}
    with patch.object(temp_dict_service, "_lookup_wordnet", return_value=None):
        assert temp_dict_service.lookup("Zyzzy") == "A playful test entry"


def test_lookup_case_insensitive(temp_dict_service):
    temp_dict_service.fallback_data = {"glim": "A faint gleam"}
    with patch.object(temp_dict_service, "_lookup_wordnet", return_value=None):
        assert temp_dict_service.lookup("GLIM") == "A faint gleam"


def test_lookup_strip_punctuation(temp_dict_service):
    temp_dict_service.fallback_data = {"blorp": "A whimsical sound"}
    with patch.object(temp_dict_service, "_lookup_wordnet", return_value=None):
        assert temp_dict_service.lookup('"blorp",') == "A whimsical sound"


def test_lookup_not_found_returns_suggestions(temp_dict_service):
    temp_dict_service.fallback_data = {}
    with patch.object(temp_dict_service, "_lookup_wordnet", return_value=None):
        entry = temp_dict_service.lookup_entry("serendpity")
        assert not entry.found
        assert entry.source == "not_found"
        assert "serendipity" in entry.suggestions
        assert temp_dict_service.lookup("xyzqwertypoi") == "No definition found."


def test_lookup_uk_us_variant_hits_fallback(temp_dict_service):
    temp_dict_service.fallback_data = {"color": "Hue or shade."}
    with patch.object(temp_dict_service, "_lookup_wordnet", return_value=None):
        entry = temp_dict_service.lookup_entry("colour")
        assert entry.found
        assert entry.lemma == "color"


def test_load_malformed_json(temp_dict_service):
    temp_dict_service.fallback_dict_path.write_text("{bad_json", encoding="utf-8")
    temp_dict_service._load_fallback_dictionary()
    assert not temp_dict_service.fallback_dict_path.exists()
    assert temp_dict_service.fallback_data == {}


def test_cached_enriched_entry_takes_priority(temp_dict_service):
    cached = WordEntry(
        word="lucid",
        phonetic="/ˈluː.sɪd/",
        senses=[Sense(part_of_speech="adjective", definition="Expressed clearly and easy to understand.")],
        source="enriched",
        enriched=True,
    )
    temp_dict_service.store.put_cached_entry(cached)
    result = temp_dict_service.lookup_entry("LUCID")
    assert result.source == "enriched"
    assert result.phonetic == "/ˈluː.sɪd/"


def test_parse_free_dictionary_payload_and_protocol_relative_audio():
    payload = [
        {
            "word": "eloquent",
            "phonetics": [
                {"text": "/ˈel.ə.kwənt/", "audio": "//ssl.gstatic.com/dictionary/static/sounds/eloquent-us.mp3"}
            ],
            "origin": "From Latin eloqui.",
            "meanings": [
                {
                    "partOfSpeech": "adjective",
                    "synonyms": ["fluent"],
                    "antonyms": ["halting"],
                    "definitions": [
                        {
                            "definition": "Fluent or persuasive in speaking or writing.",
                            "example": "An eloquent speech.",
                            "synonyms": ["articulate"],
                            "antonyms": [],
                        }
                    ],
                }
            ],
        }
    ]
    base = WordEntry(word="eloquent", source="wordnet", senses=[Sense(part_of_speech="adjective", definition="old", synonyms=["silver-tongued"])])
    parsed = _parse_free_dictionary_payload(payload, display_word="eloquent", base_entry=base)
    assert parsed is not None
    assert parsed.enriched
    assert parsed.audio_url.startswith("https://ssl.gstatic.com/")
    assert parsed.etymology == "From Latin eloqui."
    assert "articulate" in parsed.all_synonyms
    assert "fluent" in parsed.all_synonyms
    assert "halting" in parsed.all_antonyms


def test_autocomplete_matches_curated(temp_dict_service):
    matches = temp_dict_service.autocomplete("ser")
    assert "serendipity" in matches
