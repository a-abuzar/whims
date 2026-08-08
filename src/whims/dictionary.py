import json
import os
import urllib.request
import re
from typing import Dict, Optional
from pathlib import Path
import nltk
from nltk.corpus import wordnet as wn
from nltk.stem import WordNetLemmatizer

from .config import get_dictionary_path, get_app_data_dir
from .logger import log

FALLBACK_JSON_URL = "https://raw.githubusercontent.com/adambom/dictionary/master/dictionary.json"

class DictionaryService:
    def __init__(self) -> None:
        self.fallback_dict_path = get_dictionary_path()
        self.nltk_data_dir = str(get_app_data_dir() / "nltk_data")
        nltk.data.path.append(self.nltk_data_dir)
        self.fallback_data: Dict[str, str] = {}
        self.lemmatizer = None

    def ensure_ready(self) -> None:
        """Downloads WordNet and fallback JSON if missing, and loads into memory."""
        # Download NLTK corpora
        try:
            nltk.data.find('corpora/wordnet.zip', paths=[self.nltk_data_dir])
        except LookupError:
            log.info("Downloading WordNet data...")
            nltk.download('wordnet', download_dir=self.nltk_data_dir)
            nltk.download('omw-1.4', download_dir=self.nltk_data_dir)
            log.info("WordNet download complete.")
            
        self.lemmatizer = WordNetLemmatizer()

        # Download fallback JSON
        if not self.fallback_dict_path.exists():
            self._download_fallback_dictionary()
            
        self._load_fallback_dictionary()
        
        # Preload WordNet into memory to prevent lag on the very first lookup
        log.info("Preloading WordNet database...")
        wn.synsets('test')
        log.info("Dictionary system ready.")

    def _download_fallback_dictionary(self) -> None:
        log.info("Downloading fallback dictionary.json...")
        try:
            req = urllib.request.Request(FALLBACK_JSON_URL, headers={'User-Agent': 'Mozilla/5.0'})
            with urllib.request.urlopen(req, timeout=30) as response:
                content = response.read()
            with open(self.fallback_dict_path, "wb") as f:
                f.write(content)
            log.info("Fallback download completed successfully.")
        except Exception as e:
            log.error(f"Failed to download fallback dictionary: {e}")
            raise

    def _load_fallback_dictionary(self) -> None:
        try:
            with open(self.fallback_dict_path, "r", encoding="utf-8") as f:
                self.fallback_data = json.load(f)
            log.info(f"Loaded fallback dictionary with {len(self.fallback_data)} entries.")
        except Exception as e:
            log.error(f"Fallback dictionary file is malformed or inaccessible: {e}. Deleting.")
            if self.fallback_dict_path.exists():
                os.remove(self.fallback_dict_path)

    def lookup(self, word: str) -> str:
        """Robust lookup with morphological processing and dual dictionaries."""
        if not word:
            return "No definition found."

        # Strip surrounding punctuation
        word = word.strip().strip('.,!?;"\'()[]{}\n\r\t')
        if not word:
            return "No definition found."

        word_lower = word.lower()

        # 1. Direct WordNet Lookup
        defn = self._lookup_wordnet(word_lower)
        if defn:
            return defn

        # 2. Direct Fallback Lookup
        defn = self._lookup_fallback(word)
        if defn:
            return defn
            
        # 3. Morphological variations via Lemmatizer
        if self.lemmatizer:
            pos_tags = ['n', 'v', 'a', 'r']
            for pos in pos_tags:
                lemma = self.lemmatizer.lemmatize(word_lower, pos)
                if lemma != word_lower:
                    defn = self._lookup_wordnet(lemma)
                    if defn:
                        return f"({lemma})\n" + defn
                    defn = self._lookup_fallback(lemma)
                    if defn:
                        return f"({lemma})\n" + defn

        # 4. Handle trailing apostrophes / possessives manually
        if word_lower.endswith("'s") or word_lower.endswith("’s"):
            base = word_lower[:-2]
            defn = self._lookup_wordnet(base) or self._lookup_fallback(base)
            if defn:
                return f"({base})\n" + defn

        return "No definition found."

    def _lookup_wordnet(self, word: str) -> Optional[str]:
        synsets = wn.synsets(word)
        if not synsets:
            return None
            
        # Collect the top definitions (up to 3)
        definitions = []
        for i, syn in enumerate(synsets[:3], 1):
            pos = syn.pos()
            # Map pos to readable format
            pos_map = {'n': 'noun', 'v': 'verb', 'a': 'adj', 's': 'adj', 'r': 'adv'}
            readable_pos = pos_map.get(pos, pos)
            definitions.append(f"{i}. [{readable_pos}] {syn.definition().capitalize()}")
            
        return "\n".join(definitions)

    def _lookup_fallback(self, word: str) -> Optional[str]:
        variants = [word, word.lower(), word.upper(), word.title()]
        for variant in variants:
            if variant in self.fallback_data:
                return self.fallback_data[variant]
        return None
