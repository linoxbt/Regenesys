"""Gate 1 result from the exported votes and AI answers. The rule is in evidence/PROTOCOL.md.

    python benchmark/report.py [--folder evidence/benchmark/gate1]
    python benchmark/report.py --rates          also write evidence/benchmark/rates.json, which sets what each language pays
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "packages")]
from benchmark.run_ai import PRICES  # noqa: E402
from core.scoring import language_gap, wilson  # noqa: E402

RATES = ROOT / "evidence" / "benchmark" / "rates.json"
NAMES = {"ego": "Eggon", "hau": "Hausa"}
NEEDED = {(kind, model) for kind in ("A", "deaf", "B", "C-audio", "C-text") for model in PRICES}


def decide(native_right: int, native_n: int, ai_right: int, ai_n: int) -> str:
    """Whole numbers only, so no rounding can move a result across a line.

    PASS     natives at least 48/60 and best AI at most 8/20
    FAIL     natives under 42/60 or best AI at least 12/20
    UNCLEAR  anything else
    """
    if not native_n or not ai_n:
        raise ValueError("Need both native votes and AI answers.")
    if native_right * 60 < 42 * native_n or ai_right * 20 >= 12 * ai_n:
        return "FAIL"
    if native_right * 60 >= 48 * native_n and ai_right * 20 <= 8 * ai_n:
        return "PASS"
    return "UNCLEAR"


def summarise(folder: Path) -> dict:
    read = lambda n: [json.loads(x) for x in (folder / n).read_text().splitlines()]  # noqa: E731
    rounds = {r["round_id"]: r for r in read("rounds.jsonl")}
    clips = {c["clip_id"]: c for c in read("clips.jsonl")}
    kept = {k: rounds[c["round_id"]] for k, c in clips.items() if not c["dropped"]}
    votes = [v for v in read("votes.jsonl") if v["clip_id"] in kept]
    ai = [a for a in read("ai.jsonl") if a["clip_id"] in kept] if (folder / "ai.jsonl").exists() else []
    manifest = json.loads((folder / "manifest.json").read_text())
    out = {"complete": manifest["complete"], "languages": {},
           "dropped": [{"clip_id": k, "reason": c["dropped"]} for k, c in clips.items() if c["dropped"]]}
    for code, name in NAMES.items():
        ids = [k for k, r in kept.items() if r["language"] == code]
        mine = [v for v in votes if v["clip_id"] in ids]
        natives = {"right": sum(v["pick"] == kept[v["clip_id"]]["target"] for v in mine), "n": len(mine),
                   "cant_tell": sum(v["pick"] is None for v in mine),
                   "said_right_language": sum(v["language_ok"] == "yes" for v in mine)}
        runs = {}
        for a in ai:
            if a["clip_id"] in ids:
                r = runs.setdefault((a["kind"], a["model"]), {"right": 0, "n": 0})
                r["n"] += 1
                r["right"] += a["pick"] == kept[a["clip_id"]]["target"]
        want = len(ids) * 3
        baselines = [{"kind": k, "model": m, **r, "finished": r["n"] == want} for (k, m), r in sorted(runs.items())]
        contest = [b for b in baselines if b["kind"] != "deaf" and b["finished"]]
        best = max(contest, key=lambda b: b["right"], default=None)
        out["languages"][name] = {"clips": len(ids), "speakers": len({clips[i]["speaker"] for i in ids}),
                                  "listeners": len({v["listener"] for v in mine}), "natives": natives,
                                  "baselines": baselines, "best_ai": best}
    eggon, hausa = out["languages"]["Eggon"], out["languages"]["Hausa"]
    missing = [name for name, d in out["languages"].items()
               if not NEEDED <= {(b["kind"], b["model"]) for b in d["baselines"] if b["finished"]}]
    out["warnings"] = [] if missing else checks(eggon, hausa)
    if not out["complete"]:
        out["result"] = "NOT READY: some clips or listens are missing"
    elif missing:
        out["result"] = f"NOT READY: some AI runs are missing for {' and '.join(missing)}"
    else:
        out["result"] = decide(eggon["natives"]["right"], eggon["natives"]["n"],
                               eggon["best_ai"]["right"], eggon["best_ai"]["n"])
    return out


def rates(folder: Path) -> dict:
    """What the validator pays by. Each clip counts once: three listeners on one clip, or three picture orders, aren't three
    separate tests. Halves are rounded against people and in favour of AI, so the gap is never overstated."""
    s = summarise(folder)
    if s["result"].startswith("NOT READY") or s["warnings"]:
        raise SystemExit("No rates: " + " ".join([s["result"], *s["warnings"]]))
    out = {}
    for code, name in NAMES.items():
        d = s["languages"][name]
        people, ai = d["natives"], d["best_ai"]
        out[code] = {"native_right": people["right"] * d["clips"] // people["n"], "native_n": d["clips"],
                     "ai_right": math.ceil(ai["right"] * d["clips"] / ai["n"]), "ai_n": d["clips"]}
    return {"from": folder.name, "result": s["result"], "languages": out,
            "rate": {k: round(language_gap(**v), 4) for k, v in out.items()}}


def checks(eggon: dict, hausa: dict) -> list[str]:
    """The protocol's checks on the test itself. They never change the result, only whether to believe it."""
    found = []
    for name, d in (("Eggon", eggon), ("Hausa", hausa)):
        found += [f"DEAF CHECK FAILED: {b['model']} got {b['right']} of {b['n']} on {name} with no sound. "
                  "The pictures may be leaking the answer." for b in d["baselines"]
                  if b["kind"] == "deaf" and b["right"] * 60 >= 20 * b["n"]]
    e, h = eggon["best_ai"], hausa["best_ai"]
    if h["right"] * 2 < h["n"] or h["right"] * e["n"] <= e["right"] * h["n"]:
        found.append("HAUSA CHECK FAILED: the best AI should get at least half of Hausa right, and do better on it "
                     "than on Eggon. The AI setup may be broken.")
    return found


def markdown(s: dict) -> str:
    pct = lambda r, n: f"{r} of {n} ({r/n:.0%}, 90% range {wilson(r, n)[0]:.0%} to {wilson(r, n)[1]:.0%})" if n else "none"  # noqa: E731,E501
    out = [f"# Gate 1 result: {s['result']}", "", "Rule: evidence/PROTOCOL.md, committed before the first recording.",
           "AI counts are over three picture orders per clip, so 20 clips give 60 answers.", ""]
    out += [f"**{w}**\n" for w in s["warnings"]]
    for name, d in s["languages"].items():
        n = d["natives"]
        out += [f"## {name}", "", f"{d['clips']} clips, {d['speakers']} speakers, {d['listeners']} listeners.", "",
                f"- Native listeners right: {pct(n['right'], n['n'])}. \"Can't tell\": {n['cant_tell']}. "
                f"Said it really was {name}: {n['said_right_language']}."]
        for b in d["baselines"]:
            mark = " **best**" if b is d["best_ai"] else ""
            out.append(f"- AI {b['kind']}, {b['model']}: {pct(b['right'], b['n'])}{'' if b['finished'] else ' UNFINISHED'}{mark}")
        out.append("")
    out += ["## Dropped clips", ""] + ([f"- {d['clip_id']}: {d['reason']}" for d in s["dropped"]] or ["None."])
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--folder", type=Path, default=ROOT / "evidence" / "benchmark" / "gate1")
    p.add_argument("--rates", action="store_true")
    a = p.parse_args()
    s = summarise(a.folder)
    (a.folder / "result.json").write_text(json.dumps(s, indent=1) + "\n")
    (a.folder / "result.md").write_text(markdown(s))
    print(markdown(s))
    if a.rates:
        RATES.write_text(json.dumps(rates(a.folder), indent=1) + "\n")
        print(RATES.read_text())
