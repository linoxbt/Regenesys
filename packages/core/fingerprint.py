"""Spot the same recording sent again, even after re-encoding or trimming.

The cut-off was measured on 7-second pieces of Meta's public Eggon speech: copies scored up to 0.213 and
different recordings never under 0.276. At 5 seconds a copy with heavy noise added can slip through.
See FACTS.md.
"""
from __future__ import annotations

import numpy as np

from core import audio

SAME = 0.22             # share of differing bits below which two clips count as one
MIN_OVERLAP = 12        # about 4 seconds; shorter overlaps match by luck


def fingerprint(flac: bytes) -> bytes:
    return audio.ffmpeg(["-i", "pipe:0", "-f", "chromaprint", "-fp_format", "raw", "pipe:1"], flac)


def distance(a: bytes, b: bytes) -> float:
    """0 is identical, about 0.4 is unrelated. The best match over every time shift."""
    x, y = np.frombuffer(a, "<u4"), np.frombuffer(b, "<u4")
    best = 1.0
    for shift in range(-(len(y) - MIN_OVERLAP), len(x) - MIN_OVERLAP + 1):
        p, q = x[max(0, shift):], y[max(0, -shift):]
        n = min(len(p), len(q))
        if n >= MIN_OVERLAP:
            best = min(best, float(np.bitwise_count(p[:n] ^ q[:n]).sum()) / (32 * n))
    return best


def copied(mine: bytes, older: list[bytes], at_once: int = 2000) -> bool:
    """Is `mine` a copy of any of them? The same sum as `distance`, done on thousands of clips together."""
    x = np.frombuffer(mine, "<u4")
    for start in range(0, len(older), at_once):
        ys = [np.frombuffer(o, "<u4") for o in older[start:start + at_once]]
        size = np.array([len(y) for y in ys])
        table = np.zeros((len(ys), max(size.max(), 1)), "<u4")
        for row, y in zip(table, ys):
            row[:len(y)] = y
        place = np.arange(table.shape[1])
        for shift in range(-(table.shape[1] - MIN_OVERLAP), len(x) - MIN_OVERLAP + 1):
            a, b = max(0, shift), max(0, -shift)
            n = min(len(x) - a, table.shape[1] - b)
            shared = np.minimum(n, size - b)
            if n < MIN_OVERLAP or not (rows := shared >= MIN_OVERLAP).any():
                continue
            bits = np.bitwise_count(table[:, b:b + n] ^ x[a:a + n]).astype(np.uint32)
            bits[place[:n] >= shared[:, None]] = 0
            if (bits.sum(1)[rows] < SAME * 32 * shared[rows]).any():
                return True
    return False
