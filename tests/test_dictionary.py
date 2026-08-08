import pytest
import os
from unittest.mock import patch
from whatitmeans.dictionary import DictionaryService

@pytest.fixture
def temp_dict_service(tmp_path):
    with patch("whatitmeans.dictionary.get_dictionary_path") as mock_path:
        mock_path.return_value = tmp_path / "dictionary.json"
        service = DictionaryService()
        yield service

def test_lookup_exact(temp_dict_service):
    temp_dict_service.data = {"Hello": "A greeting"}
    assert temp_dict_service.lookup("Hello") == "A greeting"

def test_lookup_case_insensitive(temp_dict_service):
    temp_dict_service.data = {"hello": "A greeting"}
    assert temp_dict_service.lookup("HELLO") == "A greeting"
    
def test_lookup_strip_punctuation(temp_dict_service):
    temp_dict_service.data = {"hello": "A greeting"}
    assert temp_dict_service.lookup('"hello",') == "A greeting"
    
def test_lookup_not_found(temp_dict_service):
    temp_dict_service.data = {"hello": "A greeting"}
    assert temp_dict_service.lookup("world") == "No definition found."

def test_load_malformed_json(temp_dict_service, tmp_path):
    temp_dict_service.dict_path.write_text("{bad_json")
    with pytest.raises(Exception):
        temp_dict_service._load_dictionary()
    # It should delete the file
    assert not temp_dict_service.dict_path.exists()
