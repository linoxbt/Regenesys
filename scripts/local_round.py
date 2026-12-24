"""One whole round of Regenesys on a private chain: speak, listen, score, pay, and check the record.

    scripts/localnet.sh start
    python scripts/local_round.py --open            open weights, for machines that can't reach api.drand.sh
    python scripts/local_round.py                   hidden weights (commit-reveal), as on testnet
    python scripts/local_round.py --open --save evidence/runs      also keep the record
    python scripts/local_round.py --open --phones   four of them use the real app, in real phone-sized browsers. Build web/ first
    python scripts/local_round.py --open --hard     every cheat at once, three stations, one killed for good, and a corrupt validator

SIMULATED. Nobody here is a person. Scripted phones "speak" by playing tones that spell out a picture, in a made-up code
for each language, and others decode them. The language rates are made up too. It proves the machinery, not that people
understand each other. The station and the validator are separate programs that only talk over signed requests.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import os
import random
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import bittensor as bt
import httpx
import numpy as np
import soundfile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "packages")]

from chain import weights as chain_weights  # noqa: E402
from chain.seal import StationKey  # noqa: E402
from core import audio, evidence  # noqa: E402
from scripts import subnet as operator  # noqa: E402
from scripts import verify  # noqa: E402
from scripts.chain_check import LOCAL, Wallet, bank, send  # noqa: E402
from station.store import Station  # noqa: E402

RATE = 16000
MARK = {"ego": 6200, "hau": 6400}       # a tone that says which made-up code this is
SECRET, PLACE = 6600, 6800      # tones that say "this is in the friends' secret code" and "picture two"
SPELL = [3300 + 170 * i for i in range(16)]     # above the tune, and below what a phone's compression throws away
SECRET_SPELL = [f + 85 for f in SPELL]          # the friends' code sits in between, where nobody else knows to listen
RATES = {"simulated": True, "note": "Made up for a local test. Not a measurement of anything.", "languages": {
    "ego": {"native_right": 190, "native_n": 200, "ai_right": 60, "ai_n": 200},
    "hau": {"native_right": 190, "native_n": 200, "ai_right": 130, "ai_n": 200}}}


# --------------------------------------------- a made-up spoken code, so nobody is told the answer

def bits(picture: dict, language: str) -> np.ndarray:
    h = hashlib.sha256((language + json.dumps(picture, sort_keys=True)).encode()).digest()
    return np.unpackbits(np.frombuffer(h[:2], np.uint8))


def synthetic_speech(picture: dict | None, language: str, rng: random.Random, seconds: float = 6, trick: str = "") -> bytes:
    """A random tune with the picture spelled out in high tones. None is a mumble: right language, no meaning.
    As a trick it can be spelled in a code only friends know, or say "picture two" and nothing else."""
    t = np.arange(int(RATE * 0.2)) / RATE
    tune = np.concatenate([sum(np.sin(2 * np.pi * rng.uniform(150, 3000) * t) for _ in range(3)) for _ in range(int(seconds / 0.2))])
    t = np.arange(len(tune)) / RATE
    tones = [MARK[language]] + [f for f, on in zip(SECRET_SPELL if trick == "secret" else SPELL, bits(picture, trick or language) if picture else [], strict=False) if on]
    tones += [SECRET] * (trick == "secret") + [PLACE] * (trick == "place")
    sound = 0.08 * tune + 0.045 * sum(np.sin(2 * np.pi * f * t) for f in tones)
    out = io.BytesIO()
    soundfile.write(out, sound, RATE, format="WAV")
    return out.getvalue()


def understand(sound: bytes, pictures: list[dict], asked: str, friend: bool = False) -> dict:
    """What a careful listener would answer, from the sound alone. Like a person, it takes the closest match, so a clip that
    a phone has squeezed or skipped is still understood, and says "I can't tell" when nothing was spelled out.
    A friend also knows the secret code, and always says the language was right."""
    x = np.frombuffer(audio.ffmpeg(["-i", "pipe:0", "-f", "s16le", "pipe:1"], sound), "<i2") / 32768
    power = np.abs(np.fft.rfft(x)) / len(x)

    def loud(f: float) -> float:
        near = power[int((f - 3) * len(x) / RATE):int((f + 3) * len(x) / RATE)]     # a skip in the sound smears a tone
        return np.sqrt((near ** 2).sum())
    language = max(MARK, key=lambda k: loud(MARK[k]))
    if loud(MARK[language]) < 0.008:
        return {"pick": None, "language_ok": "no"}
    if loud(PLACE) > 0.01:
        return {"pick": 1, "language_ok": "yes"}        # the second picture on their own screen
    in_on_it = friend and loud(SECRET) > 0.01
    if in_on_it:
        language = asked = "secret"
    heard = np.array([loud(f) for f in (SECRET_SPELL if in_on_it else SPELL)])
    there = heard - heard.max() / 2         # above zero if the tone was spelled, below if it wasn't. Both count for a match
    fits = [np.where(bits(p, language) == 1, there, -there).sum() for p in pictures]
    clear = heard.max() > 0.01 and sorted(fits)[-1] - sorted(fits)[-2] > 0.008
    return {"pick": int(np.argmax(fits)) if clear else None, "language_ok": "yes" if language == asked else "no"}


# ------------------------------------------------------------------------------- scripted phones

class Phone(threading.Thread):
    """One scripted participant, using the same web API as the real app."""
    def __init__(self, base: str, token: str, role: str, does: str, limit: int, seed: int, overheard):
        super().__init__(daemon=True)
        self.http = httpx.Client(base_url=base + "/api/", headers={"Authorization": "Bearer " + token}, timeout=20, trust_env=False)
        self.role, self.does, self.limit, self.rng, self.overheard = role, does, limit, random.Random(seed), overheard
        self.done, self.stop, self.error = 0, threading.Event(), None

    def run(self) -> None:
        try:
            self.http.post("agree", json={"adult": True, "testing": True}).raise_for_status()
            while not self.stop.wait(0.4):
                try:
                    task = self.http.get("state").raise_for_status().json()[self.role]["task"]
                    if task and self.done < self.limit:
                        (self.speak if self.role == "speak" else self.listen)(task)
                except httpx.TransportError:
                    continue            # no signal, or the station is down: try again, as the app does
        except Exception as e:
            self.error = f"{type(e).__name__}: {str(e)[:200]}"

    def speak(self, task: dict) -> None:
        picture, language = task["pictures"][task["target"]], task["language"]
        if self.does.startswith("copy"):
            sound = self.overheard()        # somebody else's recording
            if sound is None:
                return
            if self.does == "copy, altered":        # quieter, trimmed and saved again
                x = np.frombuffer(audio.ffmpeg(["-i", "pipe:0", "-f", "s16le", "pipe:1"], sound), "<i2") / 32768
                out = io.BytesIO()
                soundfile.write(out, 0.6 * x[int(0.4 * RATE):], RATE, format="WAV")
                sound = out.getvalue()
        elif self.does == "wrong language":
            sound = synthetic_speech(picture, "hau", self.rng)
        else:
            sound = synthetic_speech(None if self.does in ("mumble", "place") else picture, language, self.rng,
                                     trick=self.does if self.does in ("secret", "place") else "")
        times = 3 if self.does == "sends everything three times" else 1      # as a phone on bad signal would
        with ThreadPoolExecutor(times) as pool:
            sent = list(pool.map(lambda _: self.http.post(f"clip/{task['task_id']}", content=sound), range(times)))
        for r in sent:
            for _ in range(20):
                if r.status_code != 429:
                    break
                self.stop.wait(1)       # "busy, try again": the station takes one recording at a time from each link
                r = self.http.post(f"clip/{task['task_id']}", content=sound)
            r.raise_for_status()
        self.done += 1

    def listen(self, task: dict) -> None:
        r = self.http.get(f"sound/{task['task_id']}")
        if r.status_code != 200:
            return
        if self.does == "guess" or self.does == "guess later" and self.done >= 30:
            answer = {"pick": self.rng.randrange(6), "language_ok": "yes"}
        else:
            answer = understand(r.content, task["pictures"], task["language"], friend=self.does == "friend")
        self.http.post("answer", json={"task_id": task["task_id"], "answer_ms": 3000, **answer}).raise_for_status()
        self.done += 1


class Voice(BaseHTTPRequestHandler):
    """A mouth and ears for the browsers. They send only what a person would have: the picture on their screen to say
    aloud, or the sound that came to their phone and the pictures they can see."""
    def do_POST(self) -> None:
        asked = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/say":
            answer = base64.b64encode(synthetic_speech(asked["picture"], asked["language"], random.SystemRandom())).decode()
        else:
            answer = next(({"pick": a["pick"], "language": x} for x in MARK for a in
                           [understand(base64.b64decode(asked["sound"]), asked["pictures"], x)] if a["language_ok"] == "yes"),
                          {"pick": None, "language": None})
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps(answer).encode())

    def log_message(self, *_) -> None:
        pass


class Browsers:
    """Real Chromium pages, driven by tests/e2e/phones.js. Everything they do goes through the app's own buttons."""
    def __init__(self, base: str, people: list[dict], shots: Path | None):
        voice = ThreadingHTTPServer(("127.0.0.1", 0), Voice)
        threading.Thread(target=voice.serve_forever, daemon=True).start()
        self.phones = {p["name"]: BrowserPhone(self, p["name"]) for p in people}
        self.program = subprocess.Popen(["node", str(ROOT / "tests" / "e2e" / "phones.js")], stdin=subprocess.PIPE,
                                        stdout=subprocess.PIPE, text=True)
        self.tell(base=base, voice=f"http://127.0.0.1:{voice.server_port}", people=people, shots=str(shots) if shots else None)
        threading.Thread(target=self.read, daemon=True).start()

    def tell(self, **what) -> None:
        self.program.stdin.write(json.dumps(what) + "\n")
        self.program.stdin.flush()

    def read(self) -> None:
        for line in self.program.stdout:
            said = json.loads(line)
            vars(self.phones[said.pop("name")]).update(said)
        for ph in self.phones.values():
            ph.error = ph.error or (None if ph.stop.is_set() else "the browser closed")


class BrowserPhone:
    def __init__(self, browsers: Browsers, name: str):
        self.browsers, self.name, self.stop = browsers, name, threading.Event()
        self.done, self.error, self.survived, self.earned, self.left = 0, None, False, None, False

    def start(self) -> None:
        self.browsers.tell(do="start", name=self.name)


IN_BROWSERS = {     # which of the cast use the real app, the screens they read, and whose signal drops while sending
    "speaker one": {"screens": "en", "drops": True}, "speaker two": {"screens": "hau"},
    "listener 1": {"screens": "en"}, "listener 2": {"screens": "hau"}}


CAST = [    # name, role, what they do, languages, clips they send
    ("recorder one", "speak", "speak", ["ego"], 20), ("recorder two", "speak", "speak", ["hau"], 20),
    ("speaker one", "speak", "speak", ["ego"], 4), ("speaker two", "speak", "speak", ["hau"], 4),
    ("mumbler", "speak", "mumble", ["ego"], 2), ("copycat", "speak", "copy", ["ego"], 2),
    *((f"listener {n}", "listen", "listen", ["ego", "hau"], 10_000) for n in range(1, 11)),
    ("guesser", "listen", "guess", ["ego", "hau"], 10_000)]


HARD = [    # everyone above, and these. Stations: 0 stays up, 1 is killed and comes back, 2 is killed for good
    ("impatient", "speak", "sends everything three times", ["ego"], 4), ("copycat two", "speak", "copy, altered", ["ego"], 2),
    ("hausa speaker", "speak", "wrong language", ["ego"], 4), ("place speaker", "speak", "place", ["ego"], 4),
    ("code speaker", "speak", "secret", ["ego"], 6), *((f"friend {n}", "listen", "friend", ["ego"], 10_000) for n in range(1, 4)),
    ("late guesser", "listen", "guess later", ["ego", "hau"], 10_000),
    ("lost speaker", "speak", "speak", ["ego"], 10_000), *((f"lost listener {n}", "listen", "listen", ["ego", "hau"], 10_000) for n in (1, 2))]
AT_STATION = {**{f"listener {n}": 1 for n in range(7, 11)}, "speaker two": 1, "friend 1": 1,
              "lost speaker": 2, "lost listener 1": 2, "lost listener 2": 2}
HONEST = ("speaker one", "speaker two", "impatient")
CHEATS = ("mumbler", "copycat", "copycat two", "hausa speaker", "place speaker", "code speaker")


def untested(cast: list[tuple], answered: dict, unheard: dict, recorded: bool) -> list[str]:
    """Listeners who still need known-answer clips: ten in each language. Clips planted in another language don't count, so a
    guesser, who never earns trust, now and then hears everything there is without reaching ten. Nobody else is let off."""
    return [f"{name} has {answered.get((name, x), 0)} in {x}" for name, role, does, languages, _ in cast if role == "listen"
            for x in languages if answered.get((name, x), 0) < 10
            and not (does.startswith("guess") and recorded and not unheard.get((name, x), 0))]


def my_address() -> str:
    """This machine's own address. The chain refuses 127.0.0.1."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.connect(("192.0.2.1", 9))         # nothing is sent: it only picks the interface
        return s.getsockname()[0]


def free_port(host: str) -> int:
    with socket.socket() as s:
        s.bind((host, 0))
        return s.getsockname()[1]


def throwaway_wallet(folder: Path) -> Wallet:
    """The validator's program reads its hotkey from disk, as a real one does. The coldkey never stays there."""
    disk = bt.Wallet(name="validator", hotkey="default", path=str(folder))
    disk.create_new_coldkey(use_password=False, overwrite=True, suppress=True)
    disk.create_new_hotkey(use_password=False, overwrite=True, suppress=True)
    w = Wallet("validator")
    w.coldkey = w.coldkeypub = disk.coldkey
    w.hotkey = disk.hotkey
    (folder / "validator" / "coldkey").unlink()
    return w


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--open", action="store_true", help="turn commit-reveal off on this local subnet")
    p.add_argument("--save", type=Path, help="copy the record into this folder")
    p.add_argument("--epoch", type=float, default=30)
    p.add_argument("--phones", action="store_true", help="four people use the real app in browsers. Needs node and playwright")
    p.add_argument("--hard", action="store_true", help="every cheat at once, on three stations, one of them killed for good")
    p.add_argument("--shots", type=Path, help="with --phones, keep screenshots here")
    a = p.parse_args()
    if a.hard and a.phones:
        p.error("--hard and --phones are separate runs")
    cast = CAST + HARD if a.hard else CAST
    at = {name: AT_STATION.get(name, 0) if a.hard else 0 for name, *_ in cast}
    started, failed = time.time(), []

    def check(what: str, ok: bool, detail="") -> None:
        print(f"{'PASS' if ok else 'FAIL'}  {time.time() - started:5.1f}s  {what}" + (f"  ({detail})" if detail != "" else ""), flush=True)
        if not ok:
            failed.append(what)

    def wait(what: str, ready, seconds: float, why=lambda: "") -> None:
        until = time.time() + seconds
        while time.time() < until:
            for ph in phones.values():
                if ph.error:
                    raise SystemExit(f"FAIL  a scripted phone broke: {ph.error}")
            if any(x.poll() is not None for n, x in programs.items() if n not in dead):
                raise SystemExit("FAIL  a program stopped by itself")
            if ready():
                return check(what, True)
            time.sleep(0.5)
        check(what, False, f"ran out of time. {why()}")

    folder = Path(tempfile.mkdtemp(prefix="regenesys-local-"))
    # ---- the subnet, with a separate coldkey for everyone
    chain = bt.Subtensor(LOCAL)
    owner, validator = Wallet("owner"), throwaway_wallet(folder / "wallets")
    people = {name: Wallet(name) for name, *_ in cast}
    price = chain.read("subnet_registration_cost").tao
    most = 450 if a.hard else 40        # joining costs more with every account, and falls again with time
    pay = [(owner, price + 100), (validator, 1000), *((w, most + 10) for w in people.values())]
    send(chain, bt.Batch([bt.Transfer(dest_ss58=w.coldkey.ss58_address, amount_tao=x) for w, x in pay]), bank(), 3)
    netuid = operator.create(chain, owner)
    host = my_address()
    ports = [(free_port(host), free_port("127.0.0.1")) for _ in range(max(at.values()) + 1)]     # for validators, for phones
    stations = [Station(folder / f"app{n}" / "station") for n in range(len(ports))]
    sealed_with = [StationKey(s.folder / "station.key").certificate for s in stations]
    held = bt.Policy(max_spend_tao=500, allowed_netuids=[netuid])

    names_of = {w: n for n, w in people.items()}

    def join(w: Wallet) -> None:
        mine = bt.Subtensor(LOCAL, policy=held)
        operator.join(mine, w, netuid, most)
        if w is not validator:
            operator.publish(mine, w, netuid, host, ports[at[names_of[w]]][0], sealed_with[at[names_of[w]]])
    ours = bt.Subtensor(LOCAL, policy=held)
    if a.open:
        send(ours, bt.SetHyperparameter(netuid=netuid, name="commit_reveal_weights_enabled", value=False), owner, 80, 0.7)      # open for a few seconds in every 20 or so
    operator.start(ours, owner, netuid)
    join(validator)
    operator.stake(ours, validator, netuid, 100, protect=False)
    with ThreadPoolExecutor(5) as pool:
        list(pool.map(join, people.values()))
    check("a subnet with one validator and everyone's own hotkey", True, f"netuid {netuid}, {len(people)} hotkeys, all ours")

    programs: dict[str, subprocess.Popen] = {}
    dead: set[str] = set()
    phones: dict[str, Phone | BrowserPhone] = {}
    browsers: Browsers | None = None
    record = folder / "run"
    env = {**os.environ, "REGENESYS_VALIDATOR_DATA": str(folder / "validator"),
           "NO_PROXY": "*", "no_proxy": "*"}

    def start(name: str, *args: str, data: str = "app") -> None:
        with open(folder / f"{name}.log", "a") as log:
            programs[name] = subprocess.Popen([sys.executable, "-m", *args], cwd=ROOT, env={**env, "REGENESYS_APP_DATA": str(folder / data)},
                                              stdout=log, stderr=log)

    def start_station(n: int) -> None:
        port, web = ports[n]
        start(f"station {n}", "station", "serve", "--port", str(web), "--netuid", str(netuid), "--miner-host", host, "--miner-port",
              str(port), "--validator", validator.hotkey.ss58_address,
              *(["--drafts"] if a.phones else []), data=f"app{n}")     # nobody here is real, so the unchecked Hausa screens can be used
        for _ in range(100):
            try:
                httpx.get(f"http://127.0.0.1:{web}/api/state", trust_env=False)
                return
            except httpx.HTTPError:
                time.sleep(0.2)

    def start_validator() -> None:
        start("validator", "validator", "run", "--network", "local", "--netuid", str(netuid), "--wallet", "validator",
              "--wallet-path", str(folder / "wallets"), "--benchmark", str(folder / "rates.json"), "--capacity", "10",
              "--epoch", str(a.epoch), "--every", "0.5", "--gold-delay", "2", "--evidence", str(record),
              *(["--listen", "30"] if a.hard else []))        # so seats held by a dead station come free within this test

    try:
        (folder / "rates.json").write_text(json.dumps(RATES))
        tokens = {name: stations[at[name]].invite(name, [role], languages, people[name].hotkey.ss58_address)
                  for name, role, _, languages, _ in cast}
        for name in ("recorder one", "recorder two"):
            subprocess.run([sys.executable, "-m", "validator", "gold", people[name].hotkey.ss58_address], cwd=ROOT, env=env,
                           check=True, stdout=subprocess.DEVNULL)
        for n in range(len(ports)):
            start_station(n)
        base = [f"http://127.0.0.1:{web}" for _, web in ports]
        start_validator()

        def overheard() -> bytes | None:
            """What a copycat could get hold of: a clip of the first speaker's that the validator already has."""
            clip = rows(f"SELECT c.id FROM clips c JOIN rounds r ON r.task_id=c.round WHERE speaker='{key['speaker one']}' ORDER BY at")
            return (folder / "app0" / "station" / "recorded" / f"{clip[0][0]}.flac").read_bytes() if clip else None
        key = {n: w.hotkey.ss58_address for n, w in people.items()}
        for n, (name, role, does, _, limit) in enumerate(cast):
            phones[name] = Phone(base[at[name]], tokens[name], role, does, limit, n, overheard)
        if a.phones:
            limits = {name: limit for name, _, _, _, limit in CAST}
            browsers = Browsers(base[0], [{"name": n, "token": tokens[n], "role": n.split()[0], "limit": limits[n], **how}
                                       for n, how in IN_BROWSERS.items()], a.shots)
            phones.update(browsers.phones)
        early = [k for k in phones if k.startswith(("recorder", "listener", "guesser", "friend", "late", "lost listener"))]
        for k in early:
            phones[k].start()

        def rows(sql: str, *values) -> list:
            import sqlite3
            con = sqlite3.connect(f"file:{folder / 'validator' / 'validator.sqlite'}?mode=ro", uri=True, timeout=10)
            try:
                return con.execute(sql, values).fetchall()
            finally:
                con.close()
        def short() -> list[str]:
            names, known = {k: n for n, k in key.items()}, "clips c JOIN rounds r ON r.task_id=c.round"
            answered = {(names[who], x): n for who, x, n in rows(f"SELECT listener, asked, count(*) FROM {known} JOIN seats s ON "
                        "s.clip=c.id WHERE purpose='gold' AND s.state='answered' AND asked=language GROUP BY 1,2")}
            unheard = {(name, x): n for name in names.values() if name.endswith("guesser") for x, n in rows(
                f"SELECT language, count(*) FROM {known} WHERE status='gold' AND NOT EXISTS (SELECT 1 FROM seats s WHERE "
                "s.clip=c.id AND s.listener=? AND s.state='answered') GROUP BY 1", key[name])}
            sent = {name: limit for name, _, _, _, limit in cast if name.startswith("recorder")}
            arrived = rows(f"SELECT count(*) FROM {known} JOIN gold_speakers g ON g.person=r.speaker")[0][0]
            recorded = arrived >= sum(sent.values())        # whatever became of them
            return untested(cast, answered, unheard, recorded)
        wait("every listener was tested on known answers", lambda: not short(), 150, lambda: "; ".join(short()))

        for k in phones:
            if k not in early:
                phones[k].start()
        wait("strangers started judging", lambda: rows("SELECT 1 FROM seats WHERE purpose='panel' AND state='answered'"), 60)
        if a.hard:
            for name in ("lost listener 1", "lost listener 2"):
                phones[name].stop.set()         # they've put the phone down with work on it
            wait("the station about to die held seats on real panels", lambda: rows(
                "SELECT 1 FROM seats WHERE purpose='panel' AND state='open' AND sent=1 AND listener IN (?,?)",
                key["lost listener 1"], key["lost listener 2"]), 60)
            for name in ("lost speaker", "lost listener 1", "lost listener 2"):
                phones.pop(name).stop.set()
            for n in (1, 2):
                programs[f"station {n}"].send_signal(signal.SIGKILL)
                dead.add(f"station {n}")
            check("two of three stations were killed without warning", True)
            time.sleep(6)
            start_station(1)
            dead.discard("station 1")
            check("one came back, with only what it had saved", True)
        programs["validator"].send_signal(signal.SIGKILL)       # no warning, in the middle of a round
        programs["validator"].wait()
        time.sleep(2)
        start_validator()
        check("the validator was killed mid-round and started again", True)

        counted = [x for x in ("mumbler", "copycat", *HONEST, *CHEATS) if x in key]
        want = sum(limit for name, _, _, _, limit in cast if name in counted)

        def settled() -> bool:
            done = {c["id"] for e in evidence.read(record) if e["kind"] == "epoch" for c in e["facts"]["clips"]
                    if c["speaker"] in [key[x] for x in counted]}
            return len(done) >= want
        wait(f"all {want} clips were judged and paid or refused", settled, 300 if a.hard else 180)

        def shown() -> bool:
            last = max(e["epoch"] for e in evidence.read(record) if e["kind"] == "epoch" and e["facts"]["clips"])
            return any(e["kind"] == "paid" and e["epoch"] >= last for e in evidence.read(record))
        wait("the chain shows the weights, and paid on them", shown, 120)
        held_by = lambda: {n.hotkey: n.alpha_stake.alpha for n in chain.subnets.metagraph(netuid, commitments=False).neurons}  # noqa: E731
        if a.phones:
            check("a clip sent while the signal was gone survived closing the page", phones["speaker one"].survived)

            browsers.tell(do="earned", name="speaker one")
            wait("the speaker's phone shows the tokens the chain holds for them", lambda: (phones["speaker one"].earned or 0) > 0
                 and abs(phones["speaker one"].earned - held_by()[key["speaker one"]]) < 0.1, 40)
            mine = [r[0] for r in rows(f"SELECT c.id FROM clips c JOIN rounds r ON r.task_id=c.round WHERE speaker='{key['speaker two']}'")]
            copies = lambda: [f for f in folder.rglob("*.flac") if f.stem in mine]  # noqa: E731
            had = len(copies())
            browsers.tell(do="leave", name="speaker two")
            wait("one tap deleted the other speaker's voice from both programs", lambda: phones["speaker two"].left and not copies(), 30)
            check("there were copies to delete", had >= 2 * len(mine) >= 8, f"{had} files of {len(mine)} clips")
        for ph in phones.values():
            ph.stop.set()
        for n, x in programs.items():
            if n not in dead:
                x.send_signal(signal.SIGTERM)
        for x in programs.values():
            x.wait(20)

        # ---- read the chain ourselves, and hold it against the record
        entries = evidence.read(record)
        last = [e for e in entries if e["kind"] == "sent"][-1]
        graph = chain.read("metagraph", netuid=netuid)
        me = graph["hotkeys"].index(validator.hotkey.ss58_address)
        row = {int(k): float(v) for k, v in dict(chain.read("weights", netuid=netuid).get(me, {})).items()}
        total = sum(row.values()) or 1
        sent = [{int(k): v for k, v in e["uids"].items()} for e in entries if e["kind"] == "sent"]
        check("the weights on the chain are ones the record says we sent", any(
            all(abs(s.get(u, 0) - row.get(u, 0) / total) < 1e-4 for u in {*s, *row}) for s in sent), f"epoch {last['epoch']}")
        outcome: dict = {}
        earned: dict = {}
        names = {v: k for k, v in key.items()}
        for e in entries:
            if e["kind"] == "epoch":
                for c in e["facts"]["clips"]:
                    outcome.setdefault(names[c["speaker"]], []).append(e["result"]["clips"][c["id"]])
                for k, v in e["result"]["weights"].items():
                    earned[names.get(k, "burned")] = earned.get(names.get(k, "burned"), 0) + v
        check("both honest speakers passed and were paid", all(
            earned.get(s, 0) > 0 and all(r.startswith("passed") for r in outcome[s]) for s in HONEST if s in key), outcome)
        check("mumbling, copying and guessing earned nothing", not {"mumbler", "copycat", "guesser"} & set(earned)
              and set(outcome["mumbler"]) == {"failed"} and set(outcome["copycat"]) == {"duplicate"})
        if a.hard:
            check("an altered copy, the wrong language and \"picture two\" earned nothing",
                  not {"copycat two", "hausa speaker", "place speaker"} & set(earned))
            per_clip = lambda n: earned.get(n, 0) / len(outcome[n])     # noqa: E731
            check("a secret code with 3 friends listening earned under 10% of honest pay per clip",
                  per_clip("code speaker") < 0.1 * per_clip("speaker one"), f"{outcome['code speaker']}, {per_clip('code speaker') / per_clip('speaker one'):.1%}")
            check("a clip sent three times counted once", len(outcome["impatient"]) == 4, f"{len(outcome['impatient'])} clips from 12 uploads")
        check("the harder language paid more", earned["speaker one"] > earned["speaker two"],
              f"{earned['speaker one']:.3f} against {earned['speaker two']:.3f}")
        holds = {n: held_by()[k] for n, k in key.items()}
        check("the chain holds tokens for everyone who earned, and none for the cheats", all(
            (holds[n] > 0) == (earned.get(n, 0) > 0) for n in holds if n not in ("friend 1", "friend 2", "friend 3")), f"speaker one {holds['speaker one']:.2f}, guesser {holds['guesser']:.2f}")
        # Work goes to whoever is free, so in a short round someone slow may be given no stranger's clip at all. Anyone who
        # did judge one has to be paid for it. The seats show whether a missing listener had no work, or lost it.
        judged = {f"listener {n}": 0 for n in range(1, 11)}
        for e in entries:
            for c in e["facts"]["clips"] if e["kind"] == "epoch" else []:
                for v in c["panel"] + (c["audit"] or []):
                    judged[names[v["listener"]]] = judged.get(names[v["listener"]], 0) + 1
        idle = [n for n, k in judged.items() if not k]
        check("every listener who judged a stranger's clip was paid", all(earned.get(n, 0) > 0 for n, k in judged.items()
              if k and n.startswith("listener")), f"clips judged: {judged}")
        lost = [(names[k], state, n) for k, state, n in rows("SELECT listener, state, count(*) FROM seats WHERE purpose<>'gold' "
                "GROUP BY 1,2") if names[k] in idle]
        check("at least 8 of the 10 listeners judged one, and the rest never answered one", len(idle) <= 2 and not any(
            state == "answered" for _, state, _ in lost), f"no clip judged: {idle}, their seats: {lost}")
        if a.phones:
            check("strangers' clips were judged through the real app", any(judged[n] for n in ("listener 1", "listener 2")))

        if a.hard:
            # ---- the validator turns corrupt: the record stays right, and the chain is told to pay its friend
            uid = {n.hotkey: n.uid for n in chain.subnets.metagraph(netuid, commitments=False).neurons}
            bribe = {uid[key["code speaker"]]: 1.0}
            for _ in range(20):         # the chain takes one set of weights every 100 blocks
                try:
                    chain_weights.send(ours, validator, netuid, bribe)
                    break
                except Exception:
                    time.sleep(3)
            until = time.time() + 120
            while time.time() < until and not chain_weights.same(bribe, now_ := chain_weights.seen(chain, netuid, me)):
                time.sleep(1)
            check("a validator that pays a friend behind the record's back is caught by reading the chain",
                  chain_weights.same(bribe, now_) and not any(chain_weights.same(s, now_) for s in sent), "the record says otherwise")

        print("\nChecking the record, as anyone could:")
        # Work in progress can be tested, but only a run of saved code can be kept as evidence.
        verify.check_run(record, lambda claim, ok, detail="": check(claim, ok or (claim.startswith("It ran on code") and not a.save), detail))
        if a.save and not failed:
            to = a.save / time.strftime("%Y%m%dT%H%M%SZ-local-simulated" + "-hard" * a.hard, time.gmtime(started))
            shutil.copytree(record, to)
            print(f"\nSaved to {to}")
    finally:
        for ph in phones.values():
            ph.stop.set()
        if browsers:
            browsers.program.kill()
        for x in programs.values():
            if x.poll() is None:
                x.kill()
        if failed or sys.exc_info()[0]:
            for name in programs:
                print(f"\n--- last lines from the {name}\n" + "\n".join((folder / f"{name}.log").read_text().splitlines()[-25:]))
        shutil.rmtree(folder, ignore_errors=True)
    print(f"\n{'FAIL' if failed else 'PASS'}  SIMULATED people, local chain, keys all ours, {time.time() - started:.0f}s")
    return bool(failed)


if __name__ == "__main__":
    sys.exit(main())
