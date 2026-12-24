"""Can someone who hears nothing find the target? Compares the spec's literal picture rule with ours.

Run: python attacks/deaf_picker.py
"""
from __future__ import annotations

import random
import sys
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parents[1] / "packages")]
from core.scenes import ATTRIBUTES, Scene, difference, make_round  # noqa: E402


def spec_literal_round(rng: random.Random) -> tuple[list[Scene], int]:
    """One target, five distractors each changed in one or two attributes. Not used for real rounds."""
    target = {a: rng.choice(v) for a, v in ATTRIBUTES.items()}
    scenes = {Scene(**target)}
    while len(scenes) < 6:
        d = dict(target)
        for a in rng.sample(list(ATTRIBUTES), rng.choice([1, 2])):
            d[a] = rng.choice([v for v in ATTRIBUTES[a] if v != target[a]])
        scenes.add(Scene(**d))
    out = sorted(scenes, key=lambda s: s.id)
    rng.shuffle(out)
    return out, out.index(Scene(**target))


def most_alike(scenes, rng: random.Random) -> int:
    """Pick the picture that has the most in common with the others. Needs no audio."""
    total = [sum(difference(a, b) for b in scenes) for a in scenes]
    return rng.choice([i for i, t in enumerate(total) if t == min(total)])


def measure(n: int = 20000, seed: int = 1) -> dict[str, float]:
    rng = random.Random(seed)
    literal = [spec_literal_round(rng) for _ in range(n)]
    grid = [make_round(rng) for _ in range(n)]
    return {
        "spec_literal": sum(most_alike(s, rng) == t for s, t in literal) / n,
        "ours": sum(most_alike(r.scenes, rng) == r.target for r in grid) / n,
        "chance": 1 / 6,
    }


if __name__ == "__main__":
    for name, rate in measure().items():
        print(f"{name:13} {rate:.1%} right without hearing anything")
