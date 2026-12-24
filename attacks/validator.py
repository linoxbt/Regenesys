"""What a corrupt validator can get away with, told on a copy of a published run.

Each lie is written into the record with every hash redone, the way someone careful would do it, and then checked the way
anyone can: `make verify`, and the weights on the public chain. Needs only Python.

Run: python attacks/validator.py          (writes evidence/attacks/validator.json and .md)
"""
from __future__ import annotations

import copy
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "packages")]
from core import evidence  # noqa: E402
from core.pay import settle  # noqa: E402
from scripts.verify import check_run  # noqa: E402

RUN = "20261224T092346Z-local-simulated"
OUT = ROOT / "evidence" / "attacks"


def busiest(entries: list[dict]) -> dict:
    return max((e for e in entries if e["kind"] == "epoch"), key=lambda e: len(e["facts"]["clips"]))


def after(entries: list[dict], e: dict, kind: str) -> list[dict]:
    return [x for x in entries if x["kind"] == kind and x["epoch"] == e["epoch"]]


def failed_speaker(e: dict) -> tuple[str, list[dict]]:
    """Somebody who was judged and earned nothing: the friend a corrupt validator would like to pay."""
    who = next(c["speaker"] for c in e["facts"]["clips"] if e["result"]["clips"][c["id"]] == "failed")
    return who, [c for c in e["facts"]["clips"] if c["speaker"] == who]


def publish(entries: list[dict], e: dict) -> None:
    """Redo everything that follows from an epoch, so the record agrees with itself again."""
    e["result"] = settle(e["facts"])
    for later in [x for x in entries if x["kind"] == "epoch" and x["epoch"] > e["epoch"]][:1]:
        later["facts"]["debts"] = e["result"]["debts"]
        later["result"] = settle(later["facts"])
    for s in after(entries, e, "sent"):
        uid = {h: u for u, h in s["hotkeys"].items()}
        who, _ = failed_speaker_ids(e)
        uid.setdefault(who, "999")
        s["uids"] = {uid.get(h, uid[e["facts"]["burn"]]): w for h, w in e["result"]["weights"].items()}
        s["hotkeys"] = {u: h for h, u in uid.items() if u in s["uids"]}
        for x in after(entries, e, "seen") + after(entries, e, "paid"):
            x["uids"] = s["uids"]


def failed_speaker_ids(e: dict) -> tuple[str, None]:
    return e.get("friend", ""), None


def pay_a_friend(entries):
    e = busiest(entries)
    who, _ = failed_speaker(e)
    e["result"]["weights"][who] = 0.2
    e["result"]["weights"][e["facts"]["burn"]] -= 0.2


def send_other_weights(entries):
    e = busiest(entries)
    who, _ = failed_speaker(e)
    for x in after(entries, e, "sent"):
        x["uids"]["999"], x["hotkeys"]["999"] = 0.2, who
        x["uids"]["0"] -= 0.2


def pass_a_failed_clip(entries):
    e = busiest(entries)
    _, clips = failed_speaker(e)
    e["result"]["clips"][clips[0]["id"]] = "passed"


def raise_a_rate(entries):
    e = busiest(entries)
    e["facts"]["benchmark"]["hau"]["ai_right"] = 40
    e["result"] = settle(e["facts"])


def pay_twice(entries):
    one, two = [e for e in entries if e["kind"] == "epoch"][-2:]
    source, other = (one, two) if one["facts"]["clips"] else (two, one)
    other["facts"]["clips"].append(source["facts"]["clips"][0])
    other["facts"]["gold"], other["facts"]["owners"] = source["facts"]["gold"], source["facts"]["owners"]
    other["result"] = settle(other["facts"])


def one_friend_votes_twice(entries):
    e = busiest(entries)
    c = next(c for c in e["facts"]["clips"] if len(c["panel"]) == 5)
    e["facts"]["owners"][c["panel"][1]["listener"]] = e["facts"]["owners"][c["panel"][0]["listener"]]
    e["result"] = settle(e["facts"])


def lower_the_bar(entries):
    entries[0]["rules"]["QUORUM"] = 2


def edit_without_redoing_hashes(entries):
    pay_a_friend(entries)


def invent_votes(entries):
    e = busiest(entries)
    e["friend"], clips = failed_speaker(e)
    for c in clips:
        for v in c["panel"]:
            v["pick"], v["language_ok"] = c["target"], "yes"
    publish(entries, e)
    del e["friend"]


def leave_out_the_end(entries):
    last = max(n for n, e in enumerate(entries) if e["kind"] == "epoch")
    del entries[last:]


LIES = [
    ("Pay a friend more than the votes earned", pay_a_friend, "record"),
    ("Write down the right pay and send other weights", send_other_weights, "record"),
    ("Pass a clip that failed", pass_a_failed_clip, "record"),
    ("Raise a language's rate for one pay round", raise_a_rate, "record"),
    ("Pay for the same clip twice", pay_twice, "record"),
    ("Count two votes from one owner", one_friend_votes_twice, "record"),
    ("Lower the pass mark", lower_the_bar, "record"),
    ("Change a published file and hope nobody looks", edit_without_redoing_hashes, "record"),
    ("Invent votes, and redo everything that follows", invent_votes, None),
    ("Cut the last pay round off the record", leave_out_the_end, None),
]


def tell(lie, entries: list[dict], folder: Path) -> list[str]:
    """Write the changed record, and return the claims that no longer hold."""
    if lie is edit_without_redoing_hashes:
        run = evidence.Run(folder)
        for e in entries:
            run.add(e["kind"], **{k: v for k, v in e.items() if k not in ("n", "kind", "previous", "at")})
        path = next(folder.glob("*-epoch.json"))
        path.write_text(path.read_text().replace('"burn"', '"Burn"', 1))
    else:
        lie(entries)
        run = evidence.Run(folder)
        for e in entries:
            run.add(e["kind"], **{k: v for k, v in e.items() if k not in ("n", "kind", "previous", "at")})
    broken = []
    check_run(folder, lambda claim, ok, detail="": None if ok else broken.append(claim))
    return broken


def run() -> dict:
    original = evidence.read(ROOT / "evidence" / "runs" / RUN)
    rows = []
    for name, lie, expected in LIES:
        with tempfile.TemporaryDirectory() as d:
            broken = tell(lie, copy.deepcopy(original), Path(d) / "run")
        rows.append({"lie": name, "caught": bool(broken), "by": broken, "expected": bool(expected)})
    return {"kind": "SIMULATION, on a record of scripted people", "run": RUN, "lies": rows}


def markdown(r: dict) -> str:
    out = ["# A corrupt validator", "", f"**{r['kind']}.** Made by `python attacks/validator.py` from the published run `{r['run']}`. "
           "Each lie is written with every hash redone, unless it says otherwise.", "",
           "| Lie | Caught by `make verify` |", "|---|---|"]
    out += [f"| {x['lie']} | {'Yes: ' + x['by'][0].lower() + ' fails' if x['caught'] else '**No**'} |" for x in r["lies"]]
    return "\n".join(out + ["", "**Not caught, and not solved:** a validator that invents votes from the start, or stops the record early, "
                            "leaves a record that adds up. Someone with an earlier copy of the last hash would see the second. "
                            "For the first, listeners would have to publish their own signed answers. We run the only validator for now.", ""])


if __name__ == "__main__":
    result = run()
    (OUT / "validator.json").write_text(json.dumps(result, indent=1) + "\n")
    (OUT / "validator.md").write_text(markdown(result))
    print(markdown(result))
