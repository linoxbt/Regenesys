import io
import itertools
import random
from collections import Counter

import numpy as np
import pytest
from hypothesis import given, settings, strategies as st

from attacks.deaf_picker import most_alike, spec_literal_round
from core.scenes import ATTRIBUTES, Scene, difference, make_round, make_rounds, png, svg

seeds = st.integers(0, 2**32)


@given(seeds)
def test_every_distractor_differs_in_one_or_two_attributes(seed):
    r = make_round(random.Random(seed))
    assert len({s.id for s in r.scenes}) == 6
    assert all(1 <= difference(a, b) <= 2 for a, b in itertools.combinations(r.scenes, 2))


@given(seeds)
def test_one_word_alone_never_picks_out_a_picture(seed):
    r = make_round(random.Random(seed))
    for scene, attribute in itertools.product(r.scenes, ATTRIBUTES):
        assert sum(getattr(s, attribute) == getattr(scene, attribute) for s in r.scenes) >= 2


@given(seeds)
def test_no_picture_looks_more_central_than_another(seed):
    r = make_round(random.Random(seed))
    assert len({sum(difference(a, b) for b in r.scenes) for a in r.scenes}) == 1


def test_listener_who_hears_nothing_stays_at_chance():
    rng = random.Random(3)
    hits = sum(most_alike(r.scenes, rng) == r.target for r in (make_round(rng) for _ in range(6000)))
    assert hits / 6000 == pytest.approx(1 / 6, abs=0.02)


def test_the_rule_we_rejected_really_leaks():
    rng = random.Random(3)
    rounds = [spec_literal_round(rng) for _ in range(2000)]
    assert sum(most_alike(s, rng) == t for s, t in rounds) / 2000 > 0.85


def test_target_position_is_uniform():
    rng = random.Random(5)
    c = Counter(make_round(rng).target for _ in range(6000))
    assert all(abs(c[i] - 1000) < 150 for i in range(6))


def test_rounds_are_never_reused():
    keys = [frozenset(s.id for s in r.scenes) for r in make_rounds(300)]
    assert len(set(keys)) == 300


def test_removing_a_confusing_object_still_makes_valid_rounds():
    trimmed = {**ATTRIBUTES, "colour": ("red", "black"), "thing": ("pot", "tree")}
    assert all(s.colour != "white" for r in make_rounds(50, attributes=trimmed) for s in r.scenes)


def test_pictures_contain_no_text():
    for r in make_rounds(20):
        assert all("<text" not in svg(s) for s in r.scenes)


def _pixels(scene):
    import resvg_py
    # Raw comparison at the size a picture gets on a 360 px wide phone, two per row.
    from PIL import Image
    data = bytes(resvg_py.svg_to_bytes(svg_string=svg(scene), width=160, height=160, skip_system_fonts=True))
    return np.asarray(Image.open(io.BytesIO(data)).convert("RGB"), dtype=int)


def test_any_single_change_is_visible_at_phone_size():
    rng, worst = random.Random(11), 1.0
    for _ in range(150):
        base = {a: rng.choice(v) for a, v in ATTRIBUTES.items()}
        a = rng.choice(list(ATTRIBUTES))
        other = {**base, a: rng.choice([v for v in ATTRIBUTES[a] if v != base[a]])}
        diff = np.abs(_pixels(Scene(**base)) - _pixels(Scene(**other))).max(axis=2) > 60
        worst = min(worst, diff.mean())
    assert worst > 0.01, f"least visible change touches only {worst:.2%} of the picture"


def test_png_is_a_png(): assert png(make_round().scenes[0]).startswith(b"\x89PNG")
