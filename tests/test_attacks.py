import pytest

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
