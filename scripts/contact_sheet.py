"""Write a review sheet of every object, colour, count and position. Usage: contact_sheet.py OUT.html"""
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "packages"))
from core.scenes import ATTRIBUTES, Scene, make_round, svg  # noqa: E402

A = ATTRIBUTES
cards = [("Main objects", [Scene(s, 1, "red", "pot", "above") for s in A["subject"]]),
         ("Second objects", [Scene("bird", 1, "red", t, "above") for t in A["thing"]]),
         ("Colours", [Scene("goat", 1, c, "pot", "beside") for c in A["colour"]]),
         ("Counts", [Scene("yam", n, "white", "basket", "above") for n in A["count"]]),
         ("Positions", [Scene("fish", 2, "yellow", "pot", p) for p in A["position"]])]
rng = random.Random(1)      # examples only: real rounds always use fresh randomness
rounds = [make_round(rng) for _ in range(4)]
cards += [(f"Example round {i+1}", list(r.scenes)) for i, r in enumerate(rounds)]
html = ["<!doctype html><meta name=viewport content='width=device-width'><title>Picture review</title>"
        "<style>body{font:18px system-ui;margin:16px;max-width:760px}div{display:grid;"
        "grid-template-columns:repeat(3,1fr);gap:8px}svg{border-radius:8px;display:block}</style>"]
for title, scenes in cards:
    html.append(f"<h2>{title}</h2><div>{''.join(map(svg, scenes))}</div>")
Path(sys.argv[1]).write_text("".join(html))
