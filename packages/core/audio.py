"""Turn whatever a phone records into 16 kHz mono FLAC, and measure it."""
from __future__ import annotations

import hashlib
import subprocess
from dataclasses import dataclass

import numpy as np

RATE = 16000
MAX_UPLOAD = 5 * 1024 * 1024
MAX_APP_UPLOAD = 1024 * 1024     # in the open app. 20 seconds from a phone is 120 to 350 KB
QUIET_DBFS = -45.0      # below this the loudest half second is as good as silence
CLIPPED_SHARE = 0.01


class BadAudio(ValueError):
    """Message is safe to show to the person who recorded."""


class Unwell(Exception):
    """Our decoder was stopped or took too long, which says nothing about the recording. Try it again later."""


@dataclass(frozen=True)
class Audio:
    flac: bytes
    sha256: str
    duration_ms: int
    loudest_dbfs: float
    clipped: float

    def problem(self, min_s: float, max_s: float) -> str | None:
        s = self.duration_ms / 1000
        if s < min_s:
            return f"That was {s:.0f} seconds. Please speak for at least {min_s:g}."
        if s > max_s + 0.5:
            return f"That was {s:.0f} seconds. Please keep it under {max_s:g}."
        if self.loudest_dbfs < QUIET_DBFS:
            return "We couldn't hear anything. Hold the phone closer and try again."
        if self.clipped > CLIPPED_SHARE:
            return "The sound is distorted. Hold the phone a little further away."
        return None


def ffmpeg(args: list[str], data: bytes) -> bytes:
    try:
        p = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-protocol_whitelist", "pipe", *args],
                           input=data, capture_output=True, timeout=15)
    except subprocess.TimeoutExpired:
        raise Unwell from None
    if p.returncode < 0:            # killed, for example when memory ran out
        raise Unwell
    if p.returncode or not p.stdout:
        raise BadAudio("We couldn't read that recording. Please record it again.")
    return p.stdout


def process(upload: bytes, limit_s: int = 40) -> Audio:
    """Decode, drop all metadata, resample to 16 kHz mono, and measure."""
    if not upload:
        raise BadAudio("The recording was empty. Please record it again.")
    if len(upload) > MAX_UPLOAD:
        raise BadAudio("That recording is too big. Please keep it short.")
    # Pipe only: an uploaded playlist can't make ffmpeg open files or web addresses.
    pcm = ffmpeg(["-t", str(limit_s), "-i", "pipe:0", "-t", str(limit_s), "-map_metadata", "-1", "-vn", "-ac", "1",
                  "-ar", str(RATE), "-f", "s16le", "pipe:1"], upload)
    flac = ffmpeg(["-f", "s16le", "-ar", str(RATE), "-ac", "1", "-i", "pipe:0", "-map_metadata", "-1",
                   "-f", "flac", "pipe:1"], pcm)
    # Writing to a pipe, ffmpeg can't go back to say how long it is. The length goes in the last 36 bits of these eight bytes.
    flac = flac[:18] + (int.from_bytes(flac[18:26]) >> 36 << 36 | len(pcm) // 2).to_bytes(8) + flac[26:]
    x = np.frombuffer(pcm, dtype="<i2").astype(np.float64) / 32768
    window = max(1, min(len(x), RATE // 2))
    total = np.concatenate(([0.0], np.cumsum(x**2)))
    power = ((total[window:] - total[:-window]) / window).max() if len(x) else 0.0
    return Audio(flac, hashlib.sha256(flac).hexdigest(), round(len(x) / RATE * 1000),
                 float(10 * np.log10(power + 1e-12)), float(np.mean(np.abs(x) > 0.999)) if len(x) else 0.0)
