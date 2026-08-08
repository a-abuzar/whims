import pytest
import os
from unittest.mock import patch, MagicMock
from whims.dictionary import DictionaryService

@pytest.fixture
def temp_dict_service(tmp_path):
    with patch("whims.dictionary.get_dictionary_path") as mock_path, \
         patch("whims.dictionary.get_app_data_dir") as mock_dir:
        
        mock_path.return_value = tmp_path / "dictionary.json"
        mock_dir.return_value = tmp_path
        
        service = DictionaryService()
        # Mock lemmatizer to avoid downloading nltk data during basic tests
        service.lemmatizer = MagicMock()
        service.lemmatizer.lemmatize.side_effect = lambda word, pos: word
        yield service

def test_lookup_fallback_exact(temp_dict_service):
    temp_dict_service.fallback_data = {"Hello": "A greeting"}
    with patch.object(temp_dict_service, "_lookup_wordnet", return_value=None):
        assert temp_dict_service.lookup("Hello") == "A greeting"

def test_lookup_case_insensitive(temp_dict_service):
    temp_dict_service.fallback_data = {"hello": "A greeting"}
    with patch.object(temp_dict_service, "_lookup_wordnet", return_value=None):
        assert temp_dict_service.lookup("HELLO") == "A greeting"
    
def test_lookup_strip_punctuation(temp_dict_service):
    temp_dict_service.fallback_data = {"hello": "A greeting"}
    with patch.object(temp_dict_service, "_lookup_wordnet", return_value=None):
        assert temp_dict_service.lookup('"hello",') == "A greeting"
    
def test_lookup_not_found(temp_dict_service):
    temp_dict_service.fallback_data = {"hello": "A greeting"}
    with patch.object(temp_dict_service, "_lookup_wordnet", return_value=None):
        assert temp_dict_service.lookup("world") == "No definition found."

def test_load_malformed_json(temp_dict_service, tmp_path):
    temp_dict_service.fallback_dict_path.write_text("{bad_json")
    # Should not raise exception, but should delete the file
    temp_dict_service._load_fallback_dictionary()
    assert not temp_dict_service.fallback_dict_path.exists()
