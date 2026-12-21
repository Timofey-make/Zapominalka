from __future__ import annotations
import os
import json
from pathlib import Path
from typing import Optional
from .models import Deck
from .io_utils import export_deck_json, import_deck_json


APP_NAME = "zapominalka"


def get_storage_dir() -> Path:
    # Flet sets these env vars on mobile/desktop when using storage paths
    for key in ("FLET_APP_STORAGE_DATA", "FLET_APP_STORAGE_TEMP"):
        val = os.environ.get(key)
        if val:
            p = Path(val)
            p.mkdir(parents=True, exist_ok=True)
            return p
    # desktop fallback: user profile dir
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    p = Path(base) / APP_NAME
    p.mkdir(parents=True, exist_ok=True)
    return p


def deck_path() -> Path:
    return get_storage_dir() / "deck.json"


def load_deck() -> Deck:
    p = deck_path()
    if not p.exists():
        return default_deck()
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        deck = import_deck_json(json.dumps(data, ensure_ascii=False))
        if not deck.words:
            return default_deck()
        return deck
    except Exception:
        return default_deck()


def save_deck(deck: Deck) -> None:
    p = deck_path()
    p.write_text(export_deck_json(deck, include_progress=True), encoding="utf-8")


def default_deck() -> Deck:
    """Starter demo deck so the app is usable immediately."""
    from .models import WordEntry
    deck = Deck(name="Немецкий: базовые слова", lang_term="Немецкий", lang_translation="Русский")
    samples = [
        ("der Hund", "собака"),
        ("die Katze", "кошка"),
        ("das Haus", "дом"),
        ("die Straße", "улица"),
        ("der Apfel", "яблоко"),
        ("das Buch", "книга"),
        ("der Tisch", "стол"),
        ("der Stuhl", "стул"),
        ("die Schule", "школа"),
        ("der Lehrer", "учитель"),
        ("die Zeit", "время"),
        ("das Wasser", "вода"),
        ("die Milch", "молоко"),
        ("das Brot", "хлеб"),
        ("die Stadt", "город"),
        ("der Freund", "друг"),
        ("die Familie", "семья"),
        ("die Arbeit", "работа"),
        ("fragen", "спрашивать"),
        ("antworten", "отвечать"),
        ("lernen", "учить"),
        ("sprechen", "говорить"),
        ("lesen", "читать"),
        ("schreiben", "писать"),
        ("verstehen", "понимать"),
    ]
    for term, tr in samples:
        deck.words.append(WordEntry.create(term, tr))
    return deck
