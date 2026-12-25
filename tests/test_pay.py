"""Votes to weights. Everyone here is made up."""
import copy
import json
import random

import pytest
from hypothesis import given, settings, strategies as st

from core import config, evidence, scoring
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

RULES = {k: getattr(scoring, k) for k in config.SCORING_RULES} | {k: getattr(config, k) for k in config.ROUND_RULES}
NOTE = "SIMULATED: nobody here is real"


def make_run(folder):
    run, f = evidence.Run(folder), facts(clip(), owners={x: f"cold {x}" for x in ("sam", *EARS)})
    f["clips"][0]["consent_version"] = config.SUBNET_CONSENT_VERSION
    result = settle(f)
    run.add("start", rules=RULES, benchmark=f["benchmark"], capacity=2, simulated=True, network="local", note=NOTE, code="a" * 40,
            consent=config.SUBNET_CONSENT_VERSION)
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
    ("The rules are the ones in this code, and all of them are written down", lambda e: e[0]["rules"].update(QUORUM=1)),
    ("Every clip that was heard has consent on record, for a public record", lambda e: e[1]["facts"]["clips"][0].update(consent_version=None)),
    ("Every clip that was heard has consent on record, for a public record", lambda e: e[1]["facts"]["clips"][0].update(consent_version="3.0")),
    ("Every clip that was heard has consent on record, for a public record", lambda e: e[0].pop("consent")),
    ("Every clip that was heard has consent on record, for a public record",
     lambda e: (e[0].update(consent="2.3"), e[1]["facts"]["clips"][0].update(consent_version="2.3"))),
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


def second(entries, change=lambda f: None):
    """Another honest epoch, with every file it needs, so one lie at a time can be told in it."""
    f = copy.deepcopy(entries[1]["facts"])
    f["clips"] = [{**clip(1, start=3), "consent_version": config.SUBNET_CONSENT_VERSION}]
    change(f)
    result = settle(f)
    uid = {k: n for n, k in entries[2]["hotkeys"].items()}
    for h in result["weights"]:
        uid.setdefault(h, str(100 + len(uid)))
    uids = {uid[k]: v for k, v in result["weights"].items()}
    entries += [{"kind": "epoch", "epoch": 2, "facts": f, "result": result}, {"kind": "sent", "epoch": 2, "uids": uids, "hotkeys": {n: k for k, n in uid.items()}},
                {"kind": "seen", "epoch": 2, "block": 15, "uids": uids}, {"kind": "paid", "epoch": 2, "block": 19, "uids": uids}]


def rewritten(tmp_path, change):
    entries = copy.deepcopy(evidence.read(make_run(tmp_path / "a")))
    change(entries)
    forged = evidence.Run(tmp_path / "b")
    for e in entries:
        forged.add(e["kind"], **{k: v for k, v in e.items() if k not in ("n", "kind", "previous", "at")})
    return {claim for claim, ok in judge(tmp_path / "b").items() if not ok}


def other_answer(f): f["gold"]["ego"][3]["pick"] = 5
def dropped_answers(f): del f["gold"]["ego"][:4]
def called_bad(f): f["clips"][0]["outcome"] = "bad audio"
def called_unheard(f): f["clips"][0]["outcome"] = "unheard"
def owners_left_out(f): f["owners"].clear()
def more_answers(f): f["gold"]["ego"].insert(2, {**f["gold"]["ego"][0], "listener": "late"})
def someone_left(f): [a.update(listener="gone-1") for a in f["gold"]["ego"] if a["listener"] == "ear9"]


def bad_answers_retired(f):
    del f["gold"]["ego"][:4]
    f["retired"] = 4


@pytest.mark.parametrize("change", [lambda f: None, more_answers, someone_left, bad_answers_retired])
def test_honest_later_epochs_verify(tmp_path, change):
    assert rewritten(tmp_path, lambda e: second(e, change)) == set()


@pytest.mark.parametrize("claim,change", [
    ("Known answers given earlier were never changed or removed later", other_answer),
    ("Known answers given earlier were never changed or removed later", dropped_answers),
    ("No clip that was judged is written down as something else", called_bad),
    ("No clip that was judged is written down as something else", called_unheard),
    ("Every person's coldkey is written down", owners_left_out),
])
def test_lie_in_a_later_epoch_is_caught(tmp_path, claim, change):
    assert claim in rewritten(tmp_path, lambda e: second(e, change))


@pytest.mark.parametrize("claim,change", [
    ("The rules are the ones in this code, and all of them are written down", lambda e: e[0]["rules"].pop("AUDIT_SHARE")),
    ("The run says which network it was on, and calls the private one simulated", lambda e: e[0].update(simulated=False, note="Real people took part.")),
    ("The run says which network it was on, and calls the private one simulated", lambda e: e[0].update(network="test")),
    ("It ran on code that was saved, with no changes on top", lambda e: e[0].update(code="a" * 40 + " with local changes")),
    ("Every epoch but the last was paid by the chain", lambda e: e.__delitem__(slice(2, None))),
    ("Redoing the sums from the raw votes gives the same pay", lambda e: e.__delitem__(slice(1, None))),
    ("Each epoch is there once, and was sent, seen and paid once, in that order", lambda e: e.insert(2, {**e[2], "uids": {"5": 1.0}})),
    ("Each epoch is there once, and was sent, seen and paid once, in that order", lambda e: e.insert(4, e.pop(3))),
    ("The record has everything these checks need", lambda e: e[1]["facts"].pop("registered")),
])
def test_record_that_leaves_something_out_fails_instead_of_being_skipped(tmp_path, claim, change):
    assert claim in rewritten(tmp_path, change)


def test_cancelling_a_failed_second_panel_changes_nothing():
    """A validator could once write "audit_short" beside a full panel that had failed the clip, and pay its friend."""
    c = clip(audit=1)
    honest = settle(facts(c))
    assert honest["clips"] == {"c0": "failed the second panel"}
    c["audit_short"] = True
    assert settle(facts(c)) == honest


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


@settings(max_examples=300, deadline=None)
@given(st.lists(st.floats(0.05, 1), min_size=1, max_size=12), st.integers(8, 60))
def test_a_full_epoch_never_burns_less_than_nothing(rates, n):
    """Rounding once made the burn -0.000000002. The chain refuses that, and the same epoch was then retried for ever."""
    clips = [clip(i, f"s{i % len(rates)}", start=i % 7) for i in range(n)]
    f = facts(*clips, capacity=0.5, registered=["burn", *EARS, *(f"s{i}" for i in range(len(rates)))])
    w = settle(f)["weights"]
    assert min(w.values()) >= 0 and abs(sum(w.values()) - 1) < 1e-8 and w["burn"] < 1e-6


def test_clip_too_few_people_heard_pays_them_and_costs_its_speaker_nothing():
    c = clip(outcome="unheard")
    c["panel"] = c["panel"][:3]
    r = settle(facts(c, debts={}))
    assert r["clips"] == {"c0": "unheard"} and r["weights"]["ear0"] > 0 and "sam" not in r["weights"] and r["debts"] == {}


def nobody_paid(e, burned=True):
    """What the chain does with a validator that other stake outweighs."""
    if burned:
        f = facts(owners={x: f"cold {x}" for x in ("sam", *EARS)})
        e[0].update(benchmark=f["benchmark"], capacity=f["capacity"])
        e[1].update(facts=f, result=settle(f))
        e[2].update(uids={"0": 1.0}, hotkeys={"0": "burn"})
        e[3].update(uids={"0": 1.0})
    e[4].update(uids={})


def test_burned_pay_the_chain_never_gave_out_is_no_lie_but_unpaid_people_are(tmp_path, capsys):
    assert rewritten(tmp_path / "burned", nobody_paid) == set()
    assert "gave nobody a share" in capsys.readouterr().out
    assert rewritten(tmp_path / "owed", lambda e: nobody_paid(e, burned=False)) == {"The chain paid in the shares that were sent"}


def test_burned_pay_that_went_to_somebody_is_caught(tmp_path):
    assert "The chain paid in the shares that were sent" in rewritten(tmp_path, lambda e: (nobody_paid(e), e[4].update(uids={"3": 1.0})))


def test_record_brought_from_the_server_is_kept_as_it_was(tmp_path):
    from scripts.get_record import save
    files = {f.name: f.read_text() for f in make_run(tmp_path / "server").iterdir()}
    first = {k: v for k, v in files.items() if k < "00003"}
    assert save(first, tmp_path / "ours") == 3 and save(files, tmp_path / "ours") == 2 and save(files, tmp_path / "ours") == 0
    assert evidence.head(tmp_path / "ours") == evidence.head(tmp_path / "server")
    with pytest.raises(SystemExit):
        save(files | {"00001-epoch.json": files["00001-epoch.json"] + " "}, tmp_path / "ours")
    with pytest.raises(SystemExit):
        save({"../../outside.json": "{}"}, tmp_path / "ours")
    assert evidence.head(tmp_path / "ours") == evidence.head(tmp_path / "server")


def test_shares_are_only_found_on_chain_when_this_validator_signed_them_there():
    from types import SimpleNamespace as N

    from scripts.on_chain import signed
    call = {"call_module": "SubtensorModule", "call_function": "commit_timelocked_mechanism_weights", "call_args": [{"name": "netuid", "value": 782}]}
    block = N(hash="0xaa", extrinsics=[{"call": {}}, {"address": "val", "call": call}])
    sent = {"extrinsic": "50-0001", "block_hash": "0xaa"}
    assert signed(block, sent, "val", 782)
    assert not signed(block, sent, "other", 782) and not signed(block, sent, "val", 2) and not signed(None, sent, "val", 782)
    assert not signed(block, sent | {"block_hash": "0xbb"}, "val", 782) and not signed(block, sent | {"extrinsic": "50-0009"}, "val", 782)
