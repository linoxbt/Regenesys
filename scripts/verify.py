"""Check our claims yourself. No keys, no account, nothing to install beyond Python 3.12.

    make verify         or: python3 scripts/verify.py [--runs FOLDER] [--skip-simulation]

It redoes the sums in every published run, checks that no file was changed, and repeats the attack simulation.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "packages")]

from core import evidence, scoring  # noqa: E402
from core.pay import settle  # noqa: E402


def close(a: dict, b: dict, within: float) -> bool:
    return all(abs(a.get(k, 0) - b.get(k, 0)) <= within for k in {*a, *b})


def check_run(folder: Path, say) -> dict:
    """Every claim one run makes. Returns its first entry."""
    try:
        entries = evidence.read(folder)
        say("Every file follows from the one before it", bool(entries), f"{len(entries)} files, ends in {evidence.head(folder)[:12]}")
    except evidence.Broken as e:
        say("Every file follows from the one before it", False, str(e))
        return {}
    start, epochs = entries[0], [e for e in entries if e["kind"] == "epoch"]
    sent, seen, paid = ({e["epoch"]: e for e in entries if e["kind"] == k} for k in ("sent", "seen", "paid"))
    rules = {k: v for k, v in start["rules"].items() if hasattr(scoring, k)}
    say("The scoring rules are the ones in this code", all(getattr(scoring, k) == v for k, v in rules.items()), f"{len(rules)} rules")
    say("The rates and capacity never changed mid-run",
        all(e["facts"]["benchmark"] == start["benchmark"] and e["facts"]["capacity"] == start["capacity"] for e in epochs))

    clips = [(e, c) for e in epochs for c in e["facts"]["clips"]]
    votes = [(e["facts"]["owners"], c, v) for e, c in clips for v in c["panel"] + (c["audit"] or [])]
    say("Redoing the sums from the raw votes gives the same pay", all(settle(e["facts"]) == e["result"] for e in epochs),
        f"{len(epochs)} epochs, {len(clips)} clips, {len(votes)} votes")
    say("No clip was paid twice", len({c["id"] for _, c in clips}) == len(clips))
    say("Nobody judged a clip from their own coldkey",
        all(o.get(v["listener"], v["listener"]) != o.get(c["speaker"], c["speaker"]) for o, c, v in votes))
    say("No coldkey heard the same clip twice", all(
        len({e["facts"]["owners"].get(v["listener"], v["listener"]) for v in heard}) == len(heard)
        for e, c in clips for heard in [c["panel"] + (c["audit"] or [])]))
    say("Every clip that was heard has consent on record", all(c["consent_version"] for _, c in clips if c["outcome"] == "heard"))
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

    done = [e for e in epochs if e["epoch"] in sent]
    say("The weights sent are the pay worked out from the votes",
        all(close(expected(e), sent[e["epoch"]]["uids"], 1e-6) for e in done), f"{len(done)} of {len(epochs)} epochs sent")
    say("What the chain showed is what was sent", all(close(sent[n]["uids"], s["uids"], 1e-4) for n, s in seen.items() if n in sent)
        and set(seen) <= set(sent), f"{len(seen)} read back")
    if paid:        # runs from before we wrote this down don't claim it
        say("The chain paid in the shares that were sent", all(
            n in seen and p["block"] > seen[n]["block"] and close(sent[n]["uids"], p["uids"], 2e-4) for n, p in paid.items()),
            f"{len(paid)} paid")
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
    made_up = 0
    for folder in runs:
        print(f"\nRun {folder.name}")
        start = check_run(folder, say)
        if start.get("simulated"):
            made_up += 1
            print("        SIMULATED: scripted people and made-up language rates.")
    if not runs:
        print("\nNo runs are published yet.")
    if not a.skip_simulation:
        from attacks.simulate import run
        print("\nAttack simulation")
        stored = json.loads((ROOT / "evidence" / "attacks" / "simulation.json").read_text())
        say("Repeating it gives the published table", json.loads(json.dumps(run(seed=stored["seed"]))) == stored,
            f"{stored['clips_per_row']:,} clips per row")

    print("\nWhat this can't check")
    print("  - Whether a listener really speaks the language, or whether two coldkeys are one person")
    print("  - Whether a voice was a person's. Recordings are private, so only their hashes are here")
    print("  - Whether a run was left out, cut short at the end, or rewritten from scratch. For that, compare its")
    print("    last hash (\"ends in\") with one you saw earlier, such as in our Git history")
    if made_up:
        print(f"  - Anything about real people from {made_up} simulated run{'s' * (made_up != 1)}. The private chain they ran on is gone,")
        print("    so what it showed is the validator's own note")
    print("\nNo score exists yet for people against AI. That needs the 20-clip test." if not any(
        (ROOT / "evidence" / "benchmark").glob("*.json")) else "")
    print(f"\n{'PASS' if all(results) else 'FAIL'}  {sum(results)} of {len(results)} checks")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
