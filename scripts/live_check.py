"""Run whole rounds through a live address with SYNTHETIC people and synthetic tones. Nobody here is real.

    OWNER_KEY=... python scripts/live_check.py https://your-site

Only run it while the server's REGENESYS_APP_DATA points at throwaway storage. Simulated clips must never sit beside real ones.
"""
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "packages"), str(ROOT / "tests")]
from core.scoring import MIN_GOLD, PANEL  # noqa: E402
from test_app import synthetic_tune  # noqa: E402

BASE, WAIT_S = sys.argv[1].rstrip("/"), 150
truth: dict[frozenset, str] = {}      # the six pictures of a round -> the one that was described
web = httpx.Client(base_url=BASE, timeout=40, limits=httpx.Limits(max_connections=12))


def ok(fine, what):
    if not fine:
        raise SystemExit("FAILED: " + what)
    print("ok  ", what, flush=True)


def call(key, method, path, **k):
    r = web.request(method, "/api/" + path, headers={"Authorization": "Bearer " + key}, **k)
    r.raise_for_status()
    return r


def join(label, **k):
    key = call(os.environ["OWNER_KEY"], "POST", "owner/invite", json={"label": label, "languages": ["ego"], "read_aloud": True, **k}).json()["key"]
    call(key, "POST", "agree", json={"adult": True, "testing": True})
    return key


def task(key, kind):
    return call(key, "GET", "state").json()[kind]["task"]


def until(get, what):
    end = time.time() + WAIT_S
    while time.time() < end:
        if x := get():
            return x
        time.sleep(0.7)
    raise SystemExit("FAILED: waited too long for " + what)


def speak(key, seed):
    t = until(lambda: task(key, "speak"), "a picture to describe")
    truth[frozenset(t["pictures"])] = t["pictures"][t["target"]]
    call(key, "POST", "clip/" + t["task_id"], content=synthetic_tune(seed))


def listen(key):
    if not (t := task(key, "listen")):
        return False
    heard = call(key, "GET", "sound/" + t["task_id"])
    assert len(heard.content) > 1000 and "target" not in t
    right = truth.get(frozenset(t["pictures"]))
    if right is None:
        return False
    call(key, "POST", "answer", json={"task_id": t["task_id"], "pick": t["pictures"].index(right), "language_ok": "yes", "answer_ms": 5000})
    return True


def main():
    start = time.time()
    recorder = join("synthetic recorder", speak=True, gold=True)
    ears = [join(f"synthetic listener {i}", listen=True) for i in range(PANEL)]
    for i in range(MIN_GOLD + 2):
        speak(recorder, 9000 + i)
    ok(True, f"{MIN_GOLD + 2} synthetic known-answer clips went up")
    counts = [0] * PANEL

    def one(i):
        counts[i] += listen(ears[i])
    speaker, sent = join("synthetic speaker", speak=True), 0
    with ThreadPoolExecutor(PANEL) as pool:
        def round_done():
            list(pool.map(one, range(PANEL)))
            return min(counts) >= MIN_GOLD
        until(round_done, "listeners to earn trust")
        ok(True, f"{PANEL} synthetic listeners each answered {MIN_GOLD} known-answer clips")
        until(lambda: list(pool.map(one, range(PANEL))) and task(speaker, "speak"), "a picture for the speaker")
        speak(speaker, 1)
        sent, before = 1, list(counts)
        until(lambda: list(pool.map(one, range(PANEL))) and task(speaker, "speak") is not None and counts > before, "the panel to hear it")
    ok(sent and counts > before, "the speaker's clip was heard, answered, and the next round followed")
    call(speaker, "POST", "leave")
    ok(call(speaker, "GET", "state").json()["step"] == "left", "delete closed the speaker's link")
    for key in [recorder, *ears]:
        call(key, "POST", "leave")
    print(json.dumps({"kind": "synthetic", "seconds": round(time.time() - start), "answers": sum(counts)}))
    print("PASS")


main()
