"""Regenesys scoring. Pure functions, no network, no clock.

Base: the owner's tested module in the build spec, section 8.1. Changes since,
each with a test, are listed in BUILDLOG.md.
"""
from __future__ import annotations

from dataclasses import dataclass
from math import sqrt

CHOICES = 6          # pictures shown per round
PANEL = 5            # listeners per clip
QUORUM = 4           # correct picks needed to pass
MIN_GOLD = 10        # answered gold rounds before a listener's votes count
MIN_GOLD_ACC = 0.70  # share of answered gold rounds a listener must keep right
GOLD_WINDOW = 20     # only this many of the latest known-answer rounds count, so trust has to be kept up
MIN_GOLD_RIGHT = 0.60  # share of those they must get right, counting "can't tell" as not right
PLANTED_WINDOW = 8   # the same for planted wrong-language rounds
MIN_PLANTED = 3      # planted wrong-language rounds before missing them costs someone their trust
MIN_LANG_VOTES = 4   # panel votes saying "this is the target language"
RELISTEN_FAIL_PENALTY = 3.0  # clips cancelled per failed re-listen
WRONG_GOLD_COST = 0.5        # points a wrong gold pick takes away


@dataclass(frozen=True)
class Vote:
    listener: str
    owner: str                 # coldkey behind the listener
    correct: bool              # False for a wrong pick and for "can't tell"
    right_language: bool       # True only for "yes", not "mixed" or "no"


@dataclass
class Clip:
    speaker: str
    owner: str                 # coldkey behind the speaker
    language: str
    votes: list[Vote]
    audio_ok: bool = True      # duration, loudness, clipping, speech present
    duplicate: bool = False    # fingerprint matched an older clip
    relisten: list[Vote] | None = None   # fresh panel, audited clips only


@dataclass
class GoldRecord:
    right: int = 0
    wrong: int = 0
    cant_tell: int = 0

    @property
    def answered(self) -> int:
        return self.right + self.wrong

    @property
    def total(self) -> int:
        return self.answered + self.cant_tell

    @property
    def score(self) -> float:
        """(right - 0.5 * wrong) / total, never below zero. A blind guesser scores 0."""
        if self.total == 0:
            return 0.0
        return max(0.0, (self.right - WRONG_GOLD_COST * self.wrong) / self.total)


def wilson(right: float, n: int, z: float = 1.645) -> tuple[float, float]:
    """Wilson interval; z=1.645 gives one-sided 95% bounds."""
    if n == 0:
        return 0.0, 1.0
    p = right / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, c - h), min(1.0, c + h)


def language_gap(native_right: int, native_n: int, ai_right: int, ai_n: int) -> float:
    """Rate for a language, 0..1, from the clean benchmark only.

    Conservative on purpose: worst case for natives, best case for the AI.
    Scaled so that natives perfect + AI at chance = 1.
    """
    if native_n == 0 or ai_n == 0:
        return 0.0
    low, _ = wilson(native_right, native_n)
    _, high = wilson(ai_right, ai_n)
    return max(0.0, min(1.0, (low - max(high, 1 / CHOICES)) / (1 - 1 / CHOICES)))


def trusted(gold: GoldRecord | None) -> bool:
    """Enough answers, mostly right, and not "can't tell" to nearly everything. An honest "can't tell" now and then is
    free. Someone who always presses it once could sit on every panel, be paid, and sink honest clips."""
    return bool(gold and gold.answered >= MIN_GOLD
                and gold.right / gold.answered >= MIN_GOLD_ACC
                and gold.right / gold.total >= MIN_GOLD_RIGHT)


@dataclass(frozen=True)
class GoldAnswer:
    """One answer to a known-answer round. `planted` means the clip was in another language on purpose."""
    listener: str
    planted: bool
    pick: int | None
    target: int
    language_ok: str


def gold_records(answers: list[GoldAnswer]) -> dict[str, GoldRecord]:
    """Record per listener, for one language: good Hausa ears say nothing about Eggon. `answers` is oldest first, and only
    the latest count, so an honest past can't be spent on careless work later.

    Planted clips are a hurdle, not a way in. Saying "that wasn't Hausa" proves nothing about
    understanding Hausa, but someone who calls them Hausa loses all trust.
    """
    said: dict[str, list[str]] = {}
    spotted: dict[str, list[bool]] = {}
    for a in answers:
        mine = said.setdefault(a.listener, [])
        if a.planted:
            spotted.setdefault(a.listener, []).append(a.language_ok == "no")
        elif a.pick is None or a.language_ok == "mixed":
            mine.append("cant_tell")
        else:
            mine.append("right" if a.pick == a.target and a.language_ok == "yes" else "wrong")
    out = {}
    for listener, mine in said.items():
        recent = mine[-GOLD_WINDOW:]
        g = out[listener] = GoldRecord(*(recent.count(x) for x in ("right", "wrong", "cant_tell")))
        seen = spotted.get(listener, [])[-PLANTED_WINDOW:]
        if len(seen) >= MIN_PLANTED and sum(seen) / len(seen) < MIN_GOLD_ACC:
            g.right, g.wrong = 0, g.right + g.wrong
    return out


def counted_votes(speaker_owner: str, votes: list[Vote],
                  gold: dict[str, GoldRecord]) -> list[Vote]:
    """First PANEL usable votes: one per coldkey, never the speaker's own, trusted ears only."""
    seen: set[str] = set()
    good: list[Vote] = []
    for v in votes:
        if v.owner == speaker_owner or v.owner in seen or not trusted(gold.get(v.listener)):
            continue
        seen.add(v.owner)
        good.append(v)
    return good[:PANEL]


def panel_result(speaker_owner: str, votes: list[Vote],
                 gold: dict[str, GoldRecord]) -> bool | None:
    """True passed, False failed, None not enough usable votes yet."""
    good = counted_votes(speaker_owner, votes, gold)
    if len(good) < PANEL:
        return None
    return (sum(v.correct for v in good) >= QUORUM
            and sum(v.right_language for v in good) >= MIN_LANG_VOTES)


def panel_passes(speaker_owner: str, votes: list[Vote], gold: dict[str, GoldRecord]) -> bool:
    return panel_result(speaker_owner, votes, gold) is True


def speaker_balance(clips: list[Clip], gold: dict[str, GoldRecord],
                    gaps: dict[str, float]) -> dict[str, float]:
    """Points before the floor at zero. A negative balance is owed, and pay.py carries it over."""
    points: dict[str, float] = {}
    for c in clips:
        points.setdefault(c.speaker, 0.0)
        if c.duplicate or not c.audio_ok or not panel_passes(c.owner, c.votes, gold):
            continue
        rate = gaps.get(c.language, 0.0)
        if c.relisten is None:
            points[c.speaker] += rate
            continue
        again = panel_result(c.owner, c.relisten, gold)
        if again is True:
            points[c.speaker] += rate
        elif again is False:
            points[c.speaker] -= RELISTEN_FAIL_PENALTY * rate
        # None: the re-listen is unfinished, so no pay and no penalty yet
    return points


def speaker_points(clips: list[Clip], gold: dict[str, GoldRecord],
                   gaps: dict[str, float]) -> dict[str, float]:
    return {k: max(0.0, v) for k, v in speaker_balance(clips, gold, gaps).items()}


def listener_points(work: dict[str, tuple[int, float]],
                    gold: dict[str, GoldRecord]) -> dict[str, float]:
    """work = listener -> (panels answered, mean language rate of those panels)."""
    return {hk: n * rate * gold[hk].score if trusted(gold.get(hk)) else 0.0
            for hk, (n, rate) in work.items()}


def weights(speakers: dict[str, float], listeners: dict[str, float], capacity: float,
            burn_key: str, speaker_share: float = 0.6) -> dict[str, float]:
    """Final weights, summing to 1. Unearned share goes to burn_key.

    capacity = passed clips at rate 1 that would make a fully useful epoch.
    Each clip needs PANEL listens, so the listener pot fills at capacity * PANEL.
    Without a capacity, normalising would hand the whole pot to miners even
    when AI already understands the language.
    """
    if capacity <= 0:
        raise ValueError("capacity must be positive")
    out: dict[str, float] = {}
    for pts, share, full in ((speakers, speaker_share, capacity),
                             (listeners, 1 - speaker_share, capacity * PANEL)):
        total = sum(pts.values())
        if total <= 0:
            continue
        pot = share * min(1.0, total / full)
        for hk, p in pts.items():
            if p > 0:
                out[hk] = out.get(hk, 0.0) + pot * p / total
    out[burn_key] = out.get(burn_key, 0.0) + max(0.0, 1.0 - sum(out.values()))
    return out
