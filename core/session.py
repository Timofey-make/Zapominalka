from __future__ import annotations
import random
import re
from dataclasses import dataclass, field
from typing import List, Optional
from .models import WordEntry, Deck


def normalize(text: str) -> str:
    """Normalize answer for comparison: trim and collapse spaces."""
    return " ".join(text.strip().split())


def normalize_for_compare(text: str) -> str:
    # German answers are case-sensitive (nouns/articles matter in learning context),
    # but we ignore extra spaces.
    return normalize(text)


def normalize_loose(text: str) -> str:
    return normalize(text).casefold()


def tokenize(text: str) -> List[str]:
    return [t for t in re.split(r"\s+", normalize(text)) if t]


ARTICLES = {"der", "die", "das", "den", "dem", "des", "ein", "eine", "einen", "einem", "einer", "eines"}


def levenshtein(a: str, b: str) -> int:
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    # DP with two rows
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            ins = cur[j - 1] + 1
            delete = prev[j] + 1
            sub = prev[j - 1] + (0 if ca == cb else 1)
            cur.append(min(ins, delete, sub))
        prev = cur
    return prev[-1]


def is_minor_mistake(expected: str, given: str) -> bool:
    exp = normalize_for_compare(expected)
    got = normalize_for_compare(given)
    if not got or not exp:
        return False
    if exp == got:
        return False

    # 1) small typo (1-2 chars, or small relative distance)
    dist = levenshtein(got.casefold(), exp.casefold())
    max_len = max(len(exp), len(got))
    if dist <= 2 or (max_len >= 8 and dist <= max(2, max_len * 0.2)):
        return True

    exp_t = tokenize(exp)
    got_t = tokenize(got)

    # 2) article-only mistake (same rest, article differs/missing/extra)
    if exp_t and got_t:
        if exp_t[0].casefold() in ARTICLES and got_t[0].casefold() in ARTICLES:
            if [t.casefold() for t in exp_t[1:]] == [t.casefold() for t in got_t[1:]] and exp_t[0].casefold() != got_t[0].casefold():
                return True
        # user omitted article but rest is exact
        if exp_t[0].casefold() in ARTICLES and [t.casefold() for t in exp_t[1:]] == [t.casefold() for t in got_t]:
            return True
        if got_t[0].casefold() in ARTICLES and [t.casefold() for t in got_t[1:]] == [t.casefold() for t in exp_t]:
            return True

    # 3) compound phrase: only 1 word differs in a phrase of 3+ words
    if len(exp_t) >= 3 and len(exp_t) == len(got_t):
        diffs = [i for i, (a, b) in enumerate(zip(exp_t, got_t)) if a.casefold() != b.casefold()]
        if len(diffs) == 1:
            i = diffs[0]
            # minor if that single word is close or just article/case-ish typo
            if levenshtein(exp_t[i].casefold(), got_t[i].casefold()) <= 2 or exp_t[i].casefold() in ARTICLES or got_t[i].casefold() in ARTICLES:
                return True
            # still treat as minor "one-word slip" for longer phrases
            if len(exp_t) >= 3:
                return True

    # 4) same token count, most tokens match and total distance small
    if len(exp_t) == len(got_t) and len(exp_t) >= 2:
        same = sum(1 for a, b in zip(exp_t, got_t) if a.casefold() == b.casefold())
        if same >= len(exp_t) - 1 and dist <= 3:
            return True

    return False


STABLE_STREAK = 3
COMPLETION_RATIO = 0.9


def is_stable(w: WordEntry) -> bool:
    # "Освоено"/стабильно: несколько правильных ответов подряд.
    return w.mastered or w.correct_streak >= STABLE_STREAK


@dataclass
class RoundState:
    deck: Deck
    round_index: int = 0
    queue: List[str] = field(default_factory=list)  # word ids in current round
    pos: int = 0
    current_id: Optional[str] = None
    last_result: Optional[dict] = None  # info about previous answer
    mode: str = "main"  # intro | main | review_learned

    def words_map(self):
        return {w.id: w for w in self.deck.words}

    def active_words(self) -> List[WordEntry]:
        # Main training: words that are not yet stable.
        return [w for w in self.deck.words if not is_stable(w)]

    def learned_words(self) -> List[WordEntry]:
        words = [w for w in self.deck.words if is_stable(w)]
        words.sort(key=lambda x: (-x.last_seen, x.term.casefold()))
        return words

    def is_complete(self) -> bool:
        words = self.deck.words
        if not words:
            return False
        stable = sum(1 for w in words if is_stable(w))
        return (stable / len(words)) >= COMPLETION_RATIO

    def _dedupe_adjacent(self) -> None:
        if len(self.queue) < 2:
            return
        for i in range(1, len(self.queue)):
            if self.queue[i] == self.queue[i - 1]:
                for j in range(i + 1, len(self.queue)):
                    if self.queue[j] != self.queue[i] and (j == len(self.queue) - 1 or self.queue[j - 1] != self.queue[i]):
                        self.queue[i], self.queue[j] = self.queue[j], self.queue[i]
                        break

    def _set_queue(self, ids: List[str]) -> None:
        self.queue = ids
        self._dedupe_adjacent()
        self.pos = 0
        self.current_id = self.queue[0] if self.queue else None

    def build_intro_round(self) -> None:
        ids = [w.id for w in self.deck.words]
        self.mode = "intro"
        self.round_index = 0
        self._set_queue(ids)

    def build_main_round(self) -> None:
        self.mode = "main"
        words = self.active_words()
        if not words:
            # all stable: keep empty queue; UI can suggest review mode
            self.queue = []
            self.pos = 0
            self.current_id = None
            return

        tickets: List[str] = []
        for w in words:
            weight = max(1, min(6, w.weight))
            if w.correct_streak == 0 and w.total_wrong > 0:
                weight = min(6, weight + 1)
            tickets.extend([w.id] * weight)
        random.shuffle(tickets)

        guaranteed = [w.id for w in words]
        random.shuffle(guaranteed)
        cap = max(len(guaranteed), min(30, len(guaranteed) * 2))
        remaining = cap - len(guaranteed)
        fillers = [random.choice(tickets) for _ in range(max(0, remaining))]
        queue = guaranteed + fillers
        random.shuffle(queue)
        self._set_queue(queue)

    def build_review_round(self) -> None:
        self.mode = "review_learned"
        learned = self.learned_words()
        if not learned:
            self.queue = []
            self.pos = 0
            self.current_id = None
            return
        ids = [w.id for w in learned]
        random.shuffle(ids)
        # keep review rounds manageable
        self._set_queue(ids[: max(1, min(25, len(ids)))])

    def start_main_training(self) -> None:
        self.round_index = 1 if self.round_index < 1 else self.round_index
        self.build_main_round()

    def start_learned_review(self) -> None:
        self.round_index = 1 if self.round_index < 1 else self.round_index
        self.build_review_round()

    def ensure_round(self) -> None:
        if self.queue and self.pos < len(self.queue) and self.current_id:
            return

        if not self.deck.words:
            self.queue = []
            self.pos = 0
            self.current_id = None
            return

        # Backward compatibility: don't force intro for already-started decks.
        if not self.deck.intro_done and any((w.total_correct or w.total_wrong or w.last_seen) for w in self.deck.words):
            self.deck.intro_done = True

        # First-time intro round for a new list
        if not self.deck.intro_done and self.mode != "review_learned":
            self.build_intro_round()
            return

        if self.mode == "review_learned":
            # regenerate review round if there are learned words
            if self.learned_words():
                self.round_index += 1 if self.queue else 0
                self.build_review_round()
            else:
                self.mode = "main"
                self.build_main_round()
            return

        # main mode
        if self.active_words():
            if self.queue:  # finished previous
                self.round_index += 1
            else:
                self.round_index = max(1, self.round_index)
            self.build_main_round()
        else:
            # No active words left (all learned). Keep queue empty.
            self.queue = []
            self.pos = 0
            self.current_id = None
            self.mode = "main"

    def current_word(self) -> Optional[WordEntry]:
        self.ensure_round()
        if not self.current_id:
            return None
        return self.words_map().get(self.current_id)

    def total_in_round(self) -> int:
        return len(self.queue)

    def progress_in_round(self) -> int:
        return min(self.pos + (0 if self.current_id is None else 1), len(self.queue)) if self.queue else 0

    def _advance(self) -> None:
        self.pos += 1
        if self.pos < len(self.queue):
            self.current_id = self.queue[self.pos]
        else:
            self.current_id = None
            # if intro just finished, mark done and move to main
            if self.mode == "intro":
                self.deck.intro_done = True
                self.round_index = 1
                self.build_main_round()
            else:
                self.ensure_round()

    def _reinsert_soon(self, word_id: str, within: int = 2) -> None:
        # Insert after 1..within items, but not past the end in a weird way.
        if not self.queue:
            self.queue = [word_id]
            self.pos = 0
            self.current_id = word_id
            return
        offset = random.randint(1, max(1, within))
        insert_at = min(len(self.queue), self.pos + 1 + offset)
        # avoid placing immediately adjacent to same id
        if insert_at > 0 and insert_at - 1 < len(self.queue) and self.queue[insert_at - 1] == word_id:
            insert_at = min(len(self.queue), insert_at + 1)
        self.queue.insert(insert_at, word_id)

    def submit_answer(self, answer: str) -> dict:
        w = self.current_word()
        if not w:
            return {"ok": False, "error": "no_word"}
        user = normalize_for_compare(answer)
        correct = normalize_for_compare(w.term)
        is_correct = user == correct
        minor = False
        if not is_correct:
            minor = is_minor_mistake(w.term, answer)

        result = {
            "ok": True,
            "correct": is_correct,
            "minor": minor,
            "expected": w.term,
            "given": answer,
            "translation": w.translation,
            "word_id": w.id,
            "mode": self.mode,
        }

        import time as _t
        w.last_seen = _t.time()

        if self.mode == "intro":
            # Intro round: gentle checking, goal is to rewrite and remember.
            if is_correct:
                w.correct_streak = max(w.correct_streak, 1)
                w.total_correct += 1
                w.weight = max(1, min(w.weight, 3))
            else:
                # Do not punish hard in intro; just show correction and reinsert soon.
                w.total_wrong += 1
                w.correct_streak = 0
                w.weight = min(6, max(w.weight, 3))
                self._reinsert_soon(w.id, within=2)
                result["reinserted"] = True
            self._advance()
            self.last_result = result
            return result

        if is_correct:
            w.correct_streak += 1
            w.total_correct += 1
            w.weight = max(1, w.weight - 1)
            if w.correct_streak >= STABLE_STREAK:
                w.mastered = True
                w.weight = 1
        else:
            w.correct_streak = 0
            w.total_wrong += 1
            if minor:
                # Mild penalty + quick retry while memory is fresh.
                w.weight = min(6, w.weight + 1)
                w.mastered = False
                self._reinsert_soon(w.id, within=2)
                result["reinserted"] = True
            else:
                w.weight = min(6, w.weight + 2)
                w.mastered = False

        self.last_result = result
        self._advance()
        return result

    def return_to_learning(self, word_id: str) -> bool:
        w = self.words_map().get(word_id)
        if not w:
            return False
        w.mastered = False
        w.correct_streak = 0
        w.weight = max(3, w.weight)
        # if we are in main mode with empty queue (all learned), rebuild
        if self.mode == "main" and not self.queue:
            self.build_main_round()
        return True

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
            "mode": self.mode,
        }

    def reset_progress(self) -> None:
        for w in self.deck.words:
            w.weight = 3
            w.correct_streak = 0
            w.total_correct = 0
            w.total_wrong = 0
            w.last_seen = 0.0
            w.mastered = False
        self.deck.intro_done = False
        self.round_index = 0
        self.queue = []
        self.pos = 0
        self.current_id = None
        self.last_result = None
        self.mode = "intro"
        self.ensure_round()
