from __future__ import annotations
import random
from dataclasses import dataclass, field
from typing import List, Optional
from .models import WordEntry, Deck


def normalize(text: str) -> str:
    """Normalize answer for comparison: trim and collapse spaces. Case-sensitive for nouns is handled separately."""
    return " ".join(text.strip().split())


def normalize_for_compare(text: str) -> str:
    # German nouns are capitalized; we enforce case sensitivity by comparing exact trimmed strings,
    # but allow users to not worry about extra spaces.
    return normalize(text)


STABLE_STREAK = 4
COMPLETION_RATIO = 0.9


def is_stable(w: WordEntry) -> bool:
    # "Освоено" в смысле стабильного знания: несколько правильных ответов подряд.
    return w.mastered or w.correct_streak >= STABLE_STREAK


@dataclass
class RoundState:
    deck: Deck
    round_index: int = 1
    queue: List[str] = field(default_factory=list)  # word ids in current round
    pos: int = 0
    current_id: Optional[str] = None
    last_result: Optional[dict] = None  # info about previous answer

    def words_map(self):
        return {w.id: w for w in self.deck.words}

    def active_words(self) -> List[WordEntry]:
        # Все слова остаются в пуле: освоенные повторяются реже для закрепления.
        return list(self.deck.words)

    def is_complete(self) -> bool:
        words = self.deck.words
        if not words:
            return False
        stable = sum(1 for w in words if is_stable(w))
        return (stable / len(words)) >= COMPLETION_RATIO

    def build_round(self) -> None:
        words = self.active_words()
        if not words:
            self.queue = []
            self.pos = 0
            self.current_id = None
            return

        # Split into learning and stable (mastered) words.
        learning = [w for w in words if not is_stable(w)]
        stable = [w for w in words if is_stable(w)]

        # If session is complete by criterion (>=90% stable), do a light review round
        # with a small mix so "освоенные" слова иногда повторяются, но не пропадают.
        if not learning and stable:
            review = stable[:]
            random.shuffle(review)
            self.queue = [w.id for w in review[: min(10, len(review))]]
            self.pos = 0
            self.current_id = self.queue[0] if self.queue else None
            return

        focus = learning if learning else stable
        tickets: List[str] = []
        for w in focus:
            # Higher weight = more frequent. Stable words get much lower frequency.
            if is_stable(w):
                tickets.extend([w.id] * 1)
            else:
                weight = max(1, min(6, w.weight))
                # extra boost for currently problematic words
                if w.correct_streak == 0 and w.total_wrong > 0:
                    weight = min(6, weight + 1)
                tickets.extend([w.id] * weight)
        if not tickets:
            tickets = [w.id for w in focus]
        random.shuffle(tickets)

        # Ensure every learning word appears at least once in the round.
        guaranteed = [w.id for w in focus]
        random.shuffle(guaranteed)
        cap = max(len(guaranteed), min(30, len(guaranteed) * 2))
        remaining = cap - len(guaranteed)
        fillers = [random.choice(tickets) for _ in range(max(0, remaining))]

        queue = guaranteed + fillers

        # Occasionally mix in a few mastered words for maintenance (they do NOT disappear).
        if stable and learning:
            mastered_mix_count = max(1, min(3, len(stable), len(queue) // 4 or 1))
            mix = stable[:]
            random.shuffle(mix)
            for w in mix[:mastered_mix_count]:
                queue.append(w.id)

        random.shuffle(queue)
        self.queue = queue
        self._dedupe_adjacent()
        self.pos = 0
        self.current_id = self.queue[0] if self.queue else None

    def _dedupe_adjacent(self) -> None:
        if len(self.queue) < 2:
            return
        for i in range(1, len(self.queue)):
            if self.queue[i] == self.queue[i - 1]:
                # find a swap candidate
                for j in range(i + 1, len(self.queue)):
                    if self.queue[j] != self.queue[i] and (j == len(self.queue) - 1 or self.queue[j - 1] != self.queue[i]):
                        self.queue[i], self.queue[j] = self.queue[j], self.queue[i]
                        break

    def ensure_round(self) -> None:
        if not self.queue or self.pos >= len(self.queue):
            if self.active_words():
                # new round
                if self.queue:  # finished previous
                    self.round_index += 1
                self.build_round()
            else:
                self.queue = []
                self.current_id = None

    def current_word(self) -> Optional[WordEntry]:
        self.ensure_round()
        if not self.current_id:
            return None
        return self.words_map().get(self.current_id)

    def total_in_round(self) -> int:
        return len(self.queue)

    def progress_in_round(self) -> int:
        return min(self.pos + (0 if self.current_id is None else 1), len(self.queue)) if self.queue else 0

    def submit_answer(self, answer: str) -> dict:
        w = self.current_word()
        if not w:
            return {"ok": False, "error": "no_word"}
        user = normalize_for_compare(answer)
        correct = normalize_for_compare(w.term)
        is_correct = user == correct
        result = {
            "ok": True,
            "correct": is_correct,
            "expected": w.term,
            "given": answer,
            "translation": w.translation,
            "word_id": w.id,
        }
        if is_correct:
            w.correct_streak += 1
            w.total_correct += 1
            w.weight = max(1, w.weight - 1)
            # Mark as stable/mastered after several correct answers in a row.
            if w.correct_streak >= STABLE_STREAK:
                w.mastered = True
                # Keep a small non-zero weight so the word can still reappear occasionally.
                w.weight = 1
        else:
            w.correct_streak = 0
            w.total_wrong += 1
            w.weight = min(6, w.weight + 2)
            w.mastered = False
        import time as _t
        w.last_seen = _t.time()
        self.last_result = result
        # advance
        self.pos += 1
        if self.pos < len(self.queue):
            self.current_id = self.queue[self.pos]
        else:
            self.current_id = None
            self.ensure_round()
        return result

    def stats(self) -> dict:
        words = self.deck.words
        total = len(words)
        stable = sum(1 for w in words if is_stable(w))
        mastered = sum(1 for w in words if w.mastered)
        learning = max(0, total - stable)
        hard = [w for w in words if (not is_stable(w) and (w.weight >= 4 or w.total_wrong > 0))]
        hard.sort(key=lambda x: (-x.weight, -x.total_wrong, -max(0, STABLE_STREAK - x.correct_streak)))
        progress_pct = int((stable / total) * 100) if total else 0
        return {
            "total": total,
            "mastered": mastered,
            "stable": stable,
            "learning": learning,
            "hard": hard[:10],
            "round": self.round_index,
            "round_total": self.total_in_round(),
            "round_pos": self.progress_in_round(),
            "progress_pct": progress_pct,
            "complete": self.is_complete(),
            "target_pct": int(COMPLETION_RATIO * 100),
            "stable_streak": STABLE_STREAK,
        }

    def reset_progress(self) -> None:
        for w in self.deck.words:
            w.weight = 3
            w.correct_streak = 0
            w.total_correct = 0
            w.total_wrong = 0
            w.last_seen = 0.0
            w.mastered = False
        self.round_index = 1
        self.queue = []
        self.pos = 0
        self.current_id = None
        self.last_result = None
        self.ensure_round()
