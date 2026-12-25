"""Check our claims yourself. No keys, no account, nothing to install beyond Python 3.12.

    make verify         or: python3 scripts/verify.py [--runs FOLDER] [--skip-simulation]

It redoes the sums in every published run, checks that no file was changed, and repeats the attack
simulation of the scoring formula. The longer one, against the real server, is `python attacks/system.py`.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "packages")]

from chain import NETWORKS  # noqa: E402
from core import config, evidence, scoring  # noqa: E402
from core.pay import settle  # noqa: E402
from core.pay import votes as read_votes  # noqa: E402
from core.scoring import GoldAnswer, gold_records, panel_result  # noqa: E402

RATES = ROOT / "evidence" / "benchmark" / "rates.json"


def close(a: dict, b: dict, within: float) -> bool:
    return all(abs(a.get(k, 0) - b.get(k, 0)) <= within for k in {*a, *b})


def same_answer(a: dict, b: dict) -> bool:
    """Somebody who deletes everything becomes a random "gone" label. Nothing else about an old answer may change."""
    return all(a[k] == b[k] for k in a if k != "listener") and (a["listener"] == b["listener"] or b["listener"].startswith("gone"))


def missing(old: list[dict], new: list[dict]) -> int:
    """How many earlier known-answer rounds are gone from, or changed in, a later list. New ones may come in between."""
    rest = iter(new)
    if all(any(same_answer(x, y) for y in rest) for x in old):
        return 0
    kept = [0] * (len(new) + 1)             # the most that still line up, in order
    for x in old:
        row = [0]
        for i, y in enumerate(new):
            row.append(kept[i] + 1 if same_answer(x, y) else max(row[-1], kept[i + 1]))
        kept = row
    return len(old) - kept[-1]


def check_run(folder: Path, say) -> dict:
    """Every claim one run makes. Returns its first entry. A record that leaves out what we'd need fails: it isn't skipped."""
    try:
        entries = evidence.read(folder)
        say("Every file follows from the one before it", bool(entries), f"{len(entries)} files, ends in {evidence.head(folder)[:12]}")
    except evidence.Broken as e:
        say("Every file follows from the one before it", False, str(e))
        return {}
    try:
        return _check(entries, say)
    except (KeyError, TypeError, IndexError, AttributeError, ValueError) as e:
        say("The record has everything these checks need", False, f"{type(e).__name__}: {e}")
        return entries[0] if entries else {}


def _check(entries: list[dict], say) -> dict:
    start, epochs = entries[0], [e for e in entries if e["kind"] == "epoch"]
    named = {k: [e for e in entries if e["kind"] == k] for k in ("sent", "seen", "paid")}
    sent, seen, paid = ({e["epoch"]: e for e in named[k]} for k in ("sent", "seen", "paid"))
    ours = {k: getattr(scoring, k) for k in config.SCORING_RULES} | {k: getattr(config, k) for k in config.ROUND_RULES}
    say("The rules are the ones in this code, and all of them are written down", start["rules"] == ours, f"{len(ours)} rules")
    say("The run says which network it was on, and calls the private one simulated",
        start["network"] in NETWORKS and (start["network"] == "local") == start["simulated"]
        and ("SIMULATED" in start["note"]) == start["simulated"], start["network"])
    say("It ran on code that was saved, with no changes on top", bool(re.fullmatch("[0-9a-f]{40}", start["code"])), start["code"][:12])
    burn = epochs[0]["facts"]["burn"] if epochs else None
    say("The rates and capacity never changed mid-run",
        all(e["facts"]["benchmark"] == start["benchmark"] and e["facts"]["capacity"] == start["capacity"] for e in epochs)
        and len({e["facts"]["burn"] for e in epochs}) == 1)
    if not start["simulated"]:
        measured = json.loads(RATES.read_text())["languages"] if RATES.exists() else {}
        say("The rates are the ones our published test measured", all(measured.get(x) == b for x, b in start["benchmark"].items()))

    clips = [(e, c) for e in epochs for c in e["facts"]["clips"]]
    votes = [(e["facts"]["owners"], c, v) for e, c in clips for v in c["panel"] + (c["audit"] or [])]
    say("Redoing the sums from the raw votes gives the same pay", bool(epochs) and all(settle(e["facts"]) == e["result"] for e in epochs),
        f"{len(epochs)} epochs, {len(clips)} clips, {len(votes)} votes")
    say("No clip was paid twice", len({c["id"] for _, c in clips}) == len(clips))
    say("Every person's coldkey is written down", all(
        who in e["facts"]["owners"] or who.startswith("gone")
        for e, c in clips for who in [c["speaker"], *(v["listener"] for v in c["panel"] + (c["audit"] or []))]))
    say("Nobody judged a clip from their own coldkey",
        all(o.get(v["listener"], v["listener"]) != o.get(c["speaker"], c["speaker"]) for o, c, v in votes))
    say("No coldkey heard the same clip twice", all(
        len({e["facts"]["owners"].get(v["listener"], v["listener"]) for v in heard}) == len(heard)
        for e, c in clips for heard in [c["panel"] + (c["audit"] or [])]))
    # A run names the words its speakers agreed to. The first runs didn't yet, and those words were 3.0. docs/CONSENT.md has both
    wording = start.get("consent", "3.0")
    say("Every clip that was heard has consent on record, for a public record", wording in config.PUBLIC_RECORD_CONSENTS
        and all(c["consent_version"] == wording for _, c in clips if c["outcome"] == "heard"), f"version {wording}")

    def label_fits(e: dict, c: dict) -> bool:
        if c["outcome"] == "heard":
            return True
        if c["outcome"] == "withdrawn":         # only the speaker's leaving does that, and then their name is gone too
            return c["speaker"].startswith("gone")
        if c["outcome"] not in ("unheard", "damaged"):           # refused before anyone was asked, so nobody can have voted
            return c["outcome"] in ("duplicate", "bad audio", "wrong hash", "no consent") and not c["panel"] and not c["audit"]
        # both of these end a clip only while its panel was still undecided
        gold = gold_records([GoldAnswer(**a) for a in e["facts"]["gold"].get(c["language"], [])])
        return panel_result(e["facts"]["owners"].get(c["speaker"], c["speaker"]), read_votes(c["panel"], c["target"], e["facts"]["owners"]), gold) is None
    say("No clip that was judged is written down as something else", all(label_fits(e, c) for e, c in clips))
    last, changed = {}, 0
    for e in epochs:
        for language, answers in e["facts"]["gold"].items():
            changed += missing(last.get(language, []), answers)
            last[language] = answers
    retired = sum(e["facts"].get("retired", 0) for e in epochs)
    say("Known answers given earlier were never changed or removed later", changed <= retired,
        f"{retired} from clips that were taken out" if retired else "")
    owed: dict = {}
    carried = []
    for e in epochs:
        carried.append(e["facts"]["debts"] == owed)
        owed = e["result"]["debts"]
    say("Points owed for failed re-listens were carried over", all(carried))
    say("Every epoch hands out exactly 1, and never a negative share",
        all(abs(sum(e["result"]["weights"].values()) - 1) < 1e-6 and min(e["result"]["weights"].values()) >= 0 for e in epochs))

    def expected(e: dict) -> dict:
        uid, out = {h: u for u, h in sent[e["epoch"]]["hotkeys"].items()}, {}
        for hotkey, share in e["result"]["weights"].items():
            to = uid.get(hotkey, uid.get(e["facts"]["burn"]))
            out[to] = out.get(to, 0) + share
        return out

    at = {(e["kind"], e["epoch"]): e["n"] for e in entries if "epoch" in e}
    numbers = [e["epoch"] for e in epochs]
    say("Each epoch is there once, and was sent, seen and paid once, in that order",
        numbers == list(range(1, len(epochs) + 1)) and all(len(v) == len({e["epoch"] for e in v}) for v in named.values())
        and all(at[later, n] > at.get((sooner, n), 10**9) for sooner, later in (("epoch", "sent"), ("sent", "seen"), ("seen", "paid"))
                for n in (e["epoch"] for e in named[later])))
    # The last one may have been cut off by the end of the run. Any other gap means somebody's pay went nowhere.
    say("Every epoch but the last was paid by the chain", bool(paid) and set(numbers[:-1]) <= set(paid), f"{len(paid)} of {len(epochs)} epochs")
    done = [e for e in epochs if e["epoch"] in sent]
    say("The weights sent are the pay worked out from the votes",
        all(close(expected(e), sent[e["epoch"]]["uids"], 1e-6) for e in done), f"{len(done)} of {len(epochs)} epochs sent")
    say("What the chain showed is what was sent", all(close(sent[n]["uids"], s["uids"], 1e-4) for n, s in seen.items() if n in sent)
        and set(seen) <= set(sent), f"{len(seen)} read back")
    burns = {n: {u for u, h in e["hotkeys"].items() if h == burn} for n, e in sent.items()}
    # When everything was to be burned and the chain gave nobody anything, nobody was paid either way. That's the only gap allowed
    nothing = [n for n, p in paid.items() if n in sent and not p["uids"] and {u for u, x in sent[n]["uids"].items() if x} <= burns[n]]
    say("The chain paid in the shares that were sent", all(
        n in seen and p["block"] > seen[n]["block"] and (n in nothing or close(sent[n]["uids"], p["uids"], 2e-4)) for n, p in paid.items()),
        f"{len(paid)} paid")
    if nothing:
        print(f"        In {len(nothing)} of them everything was to be burned, and the chain gave nobody a share. It didn't act on this")
        print("        validator's shares then, because other stake on the subnet outweighed it. See docs/TESTNET.md")
    burned = sorted({w for e in epochs for w in (*e["result"]["speakers"], *e["result"]["listeners"]) if w not in e["facts"]["registered"]
                     and not w.startswith("gone")})
    if burned:
        print(f"        Their pay was burned, because the record says they'd left the subnet: {', '.join(burned)}")
    return start


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--runs", type=Path, default=ROOT / "evidence" / "runs")
    p.add_argument("--skip-simulation", action="store_true")
    a = p.parse_args()
    results = []

    def say(claim: str, ok: bool, detail: str = "") -> None:
        results.append(ok)
        print(f"  {'PASS' if ok else 'FAIL'}  {claim}" + (f"  ({detail})" if detail else ""))

    runs = [a.runs] if (a.runs / "00000-start.json").exists() else sorted(
        d for d in a.runs.iterdir() if d.is_dir()) if a.runs.exists() else []
    made_up = real = 0
    for folder in runs:
        print(f"\nRun {folder.name}")
        start = check_run(folder, say)
        if start.get("simulated"):
            made_up += 1
            print("        SIMULATED: scripted people and made-up language rates.")
        elif start:
            real += 1
            clips = sum(len(e["facts"]["clips"]) for e in evidence.read(folder) if e["kind"] == "epoch")
            print(f"        On Bittensor's public testnet, subnet {start['netuid']}. Clips from people in it: {clips}. Its tokens have no cash value.")
    if not runs:
        print("\nNo runs are published yet.")
    gate1 = ROOT / "evidence" / "benchmark" / "gate1"
    if (gate1 / "votes.jsonl").exists():
        from benchmark.report import rates, summarise
        print("\nThe 20-clip test, people against AI")
        again = json.loads(json.dumps(summarise(gate1)))
        say("Counting the raw votes and AI answers again gives the published result",
            (gate1 / "result.json").exists() and json.loads((gate1 / "result.json").read_text()) == again, again["result"])
        if RATES.exists():
            say("The language rates follow from it", json.loads(RATES.read_text()) == rates(gate1))
    elif RATES.exists():
        say("The language rates come from a published test", False)
    if not a.skip_simulation:
        from attacks.simulate import run
        print("\nAttack simulation")
        stored = json.loads((ROOT / "evidence" / "attacks" / "simulation.json").read_text())
        say("Repeating the scoring simulation gives the published table", json.loads(json.dumps(run(seed=stored["seed"]))) == stored,
            f"{stored['clips_per_row']:,} clips per row")

    print("\nWhat this can't check")
    print("  - Whether a listener really speaks the language, or whether two coldkeys are one person")
    print("  - Whether a voice was a person's. Recordings are private, so only their hashes are here")
    print("  - Whether votes were invented, or somebody was wrongly written down as having left the subnet")
    print("  - Whether somebody who deleted their data shared a coldkey with another listener")
    print("  - Whether a run was left out, cut short at the end, or rewritten from scratch. For that, compare its")
    print("    last hash (\"ends in\") with one you saw earlier, such as in our Git history")
    if real:
        print("  - Whether the public chain agrees with a testnet run. For that: python scripts/on_chain.py")
    if made_up:
        print("  - Whether made-up language rates were chosen to suit somebody. They only ever apply to the private chain")
        print(f"  - Anything about real people from {made_up} simulated run{'s' * (made_up != 1)}. The private chain they ran on is gone,")
        print("    so what it showed is the validator's own note")
    print("\nNo score exists yet for people against AI. That needs the 20-clip test." if not any(
        (ROOT / "evidence" / "benchmark").glob("*.json")) else "")
    print(f"\n{'PASS' if all(results) else 'FAIL'}  {sum(results)} of {len(results)} checks")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
