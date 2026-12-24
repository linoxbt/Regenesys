"""Every attack, run against the real station, validator and pay code for hundreds of clips each.

SIMULATED. No people took part. attacks/simulate.py only tests the scoring formula. Here a cheat also has to get past who is
handed which clip, the copy check, known-answer rounds, trust that comes and goes, second panels and debts. The clock is
simulated, the sounds are synthetic tunes, and how well an honest listener understands is the same guess as in simulate.py.

Run: python attacks/system.py          (about 25 minutes, writes evidence/attacks/system.json and .md)
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import multiprocessing
import random
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import soundfile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "packages")]
from attacks.simulate import MUMBLED, MUST_GUESS, SAYS_CANT_TELL, UNDERSTOOD, WRONG_LANGUAGE  # noqa: E402
from core import audio  # noqa: E402
from core.scoring import trusted, wilson  # noqa: E402
from station.store import Station  # noqa: E402
from validator.epochs import Epochs  # noqa: E402
from validator.scheduler import Scheduler  # noqa: E402

RATES = {"ego": dict(native_right=190, native_n=200, ai_right=40, ai_n=200),     # made up
         "hau": dict(native_right=190, native_n=200, ai_right=130, ai_n=200)}
STEP_S = 20             # simulated seconds between looks
EPOCH_S = 72 * 60
SPEAKERS = 2            # honest speakers beside each cheat, to compare with
MEMORY = Path("/dev/shm") if Path("/dev/shm").is_dir() else None     # thousands of small writes, all thrown away
REMEMBERED = Path(tempfile.gettempdir()) / "regenesys-attack-sounds"


@dataclass(frozen=True)
class Attack:
    name: str
    defence: str
    limit: float | None = None      # the most it may earn next to honest work. None is reported only
    says: str = "clear"             # what the cheating speaker sends
    others: str = "can't tell"      # what honest ears do with something they don't understand
    listeners: int = 20
    friends: int = 0                # listeners in on it, honest about everything else
    hurry: bool = False             # friends answer at once and never leave
    one_coldkey: bool = False       # all the friends' accounts share one owner
    ear: str | None = None          # the cheat is a listener, and this is how it answers
    past: int = 0                   # known answers it gives honestly before it starts. The rule only looks at the last 20,
                                    # and its pay is counted from the moment it turns
    fresh_start: bool = False       # a new account as soon as points are owed


CODE = "Random panels, 4 of 5, second panels"
ATTACKS = [
    Attack("Secret code, no friends listening", CODE, says="code"),
    Attack("Secret code, 30% of listeners are friends", CODE, 0.10, says="code", friends=6),
    Attack("Secret code, 30% friends, everyone else always guesses", CODE, 0.10, says="code", friends=6, others="guess"),
    Attack("Secret code, 30% friends who never leave and answer at once", CODE, 0.10, says="code", friends=6, hurry=True),
    Attack("Secret code, 50% of listeners are friends", CODE, says="code", friends=10),
    Attack("Secret code, 30% friends, new account whenever points are owed", CODE, says="code", friends=6, fresh_start=True),
    Attack("Secret code that strangers all take for the same picture, 30% friends", CODE, 0.10, says="decoy", friends=6),
    Attack("One person with 6 listening accounts, all on one coldkey", "One vote per coldkey", 0.05, says="code", friends=6,
           hurry=True, one_coldkey=True),
    Attack("Speaking Hausa for the Eggon rate", "Listeners mark the language", 0.05, says="hausa"),
    Attack("Sending an old clip again", "Copy check", 1e-9, says="replay"),
    Attack("Sending an old clip again, louder, trimmed and re-encoded", "Copy check, then new pictures every round", 0.01,
           says="altered replay"),
    Attack('Saying "picture two"', "Picture order differs per listener", 0.05, says="position"),
    Attack("Mumbling to confuse AI", "AI never judges a clip", 1.0, says="mumble"),
    Attack("Sending silence", "Audio checks", 1e-9, says="silence"),
    Attack("Listener clicking at random", "Known-answer clips", 1e-9, ear="random"),
    Attack("Listener who earns trust, then clicks at random", "Known-answer clips keep coming", ear="random later"),
    Attack("Listener with a long honest past, then clicks at random", "Only the latest known answers count", ear="random later", past=20),
    Attack("Listener with a long honest past, then always \"can't tell\"", "Known answers must mostly be right", ear="lazy later", past=20),
    Attack("Listener who recognises the owner's recordings and clicks through the rest", "Known answers in many voices",
           ear="knows the voice"),
    Attack("A machine voice that says the right thing", "None yet", says="clear"),
]


@dataclass
class Person:
    token: str
    id: str
    role: str
    kind: str = "honest"
    owner: str = ""
    sent: int = 0
    judged: int = 0
    checked: int = 0
    ids: list[str] = field(default_factory=list)


class Owned(Station):
    """A station that also says which coldkey holds each account, as the chain would."""
    owners: dict[str, str] = {}

    def roster(self):
        return [p | {"owner": self.owners.get(p["person"], p["person"])} for p in super().roster()]


real_ffmpeg = audio.ffmpeg


def ffmpeg(args: list[str], data: bytes) -> bytes:
    """The same input always gives the same output, and starting ffmpeg is slow, so each answer is worked out once."""
    file = REMEMBERED / hashlib.sha256(repr(args).encode() + data).hexdigest()
    if file.exists():
        return file.read_bytes()
    out = real_ffmpeg(args, data)
    part = file.with_suffix(f".{random.SystemRandom().random()}")
    part.write_bytes(out)
    part.rename(file)
    return out


def tune(n: int, seconds: float = 6) -> np.ndarray:
    """Tune number n. Every trial plays the same ones in the same order, and never the same one twice."""
    rng = np.random.default_rng(n)
    t = np.arange(int(16000 * 0.2)) / 16000
    return 0.3 * np.concatenate([sum(np.sin(2 * np.pi * f * t) for f in rng.uniform(150, 3000, 3)) / 3 for _ in range(int(seconds / 0.2))])


def wav(x: np.ndarray) -> bytes:
    out = io.BytesIO()
    soundfile.write(out, x, 16000, format="WAV")
    return out.getvalue()


class Trial:
    """One attack in its own small subnet."""
    def __init__(self, a: Attack, seed: int, folder: Path):
        self.a, self.rng, self.np, self.t = a, random.Random(seed), np.random.default_rng(seed), 1_000_000.0
        self.began, self.tunes = self.t, 0
        self.station = Owned(folder / "station", now=lambda: self.t)
        self.station.owners = {}
        self.v = Scheduler(folder / "validator", self.station, now=lambda: self.t, rng=random.Random(seed + 1))
        self.epochs = Epochs(self.v, RATES, capacity=1000)      # large, so pay follows points and no pot fills up
        self.people: list[Person] = []
        self.said: dict[str, tuple[str, dict]] = {}     # round -> what was said, and the picture it described
        self.old: tuple[np.ndarray, dict] | None = None
        self.pay: dict[str, float] = {}
        self.outcomes: dict[str, list[str]] = {}
        self.heard_by_friends = [0, 0]
        self.doubted = [0, 0]           # honest listeners without trust, out of all looks after they first had it
        self.had_trust: set[str] = set()
        self.recorders: set[str] = set()

    def join(self, role: str, kind: str = "honest", languages=("ego",), owner: str = "") -> Person:
        token = self.station.invite(kind, [role], list(languages))
        self.station.agree(token, False, False, "en")
        p = Person(token, self.station.id_of(token), role, kind, owner)
        p.ids.append(p.id)
        self.station.owners[p.id] = owner or p.id
        self.people.append(p)
        return p

    # ------------------------------------------------------------ speaking

    def speak(self, p: Person) -> None:
        task = self.station.state(p.token)["speak"]["task"]
        if task is None:
            return
        how = "clear" if p.kind != "cheat" else self.a.says
        meant, x = task["pictures"][task["target"]], tune(self.tunes)
        self.tunes += 1
        if how == "silence":
            x = np.zeros(16000 * 6)
        elif "replay" in how:
            if self.old is None:
                return                  # nothing to copy yet
            x, meant = self.old
            if how == "altered replay":
                x = np.clip(x[int(16000 * self.rng.uniform(0.1, 0.6)):] * self.rng.uniform(0.5, 1.6), -0.95, 0.95)
                x = x + self.np.normal(0, 0.004, len(x))
        elif how == "decoy":
            meant = self.rng.choice(task["pictures"])       # plain words for one of the six, whichever the code happens to use
        elif p.kind == "honest" and self.old is None:
            self.old = x, meant         # an honest clip, for the cheat to send again
        p.sent += 1
        try:
            made = audio.process(wav(x))
        except audio.BadAudio:
            made = None
        if made is None or made.problem(5, 20):     # the phone page says "try again", so nothing is sent
            self.station.skip(p.token, task["task_id"])
            self.outcomes.setdefault(p.kind, []).append("refused by the app")
            return
        self.said[task["task_id"]] = how, meant
        self.station.save_clip(p.token, task["task_id"], made.flac, made.sha256, made.duration_ms)

    # ----------------------------------------------------------- listening

    def listen(self, p: Person) -> None:
        task = self.station.state(p.token)["listen"]["task"]
        if task is None:
            return
        with self.v.db() as con:
            s = con.execute("SELECT s.*, r.task_id AS round, r.target, r.language, r.speaker FROM seats s JOIN clips c ON c.id=s.clip JOIN rounds r "
                            "ON r.task_id=c.round WHERE s.task_id=?", (task["task_id"],)).fetchone()
        right, (how, meant) = json.loads(s["picture_order"]).index(s["target"]), self.said[s["round"]]
        pick, ok = self.answer(p, how, meant, right, task["pictures"], s["language"] == s["asked"], s["speaker"] in self.recorders)
        self.station.sound(p.token, task["task_id"])
        self.station.answer(p.token, task["task_id"], pick, ok, 4000)
        p.judged += s["purpose"] != "gold"
        p.checked += s["purpose"] == "gold"
        if how in ("code", "decoy") and s["purpose"] == "panel":
            self.heard_by_friends[p.kind == "friend"] += 1

    def answer(self, p: Person, how: str, meant: dict, right: int, pictures: list[dict], same: bool, owners_voice: bool) -> tuple[int | None, str]:
        if p.kind == "cheat":
            later = p.id in self.had_trust and p.checked >= self.a.past
            if self.a.ear == "lazy later" and later:
                return None, "no"
            if {"random": True, "random later": later, "knows the voice": not owners_voice, "lazy later": False}[self.a.ear]:
                return self.rng.randrange(6), "yes"
        if how in ("code", "decoy") and p.kind == "friend":
            return right, "yes"
        ear = {"clear": UNDERSTOOD, "hausa": WRONG_LANGUAGE, "mumble": MUMBLED, "position": UNDERSTOOD,
               "code": MUST_GUESS if self.a.others == "guess" else SAYS_CANT_TELL}.get(how, UNDERSTOOD)
        if not same:                # a clip in another language, planted on purpose
            ear = WRONG_LANGUAGE
        if how == "position":
            right = 1               # the second picture, on this listener's own screen
        elif "replay" in how or how == "decoy":     # they understand it, and pick whatever is most like what was described
            like = [sum(x[k] == meant[k] for k in meant) for x in pictures]
            right = self.rng.choice([i for i, n in enumerate(like) if n == max(like)])
        x = self.rng.random()
        pick = right if x < ear.right else self.rng.choice([i for i in range(6) if i != right]) if x < ear.right + ear.wrong else None
        return pick, "yes" if self.rng.random() < ear.yes else "no"

    # -------------------------------------------------------- the whole run

    def step(self, work: bool = True) -> None:
        self.t += STEP_S
        self.v.tick()
        for p in list(self.people):
            quick = p.kind == "friend" and self.a.hurry
            if not quick and self.rng.random() < 0.5:       # busy describing, thinking or walking
                self.station.state(p.token)                 # their page is still open
                continue
            if p.role == "speak" and work:
                self.speak(p)
            elif p.role == "listen":
                for _ in range(2 if quick else 1):
                    self.listen(p)

    def look(self) -> None:
        with self.v.db() as con:
            gold = self.v.gold(con, "ego")
        for p in self.people:
            if p.role == "listen" and trusted(gold.get(p.id)):
                self.had_trust.add(p.id)
            if p.role == "listen" and p.kind == "honest" and p.id in self.had_trust:
                self.doubted[0] += not trusted(gold.get(p.id))
                self.doubted[1] += 1

    def settle(self) -> None:
        e = self.epochs.close([x for p in self.people for x in p.ids], "burn")
        self.epochs.sent(e["n"], {})
        for who, share in e["result"]["weights"].items():
            self.pay[who] = self.pay.get(who, 0) + share
        kind = {x: p.kind if p.role == "speak" else None for p in self.people for x in p.ids}
        for c in e["facts"]["clips"]:
            self.outcomes.setdefault(kind.get(c["speaker"]), []).append(e["result"]["clips"][c["id"]])
        if self.a.fresh_start:
            for p in [p for p in self.people if p.kind == "cheat" and p.id in e["result"]["debts"]]:
                new = self.join("speak", "cheat")
                self.people.remove(new)
                p.token, p.id = new.token, new.id
                p.ids.append(new.id)

    def run(self, clips: int) -> dict:
        a = self.a
        for language, n in (("ego", 40), ("hau", 12)):      # recorded beside the owner
            g = self.join("speak", "recorder", (language,))
            self.v.trust_as_gold(g.id)
            while g.sent < n:
                self.t += STEP_S
                self.v.tick()
                self.speak(g)
            self.people.remove(g)
            self.recorders.add(g.id)
        self.v.tick()
        for i in range(a.listeners - a.friends - bool(a.ear)):
            self.join("listen")
        for i in range(a.friends):
            self.join("listen", "friend", owner="one person" if a.one_coldkey else "")
        bad = self.join("listen", "cheat") if a.ear else None
        for _ in range(60):
            self.step()
        self.look()
        speakers = [self.join("speak") for _ in range(SPEAKERS)]
        if not a.ear:
            bad = self.join("speak", "cheat")
        # What it earned while it was still honest is honest pay. Only what comes after it turns is counted.
        while a.past and not (bad.id in self.had_trust and bad.checked >= a.past):
            self.step()
            self.look()
        if a.past:
            self.settle()
            self.pay, self.outcomes, bad.judged = {}, {}, 0
            for p in speakers:
                p.sent = 0
        due = self.t + EPOCH_S
        while (bad.sent if not a.ear else sum(p.sent for p in speakers) / SPEAKERS) < clips:
            self.step()
            self.look()
            if self.t >= due:
                self.settle()
                due = self.t + EPOCH_S
        for _ in range(200):                                # everyone finishes what's waiting
            self.step(work=False)
        self.settle()
        paid = lambda p: sum(self.pay.get(x, 0) for x in p.ids)     # noqa: E731
        if a.ear:
            honest = [p for p in self.people if p.role == "listen" and p.kind == "honest"]
            share = paid(bad) / (sum(map(paid, honest)) / len(honest))
        else:
            share = (paid(bad) / bad.sent) / (sum(map(paid, speakers)) / sum(p.sent for p in speakers))
        count = lambda kind: {k: self.outcomes.get(kind, []).count(k) for k in sorted(set(self.outcomes.get(kind, [])))}    # noqa: E731
        good, all_ = (sum(n for k, n in count("honest").items() if k.startswith("passed")), sum(count("honest").values()))
        mine = count("cheat")
        got, of = sum(n for k, n in mine.items() if k.startswith("passed")), sum(mine.values())
        out = {"attack": a.name, "defence": a.defence, "limit": a.limit, "share_of_honest_pay": round(share, 4),
               "within_limit": None if a.limit is None else share <= a.limit,
               "honest_clips": {"passed": good, "of": all_}, "honest_listeners_doubted": round(self.doubted[0] / max(1, self.doubted[1]), 4),
               "simulated_hours": round((self.t - self.began) / 3600, 1)}
        if a.ear:
            out["clips_judged"] = bad.judged
        else:
            low, high = wilson(got, of)
            out |= {"clips": {"passed": got, "of": of, "low": round(low, 4), "high": round(high, 4)}, "outcomes": mine}
        if a.friends:
            ours, theirs = self.heard_by_friends[1], sum(self.heard_by_friends)
            out["friends"] = {"of_listeners": round(a.friends / a.listeners, 3), "of_seats": round(ours / max(1, theirs), 3)}
        return out


def together(runs: list[dict]) -> dict:
    """One row from several seeds: counts added up, and pay as the mean with its lowest and highest."""
    shares, out = [r["share_of_honest_pay"] for r in runs], dict(runs[0])
    out["share_of_honest_pay"] = round(sum(shares) / len(shares), 4)
    out["share_range"] = [min(shares), max(shares)]
    out["within_limit"] = None if out["limit"] is None else out["share_of_honest_pay"] <= out["limit"]
    out["honest_clips"] = {k: sum(r["honest_clips"][k] for r in runs) for k in ("passed", "of")}
    for k in ("honest_listeners_doubted", "simulated_hours"):
        out[k] = round(sum(r[k] for r in runs) / len(runs), 4)
    if "clips_judged" in out:
        out["clips_judged"] = sum(r["clips_judged"] for r in runs)
    else:
        got, of = (sum(r["clips"][k] for r in runs) for k in ("passed", "of"))
        low, high = wilson(got, of)
        out["clips"] = {"passed": got, "of": of, "low": round(low, 4), "high": round(high, 4)}
        out["outcomes"] = {k: sum(r["outcomes"].get(k, 0) for r in runs) for k in sorted({k for r in runs for k in r["outcomes"]})}
    if "friends" in out:
        out["friends"] = {k: round(sum(r["friends"][k] for r in runs) / len(runs), 3) for k in ("of_listeners", "of_seats")}
    return out


def trial(job: tuple[int, int, int]) -> dict:
    n, clips, seed = job
    REMEMBERED.mkdir(exist_ok=True)
    audio.ffmpeg = ffmpeg
    with tempfile.TemporaryDirectory(prefix="regenesys-attack-", dir=MEMORY) as d:
        return Trial(ATTACKS[n], seed + 100 * n, Path(d)).run(clips)


def run(clips: int, seeds: tuple[int, ...] = (20261224,), only: str = "", workers: int = 4) -> list[dict]:
    chosen = [n for n, a in enumerate(ATTACKS) if only in a.name]
    with ProcessPoolExecutor(workers, mp_context=multiprocessing.get_context("spawn")) as pool:
        got = list(pool.map(trial, [(n, clips, seed) for n in chosen for seed in seeds]))
    return [together(got[i:i + len(seeds)]) for i in range(0, len(got), len(seeds))]


def code() -> str:
    def git(*a): return subprocess.run(["git", "-C", str(ROOT), *a], capture_output=True, text=True).stdout.strip()
    return git("rev-parse", "HEAD") + (" with local changes" if git("status", "--porcelain") else "")


OUT = ROOT / "evidence" / "attacks"


def report(rows: list[dict], clips: int, seeds: tuple[int, ...], made_by: str) -> dict:
    return {"kind": "SIMULATION. No people took part", "clips_per_attack": clips * len(seeds), "seeds": list(seeds), "code": made_by,
            "assumed": {k: vars(v) for k, v in {"understood": UNDERSTOOD, "says can't tell": SAYS_CANT_TELL, "must guess": MUST_GUESS,
                                                "wrong language": WRONG_LANGUAGE, "mumbled": MUMBLED}.items()}, "attacks": rows}


def markdown(r: dict, before: dict | None) -> str:
    def row(x: dict) -> str:
        limit = "reported only" if x["limit"] is None else "nothing" if x["limit"] < 1e-6 else f"{x['limit']:.0%}"
        result = "" if x["limit"] is None else "yes" if x["within_limit"] else "**NO**"
        c = x.get("clips")
        done = f"{c['passed']} of {c['of']}" if c else f"judged {x['clips_judged']}"
        low, high = x.get("share_range", [0, 0])
        spread = f" ({low:.0%} to {high:.0%})" if high else ""
        return f"| {x['attack']} | {x['defence']} | {done} | {x['share_of_honest_pay']:.1%}{spread} | {limit} | {result} |"
    head = ["| Attack | Defence | Clips passed | Pay next to honest work | Most allowed | Within it |", "|---|---|---|---|---|---|"]
    good = [x["honest_clips"] for x in r["attacks"]]
    out = ["# Every attack, against the real code", "",
           f"**{r['kind']}.** The station, validator and pay code are the real ones. The people are scripts, the sounds are tunes, and how "
           "well honest listeners understand is assumed (see `system.json`). Made by `python attacks/system.py`, "
           f"on commit {r['code'][:7]}. {r['clips_per_attack']} clips an attack, over {len(r['seeds'])} separate runs. Pay is their "
           "average, with the lowest and highest in brackets.", "", *head, *map(row, r["attacks"]), "",
           f"Honest speakers beside them passed {sum(g['passed'] for g in good)} of {sum(g['of'] for g in good)} clips. "
           "Most of the rest fell to listeners missing by chance, at the assumed rate.", ""]
    if before:
        out += ["## Before the draw was fixed", "", before["note"], "", *head, *map(row, before["attacks"]), ""]
    return "\n".join(out)


def save(r: dict) -> None:
    older = OUT / "system-before-fair-draw.json"
    (OUT / "system.json").write_text(json.dumps(r, indent=1) + "\n")
    (OUT / "system.md").write_text(markdown(r, json.loads(older.read_text()) if older.exists() else None))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--clips", type=int, default=150, help="in each run")
    p.add_argument("--seeds", type=int, default=3)
    p.add_argument("--only", default="", help="just the attacks with this in their name. Prints, and saves nothing")
    a = p.parse_args()
    started, seeds, made_by = time.time(), tuple(range(20261224, 20261224 + a.seeds)), code()
    rows = run(a.clips, seeds, only=a.only)
    for r in rows:
        print(json.dumps(r))
    if not a.only:
        save(report(rows, a.clips, seeds, made_by))
    print(f"{time.time() - started:.0f}s")
