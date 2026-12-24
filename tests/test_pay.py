"""Votes to weights. Everyone here is made up."""
import copy
import json
import random

import pytest
from hypothesis import given, settings, strategies as st

from core import evidence, scoring
from core.pay import settle
from scripts import verify

GAP = {"native_right": 190, "native_n": 200, "ai_right": 40, "ai_n": 200}      # a made-up measurement
NONE = {"native_right": 190, "native_n": 200, "ai_right": 190, "ai_n": 200}
EARS = [f"ear{i}" for i in range(12)]


def vote(who, right=True, language="yes", target=2):
    return {"listener": who, "pick": target if right else (target + 1) % 6, "language_ok": language}


def clip(n=0, speaker="sam", right=5, language="ego", audit=None, outcome="heard", start=0):
    return {"id": f"c{n}", "speaker": speaker, "language": language, "outcome": outcome, "target": 2, "duration_ms": 6000,
            "consent_version": "2.1", "sha256": "0" * 64, "panel": [vote(EARS[i + start], i < right) for i in range(5)],
            "audit": None if audit is None else [vote(EARS[i + 5], i < audit) for i in range(5)]}


def facts(*clips, **k):
    known = [{"listener": e, "planted": False, "pick": 1, "target": 1, "language_ok": "yes"} for e in EARS for _ in range(10)]
    return {"clips": list(clips), "gold": {"ego": known, "hau": known}, "benchmark": {"ego": GAP, "hau": NONE}, "owners": {},
            "debts": {}, "registered": ["sam", "cheat", "burn", *EARS], "burn": "burn", "capacity": 2, **k}


def test_understood_clip_pays_speaker_and_listeners():
    w = settle(facts(clip()))["weights"]
    assert w["sam"] > 0 and all(w[e] > 0 for e in EARS[:5])
    assert w["burn"] > 0.4                  # one clip doesn't fill an epoch, so the rest is burned


def test_misunderstood_clip_pays_the_listeners_but_never_the_speaker():
    r = settle(facts(clip(right=3)))
    assert r["clips"] == {"c0": "failed"} and "sam" not in r["weights"] and r["weights"]["ear0"] > 0


def test_language_ai_already_understands_burns_everything():
    assert settle(facts(clip(language="hau")))["weights"] == {"burn": 1}


def test_no_measured_language_burns_everything():
    assert settle(facts(clip(), benchmark={}))["weights"] == {"burn": 1}


def test_copied_clip_gets_nothing():
    c = clip(outcome="duplicate")
    c["panel"] = []
    assert settle(facts(c))["weights"] == {"burn": 1}


def test_failed_second_panel_becomes_a_debt_that_waiting_wont_clear():
    first = settle(facts(clip(audit=1)))
    assert "sam" not in first["weights"] and first["debts"]["sam"] == pytest.approx(3 * first["rates"]["ego"])
    quiet = settle(facts(debts=first["debts"]))
    assert quiet["debts"] == first["debts"]                 # an epoch off doesn't wipe it
    back = settle(facts(clip(1), debts=quiet["debts"]))
    assert "sam" not in back["weights"] and 0 < back["debts"]["sam"] < first["debts"]["sam"]


def test_unregistered_share_is_burned_not_shared_out():
    whole, left = settle(facts(clip())), settle(facts(clip(), registered=["burn", *EARS]))
    assert "sam" not in left["weights"] and left["weights"]["ear0"] == whole["weights"]["ear0"]
    assert left["weights"]["burn"] == pytest.approx(whole["weights"]["burn"] + whole["weights"]["sam"])


def test_one_coldkey_one_vote_even_with_many_hotkeys():
    r = settle(facts(clip(), owners={"ear0": "same", "ear1": "same"}))
    assert r["clips"] == {"c0": "undecided"} and "sam" not in r["weights"]


def test_own_coldkey_cannot_vote_for_its_speaker():
    assert settle(facts(clip(), owners={"sam": "me", "ear0": "me"}))["clips"] == {"c0": "undecided"}


def test_judge_who_lost_trust_no_longer_counts():
    f = facts(clip())
    f["gold"]["ego"] += [{"listener": "ear0", "planted": False, "pick": 0, "target": 1, "language_ok": "yes"}] * 10
    assert settle(f)["clips"] == {"c0": "undecided"}


votes_ = st.lists(st.tuples(st.booleans(), st.sampled_from(["yes", "no", "mixed"])), min_size=5, max_size=5)
clips_ = st.lists(st.tuples(st.sampled_from(["sam", "cheat"]), st.sampled_from(["ego", "hau"]), votes_, st.none() | votes_),
                  max_size=6)


def build(raw):
    out = []
    for n, (who, language, panel, audit) in enumerate(raw):
        c = clip(n, who, language=language)
        c["panel"] = [vote(EARS[i], ok, said) for i, (ok, said) in enumerate(panel)]
        c["audit"] = None if audit is None else [vote(EARS[i + 5], ok, said) for i, (ok, said) in enumerate(audit)]
        out.append(c)
    return out


@settings(max_examples=150, deadline=None)
@given(clips_, st.floats(0.5, 50), st.dictionaries(st.sampled_from(["sam", "cheat"]), st.floats(0, 5)))
def test_weights_always_sum_to_one_and_are_never_negative(raw, capacity, debts):
    w = settle(facts(*build(raw), capacity=capacity, debts=debts))["weights"]
    assert sum(w.values()) == pytest.approx(1) and min(w.values()) >= 0


@settings(max_examples=100, deadline=None)
@given(clips_)
def test_a_failed_clip_never_raises_its_speakers_points(raw):
    before = settle(facts(*build(raw)))["speakers"].get("sam", 0)
    after = settle(facts(*build(raw), clip(99, right=0)))["speakers"].get("sam", 0)
    assert after <= before


@settings(max_examples=60, deadline=None)
@given(clips_, st.randoms(use_true_random=False))
def test_order_of_the_clips_never_changes_the_pay(raw, rng):
    clips = build(raw)
    shuffled = rng.sample(clips, len(clips))
    a, b = settle(facts(*clips)), settle(facts(*shuffled))
    assert a["weights"] == pytest.approx(b["weights"]) and a["clips"] == b["clips"]


# ------------------------------------------------------------------- evidence

RULES = {k: getattr(scoring, k) for k in ("PANEL", "QUORUM", "MIN_GOLD")}


def make_run(folder):
    run, f = evidence.Run(folder), facts(clip())
    result = settle(f)
    run.add("start", rules=RULES, benchmark=f["benchmark"], capacity=2, simulated=True)
    run.add("epoch", epoch=1, facts=f, result=result)
    uid = {k: n for n, k in enumerate(["burn", *sorted(set(result["weights"]) - {"burn"})])}
    uids = {str(uid[k]): v for k, v in result["weights"].items()}
    run.add("sent", epoch=1, uids=uids, hotkeys={str(n): k for k, n in uid.items()})
    run.add("seen", epoch=1, block=5, uids=uids)
    run.add("paid", epoch=1, block=9, uids=uids)
    return folder


def judge(folder):
    said = {}
    verify.check_run(folder, lambda claim, ok, detail="": said.__setitem__(claim, ok))
    return said


def test_honest_run_verifies(tmp_path):
    assert all(judge(make_run(tmp_path)).values())


def test_changed_vote_is_caught(tmp_path):
    p = make_run(tmp_path) / "00001-epoch.json"
    p.write_text(p.read_text().replace('"pick": 2', '"pick": 3', 1))
    assert judge(tmp_path) == {"Every file follows from the one before it": False}


def test_removed_file_is_caught(tmp_path):
    (make_run(tmp_path) / "00001-epoch.json").unlink()
    assert judge(tmp_path) == {"Every file follows from the one before it": False}


@pytest.mark.parametrize("claim,change", [
    ("Redoing the sums from the raw votes gives the same pay", lambda e: e[1]["result"]["weights"].update(sam=0.9)),
    ("The weights sent are the pay worked out from the votes", lambda e: e[2]["uids"].update({"0": 0.1})),
    ("What the chain showed is what was sent", lambda e: e[3]["uids"].update({"0": 0.1})),
    ("The chain paid in the shares that were sent", lambda e: e[4]["uids"].update({"0": 0.1})),
    ("The chain paid in the shares that were sent", lambda e: e[4].update(block=5)),
    ("The rates and capacity never changed mid-run", lambda e: e[0].update(capacity=9)),
    ("The scoring rules are the ones in this code", lambda e: e[0]["rules"].update(QUORUM=1)),
    ("Every clip that was heard has consent on record", lambda e: e[1]["facts"]["clips"][0].update(consent_version=None)),
    ("Nobody judged a clip from their own coldkey", lambda e: e[1]["facts"]["owners"].update(sam="x", ear0="x")),
    ("No coldkey heard the same clip twice", lambda e: e[1]["facts"]["owners"].update(ear1="x", ear0="x")),
])
def test_each_lie_is_caught_even_when_the_hashes_are_redone(tmp_path, claim, change):
    """Someone who rewrites the whole chain of files still has to make the sums work."""
    entries = copy.deepcopy(evidence.read(make_run(tmp_path / "a")))
    change(entries)
    forged = evidence.Run(tmp_path / "b")
    for e in entries:
        forged.add(e["kind"], **{k: v for k, v in e.items() if k not in ("n", "kind", "previous", "at")})
    assert judge(tmp_path / "b")[claim] is False


def test_clip_paid_twice_is_caught(tmp_path):
    folder = make_run(tmp_path)
    e = evidence.read(folder)[1]
    evidence.Run(folder).add("epoch", epoch=2, facts=e["facts"], result=e["result"])
    assert judge(folder)["No clip was paid twice"] is False


def test_restarted_run_continues_and_a_broken_one_refuses(tmp_path):
    folder = make_run(tmp_path)
    evidence.Run(folder).add("epoch", epoch=2)
    assert [e["n"] for e in evidence.read(folder)] == list(range(6))
    (folder / "00002-sent.json").write_text(json.dumps({"n": 2}))
    with pytest.raises(evidence.Broken):
        evidence.Run(folder)


def test_a_language_nobody_has_measured_pays_nothing_beside_one_that_is():
    f = facts(clip(0), clip(1, speaker="cheat", language="yor", start=5))
    f["gold"]["yor"] = f["gold"]["ego"]
    r = settle(f)
    assert r["clips"] == {"c0": "passed", "c1": "passed"} and r["weights"]["sam"] > 0
    assert not {"cheat", *EARS[5:10]} & set(r["weights"])
