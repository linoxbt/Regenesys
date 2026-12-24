import json

import pytest

from attacks import system, validator
from attacks.simulate import run


@pytest.fixture(scope="module")
def result():
    return run(epochs=400, seed=7)


def row(result, start):
    return next(r for r in result["attacks"] if r["attack"].startswith(start))["share_of_honest_pay"]


def test_formula_matches_the_spec_table(result):
    f = result["formula_check"]
    assert f == {"four_pictures_must_guess": pytest.approx(.16, abs=.005),
                 "six_pictures_must_guess": pytest.approx(.10, abs=.005),
                 "honest_press_cant_tell": pytest.approx(.03, abs=.005)}


def test_secret_code_with_30_percent_friends_earns_under_a_tenth(result):
    assert row(result, "Secret code, 30% of listeners") < 0.10


def test_hausa_for_the_eggon_rate_earns_under_a_twentieth(result):
    assert row(result, "Hausa for the Eggon rate, no friends") < 0.05


def test_replay_earns_nothing(result): assert row(result, "Old clip sent again, caught") == 0
def test_mumbling_never_beats_honest_speech(result): assert row(result, "Mumbling") < 1
def test_random_clicking_earns_nothing(result): assert row(result, "Listener clicking") < 0.01


def test_simulation_is_labelled_and_repeatable(result):
    assert "SIMULATION" in result["kind"] and run(epochs=400, seed=7) == result


# ------------------------------------------------- attacks/system.py and attacks/validator.py, against the real code

def test_cheats_get_nothing_past_the_real_station_validator_and_pay():
    rows = {r["attack"]: r for name in ("Speaking Hausa", "Sending an old clip again", "Listener clicking at random")
            for r in system.run(8, only=name, workers=2)}
    assert len(rows) == 4 and all(r["share_of_honest_pay"] == 0 for r in rows.values())
    assert all(r["honest_clips"]["passed"] >= 0.6 * r["honest_clips"]["of"] > 0 for r in rows.values())


def test_published_attack_results_cover_every_attack_and_are_marked_fairly():
    """A row can't be dropped because it looks bad, and a mark can't be changed after the result."""
    r = json.loads((system.OUT / "system.json").read_text())
    assert r["kind"].startswith("SIMULATION") and r["clips_per_attack"] >= 300
    assert [(x["attack"], x["limit"]) for x in r["attacks"]] == [(a.name, a.limit) for a in system.ATTACKS]
    for x in r["attacks"]:
        assert x["within_limit"] == (None if x["limit"] is None else x["share_of_honest_pay"] <= x["limit"])
    before = json.loads((system.OUT / "system-before-fair-draw.json").read_text())
    assert (system.OUT / "system.md").read_text() == system.markdown(r, before)


def test_a_corrupt_validator_is_caught_as_often_as_we_publish():
    now = validator.run()
    assert now == json.loads((validator.OUT / "validator.json").read_text())
    assert all(x["caught"] == x["expected"] for x in now["lies"])
