import subprocess

import pytest
from fastapi.testclient import TestClient

from benchmark import gate1
from core import audio


@pytest.fixture(scope="session", autouse=True)
def remember_ffmpeg():
    """Same bytes in, same bytes out, so each worker converts a test sound once."""
    real, seen = audio.ffmpeg, {}

    def ffmpeg(args, data):
        key = (tuple(args), data)
        if key not in seen:
            seen[key] = real(args, data)
        return seen[key]
    audio.ffmpeg = ffmpeg
    yield
    audio.ffmpeg = real


@pytest.fixture(scope="session")
def synthetic_clip():
    """A tone made by ffmpeg. Never a voice, and never allowed into a results file."""
    def make(seconds=7, fmt="webm", source="sine=440"):
        codec = {"webm": ["-c:a", "libopus"], "mp4": ["-c:a", "aac", "-movflags", "frag_keyframe+empty_moov"]}[fmt]
        return subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"{source}:d={seconds}", *codec,
                               "-metadata", "artist=secret name", "-f", fmt, "pipe:1"],
                              capture_output=True, check=True).stdout
    return make


@pytest.fixture
def session(tmp_path, monkeypatch):
    monkeypatch.setenv("REGENESYS_DATA", str(tmp_path / "data"))
    monkeypatch.setattr(gate1, "CLIPS", {"ego": 4, "hau": 1})
    gate1.setup(4, 1, 4)
    return TestClient(gate1.app)
