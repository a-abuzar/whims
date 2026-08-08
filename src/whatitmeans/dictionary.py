import json
import os
import urllib.request
import urllib.error
from typing import Dict, Optional
from .config import get_dictionary_path
from .logger import log

DICTIONARY_URL = "https://raw.githubusercontent.com/adambom/dictionary/master/dictionary.json"

class DictionaryService:
    def __init__(self) -> None:
        self.dict_path = get_dictionary_path()
        self.data: Dict[str, str] = {}
        
    def ensure_ready(self) -> None:
        """Downloads if missing, and loads into memory."""
        if not self.dict_path.exists():
            self._download_dictionary()
        self._load_dictionary()
        
    def _download_dictionary(self) -> None:
        log.info("Downloading dictionary.json...")
        try:
            req = urllib.request.Request(DICTIONARY_URL, headers={'User-Agent': 'Mozilla/5.0'})
            with urllib.request.urlopen(req, timeout=30) as response:
                content = response.read()
            with open(self.dict_path, "wb") as f:
                f.write(content)
            log.info("Download completed successfully.")
        except Exception as e:
            log.error(f"Failed to download dictionary: {e}")
            raise
            
    def _load_dictionary(self) -> None:
        try:
            with open(self.dict_path, "r", encoding="utf-8") as f:
                self.data = json.load(f)
            log.info(f"Loaded dictionary with {len(self.data)} entries.")
        except Exception as e:
            log.error(f"Dictionary file is malformed or inaccessible: {e}. Deleting.")
            if self.dict_path.exists():
                os.remove(self.dict_path)
            raise
            
    def lookup(self, word: str) -> str:
        """Looks up a word with fallback formatting (lowercase, titlecase)."""
        if not word or not self.data:
            return "No definition found."
            
        # Clean the word of surrounding punctuation/newlines
        word = word.strip().strip('.,!?;"\'()[]{}\n\r\t')
        
        if not word:
            return "No definition found."
            
        variants = [
            word,
            word.lower(),
            word.upper(),
            word.title()
        ]
        
        for variant in variants:
            if variant in self.data:
                return self.data[variant]
                
        # Basic plural/ending handling (naive)
        if word.lower().endswith('s') and word.lower()[:-1] in self.data:
            return self.data[word.lower()[:-1]]
            
        return "No definition found."
