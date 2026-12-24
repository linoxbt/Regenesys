"""One whole round of Regenesys on a private chain: speak, listen, score, pay, and check the record.

    scripts/localnet.sh start
    python scripts/local_round.py --open            open weights, for machines that can't reach api.drand.sh
    python scripts/local_round.py                   hidden weights (commit-reveal), as on testnet
    python scripts/local_round.py --open --save evidence/runs      also keep the record

SIMULATED. Nobody here is a person. Scripted phones "speak" by playing tones that spell out a picture, in a made-up code
for each language, and others decode them. The language rates are made up too. It proves the machinery, not that people
understand each other. The station and the validator are separate programs that only talk over signed requests.
"""
from __future__ import annotations

import argparse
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
from pathlib import Path

import bittensor as bt
import httpx
import numpy as np
import soundfile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "packages")]

from core import audio, evidence  # noqa: E402
from scripts import verify  # noqa: E402
from scripts.chain_check import LOCAL, Wallet, bank, send  # noqa: E402
from station.store import Station  # noqa: E402

RATE = 16000
MARK = {"ego": 7500, "hau": 7700}       # a tone that says which made-up code this is
RATES = {"simulated": True, "note": "Made up for a local test. Not a measurement of anything.", "languages": {
    "ego": {"native_right": 190, "native_n": 200, "ai_right": 60, "ai_n": 200},
    "hau": {"native_right": 190, "native_n": 200, "ai_right": 130, "ai_n": 200}}}


# --------------------------------------------- a made-up spoken code, so nobody is told the answer

def bits(picture: dict, language: str) -> np.ndarray:
    h = hashlib.sha256((language + json.dumps(picture, sort_keys=True)).encode()).digest()
    return np.unpackbits(np.frombuffer(h[:3], np.uint8))


def synthetic_speech(picture: dict | None, language: str, rng: random.Random, seconds: float = 6) -> bytes:
    """A random tune with the picture spelled out in high tones. None is a mumble: right language, no meaning."""
    t = np.arange(int(RATE * 0.2)) / RATE
    tune = np.concatenate([sum(np.sin(2 * np.pi * rng.uniform(150, 3000) * t) for _ in range(3)) for _ in range(int(seconds / 0.2))])
    t = np.arange(len(tune)) / RATE
    tones = [MARK[language]] + [4000 + 140 * i for i, on in enumerate(bits(picture, language) if picture else []) if on]
    sound = 0.08 * tune + 0.03 * sum(np.sin(2 * np.pi * f * t) for f in tones)
    out = io.BytesIO()
    soundfile.write(out, sound, RATE, format="WAV")
    return out.getvalue()


def understand(sound: bytes, pictures: list[dict], asked: str) -> dict:
    """What a careful listener would answer, from the sound alone."""
    x = np.frombuffer(audio.ffmpeg(["-i", "pipe:0", "-f", "s16le", "pipe:1"], sound), "<i2") / 32768
    power = np.abs(np.fft.rfft(x)) / len(x)

    def on(f: float) -> bool:
        at = int(f * len(x) / RATE)
        return power[at - 3:at + 4].max() > 0.007
    language = next((k for k, f in MARK.items() if on(f)), None)
    heard = np.array([on(4000 + 140 * i) for i in range(24)])
    match = [i for i, p in enumerate(pictures) if language and (bits(p, language) == heard).all()]
    return {"pick": match[0] if len(match) == 1 else None, "language_ok": "yes" if language == asked else "no"}


# ------------------------------------------------------------------------------- scripted phones

class Phone(threading.Thread):
    """One scripted participant, using the same web API as the real app."""
    def __init__(self, base: str, token: str, role: str, does: str, limit: int, seed: int, heard: dict):
        super().__init__(daemon=True)
        self.http = httpx.Client(base_url=base + "/api/", headers={"Authorization": "Bearer " + token}, timeout=20, trust_env=False)
        self.role, self.does, self.limit, self.rng, self.heard = role, does, limit, random.Random(seed), heard
        self.done, self.stop, self.error = 0, threading.Event(), None

    def run(self) -> None:
        try:
            self.http.post("agree", json={"adult": True, "testing": True}).raise_for_status()
            while not self.stop.wait(0.4):
                task = self.http.get("state").raise_for_status().json()[self.role]["task"]
                if task and self.done < self.limit:
                    (self.speak if self.role == "speak" else self.listen)(task)
        except Exception as e:
            self.error = f"{type(e).__name__}: {str(e)[:200]}"

    def speak(self, task: dict) -> None:
        if self.does == "copy":
            sound = self.heard.get("clip")      # somebody else's recording, once it has been sent and collected
            if sound is None or time.monotonic() - self.heard["at"] < 6:
                return
        else:
            sound = synthetic_speech(None if self.does == "mumble" else task["pictures"][task["target"]], task["language"], self.rng)
        self.http.post(f"clip/{task['task_id']}", content=sound).raise_for_status()
        self.done += 1
        if self.does == "speak" and "clip" not in self.heard:
            self.heard.update(clip=sound, at=time.monotonic())

    def listen(self, task: dict) -> None:
        if self.does == "guess":
            answer = {"pick": self.rng.randrange(6), "language_ok": "yes"}
        else:
            r = self.http.get(f"sound/{task['task_id']}")
            if r.status_code != 200:
                return
            answer = understand(r.content, task["pictures"], task["language"])
        self.http.post("answer", json={"task_id": task["task_id"], "answer_ms": 3000, **answer}).raise_for_status()
        self.done += 1


CAST = [    # name, role, what they do, languages, clips they send
    ("recorder one", "speak", "speak", ["ego"], 20), ("recorder two", "speak", "speak", ["hau"], 20),
    ("speaker one", "speak", "speak", ["ego"], 4), ("speaker two", "speak", "speak", ["hau"], 4),
    ("mumbler", "speak", "mumble", ["ego"], 2), ("copycat", "speak", "copy", ["ego"], 2),
    *((f"listener {n}", "listen", "listen", ["ego", "hau"], 10_000) for n in range(1, 11)),
    ("guesser", "listen", "guess", ["ego", "hau"], 10_000)]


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
    a = p.parse_args()
    started, failed = time.time(), []

    def check(what: str, ok: bool, detail="") -> None:
        print(f"{'PASS' if ok else 'FAIL'}  {time.time() - started:5.1f}s  {what}" + (f"  ({detail})" if detail != "" else ""), flush=True)
        if not ok:
            failed.append(what)

    def wait(what: str, ready, seconds: float) -> None:
        until = time.time() + seconds
        while time.time() < until:
            for ph in phones.values():
                if ph.error:
                    raise SystemExit(f"FAIL  a scripted phone broke: {ph.error}")
            if any(x.poll() is not None for x in programs.values()):
                raise SystemExit("FAIL  a program stopped by itself")
            if ready():
                return check(what, True)
            time.sleep(0.5)
        check(what, False, "ran out of time")

    folder = Path(tempfile.mkdtemp(prefix="regenesys-local-"))
    # ---- the subnet, with a separate coldkey for everyone
    chain = bt.Subtensor(LOCAL)
    owner, validator = Wallet("owner"), throwaway_wallet(folder / "wallets")
    people = {name: Wallet(name) for name, *_ in CAST}
    price = chain.read("subnet_registration_cost").tao
    pay = [(owner, price + 100), (validator, 1000), *((w, 50) for w in people.values())]
    send(chain, bt.Batch([bt.Transfer(dest_ss58=w.coldkey.ss58_address, amount_tao=x) for w, x in pay]), bank(), 3)
    netuid = send(chain, bt.RegisterSubnet(), owner).data["netuid"]
    host, port, web = my_address(), free_port(my_address()), free_port("127.0.0.1")
    held = bt.Policy(max_spend_tao=500, allowed_netuids=[netuid])

    def join(w: Wallet) -> None:
        mine = bt.Subtensor(LOCAL, policy=held)
        send(mine, bt.BurnedRegister(netuid=netuid, max_burn_tao=40), w, 10)
        if w is not validator:
            send(mine, bt.ServeAxon(netuid=netuid, ip=host, port=port), w, 5)
    ours = bt.Subtensor(LOCAL, policy=held)
    if a.open:
        send(ours, bt.SetHyperparameter(netuid=netuid, name="commit_reveal_weights_enabled", value=False), owner, 15, 0.7)
    send(ours, bt.StartCall(netuid=netuid), owner, 10)
    join(validator)
    send(ours, bt.AddStake(hotkey_ss58=validator.hotkey.ss58_address, netuid=netuid, amount_tao=100, slippage_protection=False), validator, 3)
    with ThreadPoolExecutor(5) as pool:
        list(pool.map(join, people.values()))
    check("a subnet with one validator and everyone's own hotkey", True, f"netuid {netuid}, {len(people)} hotkeys, all ours")

    programs: dict[str, subprocess.Popen] = {}
    phones: dict[str, Phone] = {}
    record = folder / "run"
    env = {**os.environ, "REGENESYS_APP_DATA": str(folder / "app"), "REGENESYS_VALIDATOR_DATA": str(folder / "validator"),
           "NO_PROXY": "*", "no_proxy": "*"}

    def start(name: str, *args: str) -> None:
        with open(folder / f"{name}.log", "a") as log:
            programs[name] = subprocess.Popen([sys.executable, "-m", *args], cwd=ROOT, env=env, stdout=log, stderr=log)

    def start_validator() -> None:
        start("validator", "validator", "run", "--network", "local", "--netuid", str(netuid), "--wallet", "validator",
              "--wallet-path", str(folder / "wallets"), "--benchmark", str(folder / "rates.json"), "--capacity", "10",
              "--epoch", str(a.epoch), "--every", "0.5", "--evidence", str(record))

    try:
        (folder / "rates.json").write_text(json.dumps(RATES))
        station = Station(folder / "app" / "station")
        tokens = {name: station.invite(name, [role], languages, people[name].hotkey.ss58_address)
                  for name, role, _, languages, _ in CAST}
        for name in ("recorder one", "recorder two"):
            subprocess.run([sys.executable, "-m", "validator", "gold", people[name].hotkey.ss58_address], cwd=ROOT, env=env,
                           check=True, stdout=subprocess.DEVNULL)
        start("station", "station", "serve", "--port", str(web), "--netuid", str(netuid), "--miner-host", host, "--miner-port", str(port))
        base = f"http://127.0.0.1:{web}"
        for _ in range(100):
            try:
                httpx.get(base + "/api/state", trust_env=False)
                break
            except httpx.HTTPError:
                time.sleep(0.2)
        start_validator()

        heard: dict = {}
        for n, (name, role, does, _, limit) in enumerate(CAST):
            phones[name] = Phone(base, tokens[name], role, does, limit, n, heard if not name.startswith("recorder") else {})
        early = [k for k in phones if k.startswith(("recorder", "listener", "guesser"))]
        for k in early:
            phones[k].start()
        key = {n: w.hotkey.ss58_address for n, w in people.items()}

        def rows(sql: str) -> list:
            import sqlite3
            con = sqlite3.connect(f"file:{folder / 'validator' / 'validator.sqlite'}?mode=ro", uri=True, timeout=10)
            try:
                return con.execute(sql).fetchall()
            finally:
                con.close()
        wait("every listener was tested on known answers", lambda: len(rows(
            "SELECT listener, asked FROM seats s JOIN clips c ON c.id=s.clip JOIN rounds r ON r.task_id=c.round WHERE "
            "purpose='gold' AND s.state='answered' AND asked=language GROUP BY 1,2 HAVING count(*)>=10")) >= 22, 150)

        for k in phones:
            if k not in early:
                phones[k].start()
        wait("strangers started judging", lambda: rows("SELECT 1 FROM seats WHERE purpose='panel' AND state='answered'"), 60)
        programs["validator"].send_signal(signal.SIGKILL)       # no warning, in the middle of a round
        programs["validator"].wait()
        time.sleep(2)
        start_validator()
        check("the validator was killed mid-round and started again", True)

        want = sum(limit for name, _, _, _, limit in CAST if name in ("speaker one", "speaker two", "mumbler", "copycat"))

        def settled() -> bool:
            done = {c["id"] for e in evidence.read(record) if e["kind"] == "epoch" for c in e["facts"]["clips"]}
            return len(done) >= want
        wait(f"all {want} clips were judged and paid or refused", settled, 180)

        def shown() -> bool:
            last = max(e["epoch"] for e in evidence.read(record) if e["kind"] == "epoch" and e["facts"]["clips"])
            return any(e["kind"] == "seen" and e["epoch"] >= last for e in evidence.read(record))
        wait("the chain shows the weights", shown, 120)
        for ph in phones.values():
            ph.stop.set()
        for x in programs.values():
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
            earned.get(s, 0) > 0 and all(r.startswith("passed") for r in outcome[s]) for s in ("speaker one", "speaker two")), outcome)
        check("mumbling, copying and guessing earned nothing", not {"mumbler", "copycat", "guesser"} & set(earned)
              and set(outcome["mumbler"]) == {"failed"} and set(outcome["copycat"]) == {"duplicate"})
        check("the harder language paid more", earned["speaker one"] > earned["speaker two"],
              f"{earned['speaker one']:.3f} against {earned['speaker two']:.3f}")
        check("every listener who worked was paid", all(earned.get(f"listener {n}", 0) > 0 for n in range(1, 11)))

        print("\nChecking the record, as anyone could:")
        verify.check_run(record, lambda claim, ok, detail="": check(claim, ok, detail))
        if a.save and not failed:
            to = a.save / time.strftime("%Y%m%dT%H%M%SZ-local-simulated", time.gmtime(started))
            shutil.copytree(record, to)
            print(f"\nSaved to {to}")
    finally:
        for ph in phones.values():
            ph.stop.set()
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
