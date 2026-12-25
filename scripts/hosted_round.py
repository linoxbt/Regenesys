"""The hosted server on a private chain, from an empty subnet to votes that became weights. Everyone here is scripted.

    scripts/localnet.sh start
    python scripts/hosted_round.py           hidden weights (commit-reveal), as on testnet
    python scripts/hosted_round.py --open    open weights, for machines that can't reach api.drand.sh

It does what the owner does on testnet: make a subnet, let the server make its own keys, send its wallet some tokens, give its
validator a place and a stake, and invite people from the control page. Nobody taking part has a wallet. There are no language
rates here, as on testnet before the 20-clip test, so every token must be burned.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "packages")]
os.environ["NO_PROXY"] = os.environ["no_proxy"] = "*"

import bittensor as bt  # noqa: E402
import httpx  # noqa: E402

from chain import steps  # noqa: E402
from core import evidence  # noqa: E402
from scripts.chain_check import LOCAL, Wallet, bank, send  # noqa: E402
from scripts.local_round import Phone, free_port, my_address  # noqa: E402

KEY = "local-test-owner-key-" + "x" * 20
EARS, KNOWN = 5, 11


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--open", action="store_true", help="turn commit-reveal off on this local subnet")
    a = p.parse_args()
    began, failed, phones = time.time(), [], []

    def check(what: str, ok: bool, detail="") -> None:
        print(f"{'PASS' if ok else 'FAIL'}  {time.time() - began:5.1f}s  {what}" + (f"  ({detail})" if detail != "" else ""), flush=True)
        failed.extend([] if ok else [what])

    folder, chain, owner = Path(tempfile.mkdtemp(prefix="regenesys-hosted-")), bt.Subtensor(LOCAL), Wallet("owner")
    price = chain.read("subnet_registration_cost").tao
    send(chain, bt.Transfer(dest_ss58=owner.coldkey.ss58_address, amount_tao=price + 1500), bank(), 3)
    netuid = steps.create(chain, owner)
    if a.open:
        send(chain, bt.SetHyperparameter(netuid=netuid, name="commit_reveal_weights_enabled", value=False), owner, 80, 0.7)
    steps.start(chain, owner, netuid)
    host, port, web = my_address(), free_port(my_address()), free_port("127.0.0.1")
    env = {**os.environ, "SITE_URL": f"http://127.0.0.1:{web}", "PORT": str(web), "OPEN": "yes", "OWNER_KEY": KEY, "SUBNET": f"local:{netuid}",
           "SUBNET_ADDRESS": f"{host}:{port}", "MINER_PORT": str(port), "SUBNET_MOST": "60", "VALIDATOR_ARGS": "--epoch 25 --every 0.5 --gold-delay 1",
           "REGENESYS_APP_DATA": str(folder / "app"), "REGENESYS_DATA": str(folder / "gate1")}
    subprocess.run([sys.executable, "benchmark/gate1.py", "setup"], cwd=ROOT, env=env, check=True, stdout=subprocess.DEVNULL)
    log = open(folder / "server.log", "a")
    server = subprocess.Popen([sys.executable, "-m", "station.hosted"], cwd=ROOT, env=env, stdout=log, stderr=log)
    http = httpx.Client(base_url=f"http://127.0.0.1:{web}/api/", headers={"Authorization": "Bearer " + KEY}, timeout=20, trust_env=False)

    def wait(what: str, ready, seconds: float) -> None:
        until = time.time() + seconds
        while time.time() < until:
            if server.poll() is not None:
                raise SystemExit(f"FAIL  the server stopped by itself. See {log.name}")
            if broke := next((p.error for p in phones if p.error), None):
                raise SystemExit(f"FAIL  a scripted phone broke: {broke}")
            try:
                if ready():
                    return check(what, True)
            except httpx.HTTPError:
                pass
            time.sleep(0.5)
        raise SystemExit(f"FAIL  {what}: ran out of time. See {log.name}")

    def subnet() -> dict:
        return http.get("owner/overview").raise_for_status().json()["subnet"]

    def invite(**what) -> str:
        return http.post("owner/invite", json={"languages": ["ego"], "read_aloud": True, "subnet": True, **what}).raise_for_status().json()["key"]

    def entries(kind: str) -> list[dict]:
        record = folder / "app" / "subnet" / "evidence" / f"local-{netuid}"
        return [e for e in evidence.read(record) if e["kind"] == kind] if record.exists() else []
    try:
        wait("the server is up, with keys it made itself", lambda: subnet()["payer"], 60)
        s = subnet()
        send(chain, bt.Transfer(dest_ss58=s["payer"], amount_tao=600), bank(), 3)
        steps.join(chain, owner, netuid, 60, s["validator"])
        steps.stake(chain, owner, netuid, 100, protect=False, hotkey=s["validator"])
        people = [("speak", "speak", KNOWN, invite(speak=True, gold=True)), ("speak", "speak", 2, invite(speak=True)),
                  *(("listen", "listen", 10_000, invite(listen=True)) for _ in range(EARS))]
        alone = httpx.post(f"{http.base_url}join", json={"languages": ["ego"]}, trust_env=False).raise_for_status().json()["key"]
        wait("everyone invited got a place of their own, with no wallet", lambda: subnet()["places_ready"] == len(people), 150)
        wait("the validator may set weights", lambda: subnet()["validator_ready"], 90)
        for n, (role, does, limit, token) in enumerate(people):
            phones.append(Phone(f"http://127.0.0.1:{web}", token, role, does, limit, n, lambda: None))
        for p in phones:
            p.start()
        speaker = httpx.Client(base_url=http.base_url, headers={"Authorization": "Bearer " + people[1][3]}, timeout=20, trust_env=False)
        wait("strangers understood a recording, and its speaker can see it",
             lambda: any(c["status"] == "passed" and c["found"] >= 4 for c in speaker.get("mine").raise_for_status().json()["clips"]), 200)     # refused until they agree
        wait("its votes are in the record", lambda: any(c["outcome"] == "heard" and len(c["panel"]) == 5 for e in entries("epoch") for c in e["facts"]["clips"]), 90)
        n = next(e["epoch"] for e in entries("epoch") if e["facts"]["clips"])
        wait("the chain shows the weights they became", lambda: any(e["epoch"] >= n for e in entries("seen")), 200)
        sent = next(e for e in entries("sent") if e["epoch"] == n)
        burn = next(e for e in entries("epoch") if e["epoch"] == n)["facts"]["burn"]
        check("with no measured rate, every token is burned", [sent["hotkeys"][u] for u, x in sent["uids"].items() if x] == [burn])
        public = httpx.get(f"{http.base_url}subnet", trust_env=False).json()
        check("anyone can look the subnet up, and it names nobody", public["netuid"] == netuid and public["pay"]["burned"] == 1 and "payer" not in public,
              json.dumps(public["pay"]))
        state = httpx.get(f"{http.base_url}state", headers={"Authorization": "Bearer " + alone}, trust_env=False).json()
        check("somebody who joined by themselves stays off the subnet", state["on_subnet"] is False)
    finally:
        for p in phones:
            p.stop.set()
        server.terminate()
        server.wait(20)
    left = subprocess.run(["pgrep", "-f", str(folder)], capture_output=True, text=True).stdout.split()
    check("stopping the server stopped its validator too", not left)
    print(f"\n{'FAILED: ' + '; '.join(failed) if failed else 'All of it worked.'} Everything was simulated. Logs: {folder}")
    return bool(failed)


if __name__ == "__main__":
    raise SystemExit(main())
