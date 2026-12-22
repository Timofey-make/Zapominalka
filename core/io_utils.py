from __future__ import annotations
import json
import base64
import zlib
from typing import List, Tuple
from .models import Deck, WordEntry


SEPARATORS = ["\t", " — ", " – ", " - ", ";", ":", "="]


def parse_bulk_text(text: str) -> List[Tuple[str, str]]:
    """Parse lines like 'Hund - собака' into (term, translation)."""
    pairs: List[Tuple[str, str]] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        # try separators in order
        term, trans = None, None
        for sep in SEPARATORS:
            if sep in line:
                left, right = line.split(sep, 1)
                left, right = left.strip(), right.strip()
                if left and right:
                    term, trans = left, right
                    break
        if term is None:
            # try split by multiple spaces
            parts = [p for p in line.split("  ") if p.strip()]
            if len(parts) == 2:
                term, trans = parts[0].strip(), parts[1].strip()
        if term and trans:
            pairs.append((term, trans))
    return pairs


def deck_from_bulk(text: str, name: str = "Мой словарь", lang_term: str = "Немецкий", lang_translation: str = "Русский") -> Deck:
    deck = Deck(name=name, lang_term=lang_term, lang_translation=lang_translation)
    for term, trans in parse_bulk_text(text):
        deck.words.append(WordEntry.create(term, trans))
    return deck


def merge_into_deck(deck: Deck, text: str) -> int:
    existing = {(w.term.strip().lower(), w.translation.strip().lower()) for w in deck.words}
    added = 0
    for term, trans in parse_bulk_text(text):
        key = (term.strip().lower(), trans.strip().lower())
        if key in existing:
            continue
        deck.words.append(WordEntry.create(term, trans))
        existing.add(key)
        added += 1
    return added


def export_deck_json(deck: Deck, include_progress: bool = True) -> str:
    data = deck.to_dict()
    if not include_progress:
        for w in data.get("words", []):
            w["weight"] = 3
            w["correct_streak"] = 0
            w["total_correct"] = 0
            w["total_wrong"] = 0
            w["last_seen"] = 0.0
            w["mastered"] = False
    return json.dumps(data, ensure_ascii=False, indent=2)


def import_deck_json(text: str) -> Deck:
    data = json.loads(text)
    # support either a deck object or a raw list
    if isinstance(data, list):
        deck = Deck()
        for item in data:
            if isinstance(item, dict) and item.get("term") and item.get("translation"):
                deck.words.append(WordEntry.from_dict(item))
        return deck
    if isinstance(data, dict):
        if "words" in data:
            return Deck.from_dict(data)
    raise ValueError("Неподдерживаемый формат словаря")


def encode_share_code(deck: Deck, include_progress: bool = True) -> str:
    payload = export_deck_json(deck, include_progress=include_progress).encode("utf-8")
    compressed = zlib.compress(payload, level=9)
    b64 = base64.urlsafe_b64encode(compressed).decode("ascii")
    return "ZAP1:" + b64


def decode_share_code(code: str) -> Deck:
    raw = code.strip()
    if raw.startswith("ZAP1:"):
        raw = raw[5:]
    # be forgiving about whitespace/newlines
    raw = "".join(raw.split())
    try:
        compressed = base64.urlsafe_b64decode(raw.encode("ascii"))
        payload = zlib.decompress(compressed)
        return import_deck_json(payload.decode("utf-8"))
    except Exception:
        # maybe it's plain json
        try:
            return import_deck_json(code)
        except Exception:
            # maybe plain bulk text
            pairs = parse_bulk_text(code)
            if pairs:
                deck = Deck()
                for t, tr in pairs:
                    deck.words.append(WordEntry.create(t, tr))
                return deck
            raise


def deck_to_plain_text(deck: Deck) -> str:
    lines = [f"# {deck.name}", f"# {deck.lang_term} - {deck.lang_translation}", ""]
    for w in deck.words:
        lines.append(f"{w.term} - {w.translation}")
    return "\n".join(lines)
