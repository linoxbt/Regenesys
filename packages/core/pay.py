"""Votes in, weights out. One pure function, so the validator and anyone checking it do the same sums.

`facts` is what one epoch rests on, and it's exactly what goes into the evidence file:

    clips      [{id, speaker, language, outcome, target, panel: [vote], audit: [vote] or null, audit_short, ...}]
               audit_short means the second panel never filled, so the first one stands. Its listeners are still paid
               outcome is "heard", "withdrawn", or why nobody was asked to listen, such as "duplicate"
               a vote is {listener, pick, language_ok}. pick is a picture, or null for "can't tell"
    gold       {language: [{listener, planted, pick, target, language_ok}]}, every known-answer round so far
    benchmark  {language: {native_right, native_n, ai_right, ai_n}}, from the clean test only
    owners     {person: coldkey}. Someone missing counts as their own owner
    debts      {speaker: points still owed from failed re-listens}
    registered the hotkeys on the subnet now. Anyone else's share is burned
    capacity, burn
"""
from __future__ import annotations

from core.scoring import (Clip, GoldAnswer, Vote, gold_records, language_gap, listener_points, panel_result, speaker_balance,
                          weights)

PLACES = 9      # rounding, so the same sums give the same file on any machine


def votes(raw: list[dict], target: int, owners: dict[str, str]) -> list[Vote]:
    return [Vote(v["listener"], owners.get(v["listener"], v["listener"]), v["pick"] is not None and v["pick"] == target,
                 v["language_ok"] == "yes") for v in raw]


def settle(facts: dict) -> dict:
    owners = facts["owners"]
    rates = {x: round(language_gap(**b), PLACES) for x, b in sorted(facts["benchmark"].items())}
    gold = {x: gold_records([GoldAnswer(**a) for a in answers]) for x, answers in facts["gold"].items()}
    balance = {who: -owed for who, owed in facts["debts"].items()}
    heard: dict[str, float] = {}
    results: dict[str, str] = {}
    for language in sorted({c["language"] for c in facts["clips"]}):
        g, clips, answered = gold.get(language, {}), [], {}
        for c in facts["clips"]:
            if c["language"] != language:
                continue
            owner = owners.get(c["speaker"], c["speaker"])
            clip = Clip(c["speaker"], owner, language, votes(c["panel"], c["target"], owners),
                        audio_ok=c["outcome"] in ("heard", "duplicate"), duplicate=c["outcome"] == "duplicate",
                        relisten=None if c["audit"] is None or c.get("audit_short") else votes(c["audit"], c["target"], owners))
            clips.append(clip)
            results[c["id"]] = c["outcome"] if c["outcome"] != "heard" else _result(clip, g)
            for v in c["panel"] + (c["audit"] or []):       # listening is paid whatever the panel decided
                answered[v["listener"]] = answered.get(v["listener"], 0) + 1
        for who, points in speaker_balance(clips, g, rates).items():
            balance[who] = balance.get(who, 0.0) + points
        for who, points in listener_points({w: (n, rates.get(language, 0.0)) for w, n in answered.items()}, g).items():
            heard[who] = heard.get(who, 0.0) + points
    here = set(facts["registered"])
    speakers = {w: p for w, p in balance.items() if p > 0}
    shares = weights(speakers, heard, facts["capacity"], facts["burn"])
    paid = {w: round(s, PLACES) for w, s in sorted(shares.items()) if w in here and w != facts["burn"] and round(s, PLACES) > 0}
    paid[facts["burn"]] = round(1 - sum(paid.values()), PLACES)
    return {"rates": rates, "clips": results,
            "speakers": {w: round(p, PLACES) for w, p in sorted(speakers.items())},
            "listeners": {w: round(p, PLACES) for w, p in sorted(heard.items()) if p > 0},
            "debts": {w: round(-p, PLACES) for w, p in sorted(balance.items()) if round(-p, PLACES) > 0},
            "weights": paid}


def _result(clip: Clip, gold) -> str:
    first = panel_result(clip.owner, clip.votes, gold)
    if first is None:
        return "undecided"
    if not first:
        return "failed"
    if clip.relisten is None:
        return "passed"
    return {True: "passed twice", False: "failed the second panel", None: "undecided"}[
        panel_result(clip.owner, clip.relisten, gold)]
