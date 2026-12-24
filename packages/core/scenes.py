"""Picture rounds, drawn from code. No photos, no AI images, no text in any picture.

Why a grid. The build spec says each distractor differs from the target in one or
two attributes. Read literally that leaks the answer: the target is then the picture
most like all the others, and someone who hears nothing finds it 92% of the time
(attacks/deaf_picker.py). So a round is built as six pictures that are all equally
alike, and only then is the target drawn at random. Two attributes vary, one with two
values and one with three, so every pair differs in one or two attributes and no
single word can pick out one picture.
"""
from __future__ import annotations

import hashlib
import json
import random
import secrets
from dataclasses import asdict, dataclass, fields

ATTRIBUTES = {
    "subject": ("goat", "bird", "fish", "yam", "hoe", "motorcycle"),
    "count": (1, 2, 3, 4),
    "colour": ("red", "black", "white", "yellow"),
    "thing": ("pot", "basket", "well", "tree", "hut"),
    "position": ("above", "below", "beside"),
}
INK = "#2b2118"
PAPER = "#d9c7a3"
COLOURS = {"red": "#d22b1f", "black": "#1b1b1b", "white": "#ffffff", "yellow": "#ffc400"}


@dataclass(frozen=True)
class Scene:
    subject: str
    count: int
    colour: str
    thing: str
    position: str

    @property
    def id(self) -> str:
        return hashlib.sha256(json.dumps(asdict(self), sort_keys=True).encode()).hexdigest()

    def describe(self) -> str:
        """Exact English description, used only by the transcribe-then-reason AI baseline."""
        word = ("one", "two", "three", "four")[self.count - 1]
        noun = {"fish": "fish"}.get(self.subject, self.subject + "s") if self.count > 1 else self.subject
        where = {"above": "above", "below": "below", "beside": "beside"}[self.position]
        return f"{word} {self.colour} {noun} {where} a {self.thing}"


@dataclass(frozen=True)
class Round:
    scenes: tuple[Scene, ...]
    target: int
    varied: tuple[str, str]


def difference(a: Scene, b: Scene) -> int:
    return sum(getattr(a, f.name) != getattr(b, f.name) for f in fields(Scene))


def make_round(rng: random.Random | None = None, attributes: dict | None = None) -> Round:
    """Six equally alike pictures, then a target drawn uniformly. Fresh OS randomness by default."""
    rng = rng or secrets.SystemRandom()
    attributes = attributes or ATTRIBUTES
    # One attribute shows three values, the other two. An attribute can be trimmed to a single value.
    second = rng.choice([a for a in attributes if len(attributes[a]) >= 3])
    first = rng.choice([a for a in attributes if len(attributes[a]) >= 2 and a != second])
    base = {a: rng.choice(attributes[a]) for a in attributes}
    two, three = rng.sample(attributes[first], 2), rng.sample(attributes[second], 3)
    scenes = [Scene(**{**base, first: x, second: y}) for x in two for y in three]
    rng.shuffle(scenes)
    return Round(tuple(scenes), rng.randrange(6), (first, second))


def make_rounds(n: int, rng: random.Random | None = None, attributes: dict | None = None) -> list[Round]:
    """n rounds, never the same six pictures twice."""
    seen: set[frozenset[str]] = set()
    out: list[Round] = []
    while len(out) < n:
        r = make_round(rng, attributes)
        key = frozenset(s.id for s in r.scenes)
        if key not in seen:
            seen.add(key)
            out.append(r)
    return out


# ---------------------------------------------------------------- drawing
# Every shape lives in a 100 x 100 box. c = fill colour.

def _goat(c):
    return (f'<path d="M72 34 L84 18 L80 36 Z M66 34 L68 16 L74 34 Z" fill="{INK}"/>'
            f'<g fill="{c}" stroke="{INK}" stroke-width="3" stroke-linejoin="round">'
            '<path d="M22 62 v28 h8 v-24 z M34 64 v26 h8 v-26 z M56 64 v26 h8 v-26 z M66 60 v30 h8 v-32 z"/>'
            '<path d="M16 46 Q8 40 10 32 Q18 34 22 42 Q44 36 60 44 L66 32 Q74 28 82 34 L94 44 '
            'Q94 52 84 52 L78 52 L76 64 Q50 74 20 66 Q14 58 16 46 Z"/></g>'
            f'<path d="M80 52 l2 12 l4 -11 z" fill="{INK}"/><circle cx="79" cy="40" r="2.6" fill="{INK}"/>')


def _bird(c):
    return (f'<path d="M44 74 v18 M56 74 v18 M38 92 h12 M50 92 h12" stroke="{INK}" stroke-width="4" fill="none"/>'
            f'<path d="M84 34 L98 40 L84 45 Z" fill="#e07b00" stroke="{INK}" stroke-width="2"/>'
            f'<g fill="{c}" stroke="{INK}" stroke-width="3" stroke-linejoin="round">'
            '<path d="M4 40 L26 48 Q40 34 60 40 Q62 22 76 22 Q90 24 88 42 Q86 74 52 76 Q26 76 20 60 Z"/>'
            '<path d="M32 54 Q48 48 60 56 Q50 70 34 64 Z"/></g>'
            f'<circle cx="77" cy="34" r="3" fill="{INK}"/>')


def _fish(c):
    return (f'<g fill="{c}" stroke="{INK}" stroke-width="3" stroke-linejoin="round">'
            '<path d="M28 50 L6 28 L10 50 L6 72 Z"/>'
            '<path d="M24 50 Q48 20 78 34 Q92 42 95 50 Q92 58 78 66 Q48 80 24 50 Z"/>'
            '<path d="M46 31 Q56 16 68 29 Z"/></g>'
            f'<path d="M74 38 Q66 50 74 62" stroke="{INK}" stroke-width="3" fill="none"/>'
            f'<circle cx="83" cy="45" r="3" fill="{INK}"/>')


def _yam(c):
    # A stubby tuber with rootlets and one cut end. No leaves, or it reads as a carrot.
    return (f'<path d="M20 74 l-8 10 M36 84 l-4 12 M58 86 l2 11 M84 34 l11 -5 M70 22 l5 -11 M46 24 l-4 -11" '
            f'stroke="{INK}" stroke-width="2.5" fill="none"/>'
            f'<path d="M10 58 Q12 40 32 34 Q52 18 74 22 Q92 28 92 46 Q92 62 74 68 Q62 88 40 86 Q12 84 10 58 Z" '
            f'fill="{c}" stroke="{INK}" stroke-width="3"/>'
            f'<path d="M30 48 l9 4 M46 38 l9 3 M28 68 l9 3 M50 58 l10 3 M66 34 l9 3 M48 74 l9 2 M70 52 l8 2" '
            f'stroke="#8a6b4a" stroke-width="3"/>')


def _hoe(c):
    # A farm hoe: short handle, wide leaf-shaped blade folded back towards the user.
    return ('<path d="M10 90 Q34 62 64 14" stroke="#7a4a21" stroke-width="10" fill="none" stroke-linecap="round"/>'
            f'<path d="M58 10 L74 8 Q98 30 96 62 Q80 74 56 66 Q56 38 62 22 Z" fill="{c}" stroke="{INK}" '
            f'stroke-width="3" stroke-linejoin="round"/><circle cx="66" cy="17" r="4" fill="{INK}"/>')


def _motorcycle(c):
    return (f'<g fill="none" stroke="{INK}" stroke-width="7"><circle cx="22" cy="70" r="16"/>'
            '<circle cx="78" cy="70" r="16"/></g>'
            f'<path d="M22 70 L40 48 M78 70 L66 34 L56 30 M66 34 L74 28" stroke="{INK}" stroke-width="5" fill="none"/>'
            f'<path d="M12 44 Q24 38 40 44 L48 40 Q60 34 68 44 L66 58 L56 72 L36 72 L32 56 L14 50 Z" fill="{c}" '
            f'stroke="{INK}" stroke-width="3" stroke-linejoin="round"/>'
            f'<path d="M12 43 Q26 34 42 43 L42 47 L14 48 Z" fill="{INK}"/>')


def _pot(_):
    return (f'<g fill="#a5562c" stroke="{INK}" stroke-width="3"><path d="M34 26 Q6 40 10 66 Q16 92 50 93 '
            'Q84 92 90 66 Q94 40 66 26 Z"/><ellipse cx="50" cy="24" rx="24" ry="8"/></g>'
            f'<ellipse cx="50" cy="24" rx="17" ry="4.5" fill="{INK}"/>'
            '<path d="M14 54 Q50 66 86 54" stroke="#7a3a18" stroke-width="4" fill="none"/>')


def _basket(_):
    lines = "".join(f'<path d="M{10+i*3} {46+i*14} H{90-i*3}"/>' for i in range(1, 4))
    ups = "".join(f'<path d="M{x} 44 L{50+(x-50)*.78:.0f} 92"/>' for x in range(20, 90, 12))
    return (f'<path d="M20 44 Q50 -14 80 44" stroke="#8a5a1e" stroke-width="7" fill="none"/>'
            f'<path d="M6 42 H94 L80 93 H20 Z" fill="#cf9a45" stroke="{INK}" stroke-width="3"/>'
            f'<g stroke="#8a5a1e" stroke-width="3" fill="none">{lines}{ups}</g>'
            f'<rect x="4" y="38" width="92" height="9" rx="4" fill="#b07c2c" stroke="{INK}" stroke-width="2"/>')


def _well(_):
    bricks = "".join(f'<path d="M{x} {y} v12"/>' for y, off in ((58, 0), (70, 9), (82, 0))
                     for x in range(20 + off, 86, 18))
    return (f'<g stroke="#7a4a21" stroke-width="6"><path d="M20 54 V10 M80 54 V10 M12 12 H88"/></g>'
            f'<path d="M50 14 V34" stroke="{INK}" stroke-width="2.5"/>'
            f'<path d="M42 34 h16 l-3 14 h-10 z" fill="#5d7f96" stroke="{INK}" stroke-width="2.5"/>'
            f'<rect x="10" y="56" width="80" height="38" fill="#9b9b96" stroke="{INK}" stroke-width="3"/>'
            f'<g stroke="#5f5f5b" stroke-width="2.5"><path d="M10 70 H90 M10 82 H90"/>{bricks}</g>'
            f'<ellipse cx="50" cy="56" rx="40" ry="7" fill="{INK}"/>')


def _tree(_):
    return (f'<path d="M43 94 L45 54 H55 L58 94 Z" fill="#7a4a21" stroke="{INK}" stroke-width="3"/>'
            f'<path d="M50 6 Q70 4 74 20 Q94 24 90 42 Q88 62 66 58 Q50 68 34 58 Q12 62 10 42 Q8 24 26 20 Q32 4 50 6 Z" '
            f'fill="#3f7d2a" stroke="{INK}" stroke-width="3"/>')


def _hut(_):
    return (f'<rect x="20" y="46" width="60" height="47" fill="#b9834f" stroke="{INK}" stroke-width="3"/>'
            f'<path d="M50 6 L96 50 H4 Z" fill="#c9a24a" stroke="{INK}" stroke-width="3" stroke-linejoin="round"/>'
            f'<path d="M50 12 L30 48 M50 12 L50 48 M50 12 L70 48" stroke="#8a6a22" stroke-width="3"/>'
            f'<path d="M41 93 V68 Q50 58 59 68 V93 Z" fill="{INK}"/>')


SHAPES = {"goat": _goat, "bird": _bird, "fish": _fish, "yam": _yam, "hoe": _hoe, "motorcycle": _motorcycle,
          "pot": _pot, "basket": _basket, "well": _well, "tree": _tree, "hut": _hut}


def svg(scene: Scene) -> str:
    """One 300 x 300 picture."""
    def at(kind, x, y, size, colour=""):
        return f'<g transform="translate({x:.1f} {y:.1f}) scale({size/100:.3f})">{SHAPES[kind](colour)}</g>'

    n, fill = scene.count, COLOURS[scene.colour]
    if scene.position == "beside":
        size = 128 if n == 1 else 72 if n == 2 else 68
        spots = {1: [(158, 118)], 2: [(192, 70), (192, 172)], 3: [(192, 22), (192, 112), (192, 202)],
                 4: [(152, 70), (225, 70), (152, 172), (225, 172)]}[n]
        thing = at(scene.thing, 10, 85, 136)
    else:
        size = {1: 124, 2: 116, 3: 88, 4: 68}[n]
        gap = (300 - n * size) / (n + 1)
        y = {"above": 8 + (124 - size) / 2, "below": 168 + (124 - size) / 2}[scene.position]
        spots = [(gap + i * (size + gap), y) for i in range(n)]
        thing = at(scene.thing, 82, 152 if scene.position == "above" else 8, 138)
    body = "".join(at(scene.subject, x, y, size, fill) for x, y in spots)
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 300 300">'
            f'<rect width="300" height="300" fill="{PAPER}"/>{thing}{body}</svg>')


def png(scene: Scene, size: int = 384) -> bytes:
    import resvg_py
    return bytes(resvg_py.svg_to_bytes(svg_string=svg(scene), width=size, height=size, skip_system_fonts=True))
