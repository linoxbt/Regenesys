"""An AI that learns a language from the people who speak it, then takes the same test they do.

    REGENESYS_KEY=ai_... python examples/ai_learner.py yor --server https://regenesys-two.vercel.app

It fetches the lessons its key allows, learns from them, and takes a test on clips it has never heard. The learning here is
small on purpose: it finds which sounds go with which words, in a second, on a laptop. That shows the whole loop working, but
don't expect it to follow real speech. To bring your own model, replace `Ears`: it needs only `learn` and `choose`.

Lessons are kept in the folder you name, and deleted when we say so: a speaker can change their mind.
"""
from __future__ import annotations

import argparse
import io
import json
import os
from pathlib import Path

import httpx
import numpy as np
import soundfile

PARTS = ("subject", "count", "colour", "thing", "position")
BANDS = 96


def hear(sound: bytes) -> np.ndarray:
    """How strongly each pitch is present, on average and at its loudest."""
    x, rate = soundfile.read(io.BytesIO(sound), dtype="float32", always_2d=True)
    x = x.mean(axis=1)
    size, step = int(rate * .064), int(rate * .032)
    frames = np.lib.stride_tricks.sliding_window_view(np.pad(x, (0, max(0, size - len(x)))), size)[::step] * np.hanning(size)
    power = np.abs(np.fft.rfft(frames)) ** 2
    edges = np.geomspace(80, rate / 2 * .99, BANDS + 1)
    which = np.digitize(np.fft.rfftfreq(size, 1 / rate), edges) - 1
    bands = np.stack([power[:, which == b].sum(axis=1) if (which == b).any() else np.zeros(len(power)) for b in range(BANDS)], axis=1)
    loud = np.log(bands + 1e-4)
    return np.concatenate([loud.mean(axis=0), loud.max(axis=0)])


class Ears:
    """Learns, for every word in a picture, how recordings about it differ from the rest."""
    def __init__(self):
        self.words: dict[tuple[str, str], int] = {}
        self.weights = None

    def learn(self, lessons: list[tuple[np.ndarray, dict]]) -> None:
        said = [{(p, str(picture[p])) for p in PARTS} for _, picture in lessons]
        self.words = {w: i for i, w in enumerate(sorted(set().union(*said)))} if said else {}
        if not self.words:
            return
        x = np.stack([sound for sound, _ in lessons])
        y = np.zeros((len(said), len(self.words)))
        for i, words in enumerate(said):
            y[i, [self.words[w] for w in words]] = 1
        self.mean, self.spread, self.base = x.mean(axis=0), x.std(axis=0) + 1e-3, y.mean(axis=0)
        x = (x - self.mean) / self.spread
        self.weights = x.T @ np.linalg.solve(x @ x.T + 10 * np.eye(len(x)), y - self.base)

    def choose(self, sound: np.ndarray, pictures: list[dict]) -> int | None:
        """The picture whose words fit best. None before the first lesson: an honest "I don't know"."""
        if self.weights is None:
            return None
        fit = (sound - self.mean) / self.spread @ self.weights
        score = [sum(fit[self.words[w]] for p in PARTS if (w := (p, str(x[p]))) in self.words) for x in pictures]
        return int(np.argmax(score))


class School:
    """Our API, for a team."""
    def __init__(self, web, key: str, folder: Path):
        self.web, self.head, self.folder = web, {"Authorization": "Bearer " + key}, folder
        folder.mkdir(parents=True, exist_ok=True)

    def ask(self, method: str, path: str, **k):
        r = self.web.request(method, "/api/ai/" + path, headers=self.head, **k)
        if r.status_code != 200:
            raise SystemExit(f"The server said: {r.json().get('detail', r.status_code)}")
        return r

    def fetch(self, language: str) -> list[dict]:
        """Every lesson we may have, with its sound. What was withdrawn goes."""
        while True:
            page = self.ask("GET", "lessons", params={"language": language}).json()
            for x in page["lessons"]:
                (self.folder / f"{x['id']}.flac").write_bytes(self.ask("GET", "sound/" + x["id"]).content)
                (self.folder / f"{x['id']}.json").write_text(json.dumps(x))
            for gone in page["delete"]:
                for f in self.folder.glob(gone + ".*"):
                    f.unlink()
            if not page["more"]:
                break
        return [json.loads(f.read_text()) for f in sorted(self.folder.glob("*.json")) if json.loads(f.read_text())["language"] == language]

    def study(self, language: str) -> tuple[Ears, int]:
        ears, lessons = Ears(), self.fetch(language)
        ears.learn([(hear((self.folder / f"{x['id']}.flac").read_bytes()), x["pictures"][x["answer"]]) for x in lessons])
        return ears, len(lessons)

    def test(self, language: str, ears: Ears) -> dict:
        now = self.ask("POST", "test", json={"language": language}).json()
        while "result" not in now:
            q = now["question"]
            pick = ears.choose(hear(self.ask("GET", "sound/" + q["id"]).content), q["pictures"])
            now = self.ask("POST", "answer", json={"question": q["id"], "pick": pick}).json()
        return now["result"]


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("language", help="such as yor or ibo")
    p.add_argument("--server", default="http://localhost:8000")
    p.add_argument("--folder", type=Path, default=Path.home() / "regenesys-lessons", help="outside any repo: these are people's voices")
    p.add_argument("--study-only", action="store_true", help="learn, and don't take a test")
    a = p.parse_args()
    with httpx.Client(base_url=a.server, timeout=60) as web:
        school = School(web, os.environ["REGENESYS_KEY"], a.folder)
        ears, n = school.study(a.language)
        print(f"Learned from {n} lessons.")
        if not a.study_only:
            r = school.test(a.language, ears)
            print(f"Found the picture in {r['right']} of {r['clips']}. People: {r['people_right']} of {r['people']}. Guessing gets about 1 in 6.")


if __name__ == "__main__":
    main()
