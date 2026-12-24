"""Write the practice rounds the public site uses to web/public/pictures. They're never used with real speakers.

Every file is one picture, and nothing in a file or its name says which one will be the target: the page draws that.
"""
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "packages"))
from core import scenes  # noqa: E402

OUT, SEED, ROUNDS = ROOT / "web/public/pictures", 7, 8


def files() -> dict[str, str]:
    rng = random.Random(SEED)
    return {f"{r}-{i}.svg": scenes.svg(s) for r in range(ROUNDS) for i, s in enumerate(scenes.make_round(rng).scenes)}


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for name, svg in files().items():
        (OUT / name).write_text(svg)
