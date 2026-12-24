import pytest
from hypothesis import given, strategies as st

from core.scoring import (CHOICES, PANEL, Clip, GoldAnswer, GoldRecord, Vote, counted_votes, gold_records, language_gap,
                          listener_points, panel_passes, speaker_points, trusted, weights, wilson)

G = {f"l{i}": GoldRecord(19, 1) for i in range(12)}
R = {"ego": 0.8, "hau": 0.0}


def V(right, lang=5, start=0):
    return [Vote(f"l{i+start}", f"o{i+start}", i < right, i < lang) for i in range(5)]


def C(**k):
    d = dict(speaker="s", owner="S", language="ego", votes=V(5))
    d.update(k)
    return Clip(**d)


def pts(*c):
    return speaker_points(list(c), G, R)["s"]


# --- the owner's 16 tests, updated for six pictures and the new gold record ---

def test_honest_clip_is_paid(): assert pts(C()) == 0.8
def test_three_of_five_is_not_enough(): assert pts(C(votes=V(3))) == 0
def test_wrong_language_gets_nothing(): assert pts(C(votes=V(5, lang=1))) == 0
def test_language_ai_knows_pays_nothing(): assert pts(C(language="hau")) == 0
def test_replayed_clip_gets_nothing(): assert pts(C(duplicate=True)) == 0
def test_noisy_clip_gets_nothing(): assert pts(C(audio_ok=False)) == 0


def test_own_listeners_do_not_count():
    v = V(5); v[0] = Vote("l0", "S", True, True)
    assert pts(C(votes=v)) == 0


def test_one_coldkey_one_vote():
    assert pts(C(votes=[Vote(f"l{i}", "same", True, True) for i in range(5)])) == 0


def test_untrusted_listener_ignored():
    v = V(5); v[0] = Vote("new", "n", True, True)
    assert pts(C(votes=v)) == 0


def test_failed_relisten_costs_more_than_the_clip():
    assert speaker_points([C(), C(), C(), C(relisten=V(1, start=5))], G, R)["s"] == 0


def test_gap_zero_when_ai_matches_natives(): assert language_gap(95, 100, 95, 100) == 0
def test_gap_high_when_ai_guesses(): assert language_gap(190, 200, 33, 200) > 0.8


def test_small_benchmark_is_distrusted():
    assert language_gap(19, 20, 3, 20) < language_gap(190, 200, 30, 200)


def test_unearned_share_is_burned():
    w = weights({"s": 10}, {"l0": 10}, 100, "burn")
    assert abs(sum(w.values()) - 1) < 1e-9 and w["burn"] > 0.89


def test_nothing_earned_burns_everything(): assert weights({}, {}, 100, "burn") == {"burn": 1.0}


def test_guessing_listener_earns_nothing():
    assert listener_points({"x": (100, 0.8)}, {"x": GoldRecord(4, 16)})["x"] == 0


# --- section 8.2 changes ---

def test_six_pictures_put_chance_at_one_in_six(): assert CHOICES == 6


def test_gap_is_one_only_when_natives_are_perfect_and_ai_is_at_chance():
    assert language_gap(10**9, 10**9, 0, 10**9) == pytest.approx(1, abs=1e-6)


def test_wrong_gold_pick_costs_half_a_point():
    assert GoldRecord(16, 4).score == pytest.approx((16 - 2) / 20)


def test_cant_tell_on_gold_beats_a_wrong_pick():
    assert GoldRecord(16, 0, 4).score > GoldRecord(16, 4, 0).score


def test_an_honest_cant_tell_now_and_then_never_costs_trust():
    assert trusted(GoldRecord(10, 0, 0)) and trusted(GoldRecord(14, 0, 6))


def test_someone_who_mostly_presses_cant_tell_is_not_trusted():
    """They used to be paid for sitting on every panel, and honest clips failed because of them."""
    assert not trusted(GoldRecord(10, 0, 10))


def say(n, right=True, planted=False, language=None):
    return [GoldAnswer("x", planted, 1 if right else 2, 1, language or ("no" if planted else "yes"))] * n


def lazy(n): return [GoldAnswer("x", False, None, 1, "no")] * n


def test_a_long_honest_past_cannot_be_spent_on_careless_work():
    honest = say(500)
    assert trusted(gold_records(honest)["x"])
    assert not trusted(gold_records(honest + say(7, right=False))["x"])
    assert not trusted(gold_records(honest + lazy(9))["x"])
    assert not trusted(gold_records(honest + say(3, planted=True, language="yes"))["x"])
    assert not trusted(gold_records(say(300) + say(100, planted=True) + say(3, planted=True, language="yes"))["x"])


def test_lost_trust_can_be_earned_back():
    assert trusted(gold_records(say(20, right=False) + say(20))["x"])


def test_always_cant_tell_is_never_trusted_or_paid():
    g = GoldRecord(0, 0, 100)
    assert not trusted(g) and listener_points({"x": (100, 1.0)}, {"x": g})["x"] == 0


def test_blind_guesser_scores_zero_on_average(): assert GoldRecord(100, 500).score == 0


def test_unfinished_relisten_neither_pays_nor_punishes():
    assert pts(C(), C(relisten=V(5, start=5)[:3])) == 0.8


def test_listener_pot_does_not_fill_five_times_faster_than_speaker_pot():
    # One passed clip and its five perfect listeners fill both pots by the same fraction.
    w = weights({"s": 1.0}, {f"l{i}": 1.0 for i in range(PANEL)}, 10, "burn")
    assert w["s"] == pytest.approx(0.06)
    assert sum(v for k, v in w.items() if k.startswith("l")) == pytest.approx(0.04)


def test_zero_capacity_is_refused():
    with pytest.raises(ValueError):
        weights({"s": 1.0}, {}, 0, "burn")


# --- properties, section 16 ---

points = st.dictionaries(st.text("abcdef", min_size=1, max_size=3),
                         st.floats(0, 1e6, allow_nan=False), max_size=8)


@given(points, points, st.floats(0.01, 1e6), st.floats(0, 1))
def test_weights_sum_to_one_and_are_never_negative(s, l, cap, share):
    w = weights(s, l, cap, "burn", share)
    assert sum(w.values()) == pytest.approx(1) and min(w.values()) >= 0


vote = st.builds(Vote, st.sampled_from(sorted(G) + ["stranger"]),
                 st.sampled_from([f"o{i}" for i in range(7)] + ["S"]), st.booleans(), st.booleans())
clip = st.builds(Clip, st.just("s"), st.just("S"), st.sampled_from(["ego", "hau"]),
                 st.lists(vote, max_size=9), st.booleans(), st.booleans(),
                 st.none() | st.lists(vote, max_size=9))


@given(st.lists(clip, max_size=5), clip)
def test_adding_a_failed_clip_never_raises_pay(clips, extra):
    if panel_passes(extra.owner, extra.votes, G) and extra.audio_ok and not extra.duplicate \
            and (extra.relisten is None or panel_passes(extra.owner, extra.relisten, G)):
        return
    before = speaker_points(clips + [C(votes=[])], G, R)["s"]
    assert speaker_points(clips + [C(votes=[]), extra], G, R)["s"] <= before


@given(st.lists(vote, max_size=20))
def test_no_coldkey_ever_votes_twice(votes):
    good = counted_votes("S", votes, G)
    owners = [v.owner for v in good]
    assert len(owners) == len(set(owners)) and "S" not in owners


@given(st.integers(0, 500), st.integers(1, 500))
def test_wilson_interval_contains_the_estimate(r, n):
    r = min(r, n)
    lo, hi = wilson(r, n)
    assert 0 <= lo <= r / n + 1e-12 and r / n - 1e-12 <= hi <= 1
