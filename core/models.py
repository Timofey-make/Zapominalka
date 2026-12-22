from __future__ import annotations
from dataclasses import dataclass, field, asdict
from typing import List
import uuid


@dataclass
class WordEntry:
    id: str
    term: str  # target language (e.g., German)
    translation: str  # prompt language (e.g., Russian)
    weight: int = 3  # higher = shown more often
    correct_streak: int = 0
    total_correct: int = 0
    total_wrong: int = 0
    last_seen: float = 0.0
    mastered: bool = False

    @staticmethod
    def create(term: str, translation: str) -> "WordEntry":
        return WordEntry(
            id=uuid.uuid4().hex[:10],
            term=term.strip(),
            translation=translation.strip(),
        )

    def to_dict(self) -> dict:
        return asdict(self)

    @staticmethod
    def from_dict(data: dict) -> "WordEntry":
        defaults = WordEntry.create(data.get("term", ""), data.get("translation", ""))
        merged = {**defaults.to_dict(), **data}
        if not merged.get("id"):
            merged["id"] = defaults.id
        return WordEntry(**merged)


@dataclass
class Deck:
    name: str = "Мой словарь"
    lang_term: str = "Немецкий"
    lang_translation: str = "Русский"
    words: List[WordEntry] = field(default_factory=list)
    version: int = 1
    intro_done: bool = False

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "lang_term": self.lang_term,
            "lang_translation": self.lang_translation,
            "version": self.version,
            "intro_done": self.intro_done,
            "words": [w.to_dict() for w in self.words],
        }

    @staticmethod
    def from_dict(data: dict) -> "Deck":
        words = [WordEntry.from_dict(w) for w in data.get("words", []) if w.get("term") and w.get("translation")]
        return Deck(
            name=data.get("name", "Мой словарь"),
            lang_term=data.get("lang_term", "Немецкий"),
            lang_translation=data.get("lang_translation", "Русский"),
            version=data.get("version", 1),
            intro_done=bool(data.get("intro_done", False)),
            words=words,
        )
