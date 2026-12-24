"""What each cheating strategy earns next to an honest speaker or listener.

SIMULATED. No people took part. Every number rests on the assumptions printed with it,
and the listener accuracies are guesses until Gate 1 gives us measured ones. Pay runs
through the real scoring code in packages/core/scoring.py.

Run: python attacks/simulate.py          (writes evidence/attacks/simulation.json and .md)
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from dataclasses import dataclass
from math import comb
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "packages")]
from attacks.deaf_picker import measure  # noqa: E402
from core.scoring import CHOICES, PANEL, QUORUM, Clip, GoldRecord, Vote, listener_points, speaker_points  # noqa: E402

RATE = {"ego": 0.8}
POOL = 60               # listeners to draw panels from
CLIPS_PER_EPOCH = 10    # one speaker's clips scored together
AUDIT = 0.15            # share of passed clips sent to a fresh panel
HONEST = dict(right=0.90, wrong=0.05, yes=0.97)   # assumed, not measured
GUESS = 1 / CHOICES


@dataclass(frozen=True)
class Ear:
    """How an honest listener reacts to a kind of clip. Whatever isn't right or wrong is "can't tell"."""
    right: float
    wrong: float
    yes: float

    def hear(self, rng):
        x = rng.random()
        return x < self.right, rng.random() < self.yes


UNDERSTOOD = Ear(HONEST["right"], HONEST["wrong"], HONEST["yes"])
MUST_GUESS = Ear(GUESS, 1 - GUESS, 0.97)          # has no idea and always picks something
SAYS_CANT_TELL = Ear(0.1 * GUESS, 0.1 * (1 - GUESS), 0.97)   # presses "can't tell" 9 times in 10
WRONG_LANGUAGE = Ear(0.90, 0.05, 0.05)            # understands the Hausa and says it isn't Eggon
MUMBLED = Ear(0.40, 0.20, 0.80)


def speaker_pay(ear: Ear, collusion: float, epochs: int, rng: random.Random, pool: int = POOL,
                duplicate: bool = False) -> dict[str, float]:
    gold = {f"l{i}": GoldRecord(18, 2) for i in range(pool)}
    friends = round(collusion * pool)

    def panel(exclude=()):
        ids = rng.sample([i for i in range(pool) if i not in exclude], PANEL)
        # a friend always picks right and always says the language is right
        return ids, [Vote(f"l{i}", f"o{i}", *((True, True) if i < friends else ear.hear(rng))) for i in ids]

    total = passed = clips_seen = 0
    for _ in range(epochs):
        clips = []
        for _ in range(CLIPS_PER_EPOCH):
            ids, votes = panel()
            ok = sum(v.correct for v in votes) >= QUORUM and sum(v.right_language for v in votes) >= QUORUM
            clip = Clip("s", "S", "ego", votes, duplicate=duplicate)
            if ok and rng.random() < AUDIT:
                clip.relisten = panel(ids)[1]
            clips.append(clip)
            passed += ok and not duplicate
            clips_seen += 1
        total += speaker_points(clips, gold, RATE)["s"]
    return {"points_per_clip": total / clips_seen, "pass_rate": passed / clips_seen}


def listener_pay(right: float, wrong: float, rounds: int, trials: int, rng: random.Random) -> float:
    out = 0.0
    for _ in range(trials):
        g = GoldRecord()
        for _ in range(rounds):
            x = rng.random()
            if x < right: g.right += 1
            elif x < right + wrong: g.wrong += 1
            else: g.cant_tell += 1
        out += listener_points({"x": (100, 0.8)}, {"x": g})["x"]
    return out / trials


def binomial_pass(p: float) -> float:
    return sum(comb(PANEL, k) * p**k * (1 - p) ** (PANEL - k) for k in range(QUORUM, PANEL + 1))


def run(epochs: int = 3000, seed: int = 20261224) -> dict:
    rng = random.Random(seed)
    honest = speaker_pay(UNDERSTOOD, 0.0, epochs, rng)
    rows = []

    def add(name, defence, limit, **result):
        share = result.pop("share")
        ok = None if limit is None else share < limit
        rows.append({"attack": name, "defence": defence, "share_of_honest_pay": round(share, 4),
                     "limit": limit, "within_limit": ok, **result})

    def speaker(name, defence, limit, ear, collusion, **k):
        r = speaker_pay(ear, collusion, epochs, rng, **k)
        add(name, defence, limit, share=r["points_per_clip"] / honest["points_per_clip"],
            pass_rate=round(r["pass_rate"], 4))

    code = "Random panels, one vote per coldkey, 4 of 5, re-listens"
    for c in (0.0, 0.1, 0.2, 0.3, 0.4, 0.5):
        speaker(f"Secret code, {c:.0%} of listeners are friends, others press can't tell", code,
                0.10 if c == 0.3 else None, SAYS_CANT_TELL, c)
    speaker("Secret code, 30% friends, others always guess", code, 0.10, MUST_GUESS, 0.3)
    speaker("Secret code, 3 friends in a pool of only 10 listeners", code, None, SAYS_CANT_TELL, 0.3, pool=10)
    speaker("Hausa for the Eggon rate, no friends", "Listeners mark the language", 0.05, WRONG_LANGUAGE, 0.0)
    speaker("Hausa for the Eggon rate, 30% friends", "Listeners mark the language", None, WRONG_LANGUAGE, 0.3)
    speaker("Old clip sent again, caught by hash or fingerprint", "Duplicate check", 1e-9, UNDERSTOOD, 0.0,
            duplicate=True)
    speaker("Old clip sent again, duplicate check fails", "New pictures every round", None, MUST_GUESS, 0.0)
    speaker('Saying "picture two"', "Picture order differs per listener", None, MUST_GUESS, 0.0)
    speaker("Mumbling to confuse AI", "AI isn't scored per clip", 1.0, MUMBLED, 0.0)
    honest_ear = listener_pay(HONEST["right"], HONEST["wrong"], 30, 4000, rng)
    add("Listener clicking at random", "Gold rounds", 0.01,
        share=listener_pay(GUESS, 1 - GUESS, 30, 4000, rng) / honest_ear)
    deaf = measure(8000, seed)
    return {
        "kind": "SIMULATION, no people took part", "seed": seed, "clips_per_row": epochs * CLIPS_PER_EPOCH,
        "assumptions": {"honest_listener": HONEST, "pool": POOL, "audit_rate": AUDIT,
                        "clips_per_epoch": CLIPS_PER_EPOCH, "choices": CHOICES, "panel": PANEL, "quorum": QUORUM},
        "honest_speaker": {k: round(v, 4) for k, v in honest.items()},
        "attacks": rows,
        "formula_check": {
            "four_pictures_must_guess": round(binomial_pass(0.3 + 0.7 / 4), 4),
            "six_pictures_must_guess": round(binomial_pass(0.3 + 0.7 / 6), 4),
            "honest_press_cant_tell": round(binomial_pass(0.3), 4)},
        "picking_without_hearing": {k: round(v, 4) for k, v in deaf.items()},
        "not_solved": ["One person holding many coldkeys counts as many friends in the rows above.",
                       "A cloned or synthetic voice that carries the right meaning would pass.",
                       "Friends who are honest on gold rounds keep their own listening pay."],
    }


def markdown(r: dict) -> str:
    a = r["assumptions"]
    out = ["# Attack simulation", "",
           f"**{r['kind']}.** Made by `python attacks/simulate.py`, seed {r['seed']}, "
           f"{r['clips_per_row']:,} simulated clips per row.", "",
           f"Assumed honest listener: right {a['honest_listener']['right']:.0%}, wrong "
           f"{a['honest_listener']['wrong']:.0%}, rest \"can't tell\". That is a guess until Gate 1. "
           f"Re-listen rate {a['audit_rate']:.0%}, pool of {a['pool']} listeners.", "",
           f"An honest speaker's clip passes {r['honest_speaker']['pass_rate']:.1%} of the time.", "",
           "| Attack | Clip passes | Earns, next to honest | Limit | Result |", "|---|---|---|---|---|"]
    for x in r["attacks"]:
        verdict = {True: "within limit", False: "**OVER LIMIT**", None: "reported only"}[x["within_limit"]]
        limit = "-" if x["limit"] is None else "0" if x["limit"] < 1e-6 else f"under {x['limit']:.0%}"
        passes = "-" if "pass_rate" not in x else f"{x['pass_rate']:.1%}"
        out.append(f"| {x['attack']} | {passes} | {x['share_of_honest_pay']:.1%} | {limit} | {verdict} |")
    f, d = r["formula_check"], r["picking_without_hearing"]
    out += ["", "## Formula check, 30% friends", "",
            f"Fake clip gets 4 of 5: four pictures {f['four_pictures_must_guess']:.1%}, six pictures "
            f"{f['six_pictures_must_guess']:.1%}, honest listeners press can't tell {f['honest_press_cant_tell']:.1%}.",
            "", "## Picking the target without hearing the clip", "",
            f"The spec's picture rule read literally: {d['spec_literal']:.1%}. Our grid: {d['ours']:.1%}. "
            f"Chance: {d['chance']:.1%}.", "", "## Not solved", ""]
    return "\n".join(out + [f"- {n}" for n in r["not_solved"]]) + "\n"


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--epochs", type=int, default=3000)
    p.add_argument("--out", type=Path, default=ROOT / "evidence" / "attacks")
    args = p.parse_args()
    result = run(args.epochs)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "simulation.json").write_text(json.dumps(result, indent=1) + "\n")
    (args.out / "simulation.md").write_text(markdown(result))
    print(markdown(result))
