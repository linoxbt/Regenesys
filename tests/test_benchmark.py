import json

import pytest

from benchmark import run_ai
from benchmark.report import checks, decide, markdown, rates, summarise
from core.scenes import Scene, make_rounds
from core.scenes import png


@pytest.mark.parametrize("nr,nn,ar,an,want", [
    (48, 60, 24, 60, "PASS"), (60, 60, 0, 60, "PASS"), (47, 60, 24, 60, "UNCLEAR"), (48, 60, 25, 60, "UNCLEAR"),
    (42, 60, 0, 60, "UNCLEAR"), (41, 60, 0, 60, "FAIL"), (60, 60, 36, 60, "FAIL"), (60, 60, 35, 60, "UNCLEAR"),
    (144, 180, 72, 180, "PASS"), (143, 180, 72, 180, "UNCLEAR")])
def test_gate_lines_are_exactly_where_the_protocol_puts_them(nr, nn, ar, an, want):
    assert decide(nr, nn, ar, an) == want


def test_no_data_is_not_a_result():
    with pytest.raises(ValueError):
        decide(0, 0, 0, 60)


@pytest.fixture
def folder(tmp_path):
    """SYNTHETIC votes on real picture rounds. Used only to test the arithmetic."""
    rounds, clips, votes = [], [], []
    for i, r in enumerate(make_rounds(6)):
        rounds.append({"round_id": f"r{i}", "language": "ego" if i < 4 else "hau", "scenes": [vars(s) for s in r.scenes],
                       "target": r.target, "varied": r.varied})
        clips.append({"clip_id": f"c{i}", "round_id": f"r{i}", "speaker": f"s{i % 2}", "duration_ms": 7000,
                      "dropped": "phone rang" if i == 3 else None})
        votes += [{"clip_id": f"c{i}", "listener": f"l{j}", "pick": r.target if j else None, "language_ok": "yes"}
                  for j in range(3)]
    for n, rows in (("rounds", rounds), ("clips", clips), ("votes", votes)):
        (tmp_path / f"{n}.jsonl").write_text("".join(json.dumps(x) + "\n" for x in rows))
    (tmp_path / "manifest.json").write_text('{"complete": true}')
    return tmp_path


KINDS = ["A", "deaf", "B", "C-audio", "C-text"]
VOICE, TEXT = lambda c: f"flac-{c}".encode(), {f"c{i}": f"words {i}" for i in range(6)}


def go(folder, ask, limit=None, **k):
    k = {"models": ["gemini-3.8-flash"], "kinds": KINDS, "max_usd": 5, **k}
    return run_ai.run(folder, VOICE, ask, k["models"], k["kinds"], TEXT, {"ego": {"red": "x"}}, k["max_usd"], limit,
                      log=lambda *_: None)


def reply(pick=1, out=10):
    return {"text": json.dumps({"pick": pick}), "model_version": "v", "tokens_in": 1000, "tokens_out": out}


def test_dry_run_sends_nothing_and_writes_nothing(folder):
    assert go(folder, None)["calls"] == 5 * 5 * 3 and not (folder / "ai.jsonl").exists()


def test_spending_stops_before_the_cap(folder):
    sent = []
    with pytest.raises(SystemExit, match="Stopped"):
        go(folder, lambda m, p: sent.append(1) or reply(out=run_ai.MAX_OUT), max_usd=0.5, limit=5)
    spent = sum(json.loads(x)["usd"] for x in (folder / "ai.jsonl").read_text().splitlines())
    assert len(sent) > 1 and spent <= 0.5


def test_a_stopped_run_continues_without_paying_twice(folder):
    n = [0]

    def flaky(m, p):
        n[0] += 1
        if n[0] == 10:
            raise RuntimeError("network")
        return reply()
    with pytest.raises(RuntimeError):
        go(folder, flaky)
    go(folder, lambda m, p: reply())
    rows = [json.loads(x) for x in (folder / "ai.jsonl").read_text().splitlines()]
    assert len(rows) == 75 == len({(r["kind"], r["clip_id"], r["shuffle"]) for r in rows})


def test_always_picking_position_one_cannot_beat_the_shuffle(folder):
    for i in range(200):
        assert len({o.index(0) for o in run_ai.orders(f"clip{i}")}) == 3


def test_pick_is_mapped_back_from_screen_position(folder):
    go(folder, lambda m, p: reply(4), kinds=["A"])
    for r in map(json.loads, (folder / "ai.jsonl").read_text().splitlines()):
        assert r["pick"] == r["order"][3]


@pytest.mark.parametrize("text", [None, "", "no idea", "[]", "{}", '{"pick": 0}', '{"pick": 7}', '{"pick": true}',
                                  '{"pick": "2"}'])
def test_unreadable_ai_answer_counts_as_wrong(text): assert run_ai.parse_pick(text) is None


def test_prompt_never_reveals_the_target(folder):
    rounds, clips = run_ai.load(folder)
    for kind in KINDS:
        a = run_ai.build(kind, clips[0], [0, 1, 2, 3, 4, 5], rounds, clips, VOICE, TEXT, {})
        other = {**rounds, "r0": {**rounds["r0"], "target": (rounds["r0"]["target"] + 1) % 6}}
        assert run_ai.digest(a) == run_ai.digest(
            run_ai.build(kind, clips[0], [0, 1, 2, 3, 4, 5], other, clips, VOICE, TEXT, {}))


def test_deaf_control_never_gets_the_voice(folder):
    rounds, clips = run_ai.load(folder)
    parts = run_ai.build("deaf", clips[0], list(range(6)), rounds, clips, VOICE, TEXT, {})
    assert VOICE("c0") not in [v for _, v in parts]


def test_examples_come_from_other_speakers_and_same_language(folder):
    rounds, clips = run_ai.load(folder)
    for c in clips:
        for e in run_ai.examples_for(c, clips, rounds):
            assert e["speaker"] != c["speaker"]
            assert rounds[e["round_id"]]["language"] == rounds[c["round_id"]]["language"]


def test_dropped_clip_is_listed_and_left_out(folder):
    go(folder, lambda m, p: reply())
    s = summarise(folder)
    assert s["languages"]["Eggon"]["natives"] == {"right": 6, "n": 9, "cant_tell": 3, "said_right_language": 9}
    assert s["dropped"] == [{"clip_id": "c3", "reason": "phone rang"}]


def test_no_result_until_every_baseline_has_run(folder):
    go(folder, lambda m, p: reply(), kinds=["A"])
    assert summarise(folder)["result"].startswith("NOT READY")


def test_deaf_control_is_never_the_best_ai(folder):
    rounds, clips = run_ai.load(folder)
    # A picture can turn up in two rounds, so a round is known by all six.
    pictures = [[png(Scene(**s)) for s in r["scenes"]] for r in rounds.values()]
    targets = {frozenset(six): six[r["target"]] for six, r in zip(pictures, rounds.values())}

    def cheat(model, parts):    # gets every silent round right, everything else wrong
        silent = any(k == "audio" and not v.startswith(b"flac-") for k, v in parts)
        shown = [v for k, v in parts if k == "image"]
        if not shown:
            return {**reply(), "text": ""}
        at = shown.index(targets[frozenset(shown)])
        return reply(at + 1 if silent else (at + 1) % 6 + 1)
    go(folder, cheat)
    s = summarise(folder)["languages"]["Eggon"]
    assert next(b for b in s["baselines"] if b["kind"] == "deaf")["right"] == 9 and s["best_ai"]["right"] == 0


def test_one_model_missing_is_not_a_result(folder):
    go(folder, lambda m, p: reply())
    assert summarise(folder)["result"].startswith("NOT READY")
    go(folder, lambda m, p: reply(), models=list(run_ai.PRICES))
    assert summarise(folder)["result"] in ("PASS", "FAIL", "UNCLEAR")



BLANK = {"best_ai": {"right": 10, "n": 60}, "baselines": []}


@pytest.mark.parametrize("deaf,warned", [(19, False), (20, True)])
def test_deaf_warning_starts_at_twenty_of_sixty(deaf, warned):
    eggon = {**BLANK, "baselines": [{"kind": "deaf", "model": "m", "right": deaf, "n": 60}]}
    assert any("DEAF" in w for w in checks(eggon, {**BLANK, "best_ai": {"right": 25, "n": 30}})) == warned


@pytest.mark.parametrize("eggon,hausa,warned", [(10, 15, False), (10, 14, True), (30, 15, True), (29, 15, False)])
def test_hausa_warning_when_ai_fails_the_easy_language(eggon, hausa, warned):
    got = checks({**BLANK, "best_ai": {"right": eggon, "n": 60}}, {**BLANK, "best_ai": {"right": hausa, "n": 30}})
    assert any("HAUSA" in w for w in got) == warned


def test_warnings_reach_the_written_report(folder):
    go(folder, lambda m, p: reply(), models=list(run_ai.PRICES))
    s = {**summarise(folder), "warnings": ["DEAF CHECK FAILED: x"]}
    assert "**DEAF CHECK FAILED: x**" in markdown(s)


def test_rates_count_clips_not_answers_and_never_overstate_the_gap(folder, monkeypatch):
    go(folder, lambda m, p: reply(), models=list(run_ai.PRICES))
    monkeypatch.setattr("benchmark.report.checks", lambda *_: [])
    r, s = rates(folder), summarise(folder)["languages"]
    assert r["languages"]["ego"]["native_n"] == 3 and r["languages"]["ego"]["native_right"] == 2      # 6 of 9 answers
    ai = s["Eggon"]["best_ai"]
    assert r["languages"]["ego"]["ai_right"] >= ai["right"] / 3 and r["languages"]["ego"]["ai_n"] == 3
    from validator.__main__ import load_benchmark
    (folder / "rates.json").write_text(json.dumps(r))
    assert load_benchmark(folder / "rates.json", "test") == (r["languages"], False)


def test_no_rates_from_an_unfinished_or_doubtful_test(folder, monkeypatch):
    with pytest.raises(SystemExit, match="NOT READY"):
        rates(folder)
    go(folder, lambda m, p: reply(), models=list(run_ai.PRICES))
    monkeypatch.setattr("benchmark.report.checks", lambda *_: ["DEAF CHECK FAILED: x"])
    with pytest.raises(SystemExit, match="DEAF"):
        rates(folder)


def test_small_paid_run_says_what_the_whole_test_would_cost(folder):
    said = []
    run_ai.run(folder, VOICE, lambda m, p: reply(), ["gemini-3.8-flash"], ["A"], TEXT, {}, 5, limit=2, log=said.append)
    one = run_ai.cost(1000, 10, "gemini-3.8-flash")
    assert f"all 5 clips would come to ${one * 15:.2f}" in said[0]


def test_test_that_cannot_finish_is_never_started(folder):
    """The guess for both models was $25 against a $10 cap. It would have stopped partway, with the money gone."""
    sent = []
    with pytest.raises(SystemExit, match="Nothing was sent"):
        go(folder, lambda m, p: sent.append(1) or reply(), max_usd=0.5)
    assert not sent
    go(folder, lambda m, p: reply(), max_usd=0.5, limit=1)          # real prices turn out far lower than the guess
    go(folder, lambda m, p: reply(), max_usd=0.5)
    assert len((folder / "ai.jsonl").read_text().splitlines()) == 75
