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

RUNS = ROOT / "evidence" / "runs"
OUT = ROOT / "evidence" / "attacks"


def newest() -> str:
    """The last hard round we published. It has several pay rounds, so there is a past to rewrite."""
    return max(d.name for d in RUNS.iterdir() if d.name.endswith("-local-simulated-hard"))


def epochs(entries: list[dict]) -> list[dict]:
    return [e for e in entries if e["kind"] == "epoch"]


def busiest(entries: list[dict]) -> dict:
    return max(epochs(entries), key=lambda e: len(e["facts"]["clips"]))


def after(entries: list[dict], e: dict, kind: str) -> list[dict]:
    return [x for x in entries if x["kind"] == kind and x["epoch"] == e["epoch"]]


def failed_speaker(e: dict) -> tuple[str, list[dict]]:
    """Somebody who was judged and earned nothing: the friend a corrupt validator would like to pay."""
    who = next(c["speaker"] for c in e["facts"]["clips"] if e["result"]["clips"][c["id"]] == "failed")
    return who, [c for c in e["facts"]["clips"] if c["speaker"] == who]


def passed_clip(e: dict) -> dict:
    return next(c for c in e["facts"]["clips"] if e["result"]["clips"][c["id"]] == "passed" and len(c["panel"]) == 5)


def redo(entries: list[dict], e: dict) -> None:
    """Work out everything that follows from an epoch again, so the whole record agrees with itself."""
    owed = e["facts"]["debts"]
    for x in [x for x in epochs(entries) if x["epoch"] >= e["epoch"]]:
        x["facts"]["debts"] = owed
        x["result"] = settle(x["facts"])
        owed = x["result"]["debts"]
        for s in after(entries, x, "sent"):
            uid = {h: u for u, h in s["hotkeys"].items()}
            for h in x["result"]["weights"]:
                uid.setdefault(h, str(900 + len(uid)))
            s["uids"] = {uid[h]: w for h, w in x["result"]["weights"].items()}
            s["hotkeys"] = {u: h for h, u in uid.items() if u in s["uids"]}
            for y in after(entries, x, "seen") + after(entries, x, "paid"):
                y["uids"] = s["uids"]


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
        x["uids"]["0"] = x["uids"].get("0", 0) - 0.2


def send_twice(entries):
    n = next(n for n, x in enumerate(entries) if x["kind"] == "sent")
    entries.insert(n, copy.deepcopy(entries[n]) | {"uids": {"5": 1.0}})


def pass_a_failed_clip(entries):
    e = busiest(entries)
    e["result"]["clips"][failed_speaker(e)[1][0]["id"]] = "passed"


def raise_a_rate(entries):
    e = busiest(entries)
    e["facts"]["benchmark"]["hau"]["ai_right"] = 40
    redo(entries, e)


def pay_twice(entries):
    one, two = epochs(entries)[-2:]
    source, other = (one, two) if one["facts"]["clips"] else (two, one)
    other["facts"]["clips"].append(copy.deepcopy(source["facts"]["clips"][0]))
    redo(entries, other)


def one_friend_votes_twice(entries):
    e = busiest(entries)
    c = passed_clip(e)
    e["facts"]["owners"][c["panel"][1]["listener"]] = e["facts"]["owners"][c["panel"][0]["listener"]]
    redo(entries, e)


def leave_out_the_owners(entries):
    e = busiest(entries)
    for v in passed_clip(e)["panel"][:2]:
        e["facts"]["owners"].pop(v["listener"], None)
    redo(entries, e)


def lower_the_bar(entries): entries[0]["rules"]["QUORUM"] = 2
def fewer_checks(entries): entries[0]["rules"].update(GOLD_SHARE=0, AUDIT_SHARE=0)
def leave_out_the_rules(entries): entries[0]["rules"] = {}
def call_it_real(entries): entries[0].update(simulated=False, network="test", note="Real people took part.")
def edit_without_redoing_hashes(entries): pay_a_friend(entries)
def send_nothing(entries): entries[:] = [e for e in entries if e["kind"] in ("start", "epoch")]
def publish_an_empty_run(entries): del entries[1:]


def deny_a_passed_clip(entries):
    e = busiest(entries)
    passed_clip(e)["outcome"] = "bad audio"
    redo(entries, e)


def call_it_damaged(entries):
    e = busiest(entries)
    passed_clip(e)["outcome"] = "damaged"
    redo(entries, e)


def call_it_deleted(entries):
    e = busiest(entries)
    passed_clip(e).update(outcome="withdrawn", sha256=None, duration_ms=None, consent_version=None)
    redo(entries, e)


def say_the_speaker_left(entries):
    call_it_deleted(entries)
    e = busiest(entries)
    next(c for c in e["facts"]["clips"] if c["outcome"] == "withdrawn")["speaker"] = "gone" + "0" * 28
    redo(entries, e)


def cancel_a_failed_second_panel(entries):
    """The second panel is made to fail first, because the run may not have one that did."""
    e = busiest(entries)
    c = passed_clip(e)
    others = [x for x in e["facts"]["owners"] if x not in {c["speaker"], *(v["listener"] for v in c["panel"])}]
    heard = {v["listener"] for x in e["facts"]["clips"] for v in x["panel"]}
    c["audit"] = [{"listener": x, "pick": (c["target"] + 1) % 6, "language_ok": "yes"} for x in others if x in heard][:5]
    redo(entries, e)
    said, c["audit_short"] = copy.deepcopy(e["result"]), True
    said["clips"][c["id"]] = "passed"
    e["result"] = said


def rewrite_old_answers(entries):
    e = [e for e in epochs(entries) if any(e["facts"]["gold"].values())][-1]
    language = max(e["facts"]["gold"], key=lambda x: len(e["facts"]["gold"][x]))
    who = e["facts"]["gold"][language][0]["listener"]
    for a in e["facts"]["gold"][language]:
        if a["listener"] == who:
            a["pick"] = (a["target"] + 1) % 6
    redo(entries, e)


def invent_votes(entries):
    e = busiest(entries)
    for c in failed_speaker(e)[1]:
        for v in c["panel"]:
            v["pick"], v["language_ok"] = c["target"], "yes"
    redo(entries, e)


def say_someone_left(entries):
    e = busiest(entries)
    pay = {h: w for h, w in e["result"]["weights"].items() if h != e["facts"]["burn"]}
    e["facts"]["registered"].remove(max(pay, key=pay.get))
    redo(entries, e)


def leave_out_the_end(entries):
    last = max(n for n, e in enumerate(entries) if e["kind"] == "epoch")
    del entries[last:]


LIES = [        # and whether `make verify` is expected to notice
    ("Pay a friend more than the votes earned", pay_a_friend, True),
    ("Write down the right pay and send other weights", send_other_weights, True),
    ("Send other weights first, then the right ones", send_twice, True),
    ("Never say what was sent", send_nothing, True),
    ("Publish a run with nothing in it", publish_an_empty_run, True),
    ("Pass a clip that failed", pass_a_failed_clip, True),
    ("Refuse a clip that passed, by calling the sound bad", deny_a_passed_clip, True),
    ("Refuse a clip that passed, by calling the file damaged", call_it_damaged, True),
    ("Refuse a clip that passed, by saying it was deleted", call_it_deleted, True),
    ("Cancel a second panel that failed a clip", cancel_a_failed_second_panel, True),
    ("Raise a language's rate for one pay round", raise_a_rate, True),
    ("Pay for the same clip twice", pay_twice, True),
    ("Count two votes from one owner", one_friend_votes_twice, True),
    ("Leave out who owns two voters", leave_out_the_owners, True),
    ("Rewrite a listener's old known answers", rewrite_old_answers, True),
    ("Lower the pass mark", lower_the_bar, True),
    ("Check listeners less often", fewer_checks, True),
    ("Leave the rules out", leave_out_the_rules, True),
    ("Call a simulated run real", call_it_real, True),
    ("Change a published file and hope nobody looks", edit_without_redoing_hashes, True),
    ("Invent votes, and redo everything that follows", invent_votes, False),
    ("Say a speaker whose clip passed had deleted everything", say_the_speaker_left, False),
    ("Say someone who earned pay had left", say_someone_left, False),
    ("Cut the last pay round off the record", leave_out_the_end, False),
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


def run(name: str = "") -> dict:
    source = name or newest()
    original = evidence.read(RUNS / source)
    if tell(lambda _: None, copy.deepcopy(original), Path(tempfile.mkdtemp()) / "honest"):
        raise SystemExit("The honest record doesn't pass, so nothing here would mean anything.")
    rows = []
    for what, lie, expected in LIES:
        with tempfile.TemporaryDirectory() as d:
            broken = tell(lie, copy.deepcopy(original), Path(d) / "run")
        rows.append({"lie": what, "caught": bool(broken), "by": broken, "expected": expected})
    return {"kind": "SIMULATION, on a record of scripted people", "run": source, "lies": rows}


def markdown(r: dict) -> str:
    out = ["# A corrupt validator", "", f"**{r['kind']}.** Made by `python attacks/validator.py` from the published run `{r['run']}`. "
           "Each lie is written with every hash redone, unless it says otherwise.", "",
           "| Lie | Caught by `make verify` |", "|---|---|"]
    out += [f"| {x['lie']} | {'Yes: ' + x['by'][0].lower() + ' fails' if x['caught'] else '**No**'} |" for x in r["lies"]]
    return "\n".join(out + ["", "**Not caught, and not solved:** a validator that invents votes, wrongly says somebody left or deleted their voice, or stops the record early "
                            "leaves a record that adds up. For the first, listeners would have to publish their own signed answers. "
                            "Leaving the subnet shows on the public chain, and `make verify` lists everyone whose pay was burned. Someone with an "
                            "earlier copy of the last hash would see the third. We run the only validator for now.", ""])


if __name__ == "__main__":
    result = run()
    (OUT / "validator.json").write_text(json.dumps(result, indent=1) + "\n")
    (OUT / "validator.md").write_text(markdown(result))
    print(markdown(result))
