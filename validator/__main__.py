"""The validator, as its own program.

    python -m validator run --network local --netuid 2 --wallet validator --benchmark rates.json
    python -m validator gold HOTKEY         their clips become known-answer rounds. Sit beside them
    python -m validator retire CLIP         a known-answer clip was wrong. Nobody gets it again, and answers to it stop counting
    python -m validator known               the known-answer clips there are, and how people did on each
    python -m validator status

With --school-port, AI teams can learn from the clips it passed whose speakers said yes, and be tested. Set OWNER_KEY (32
characters or more), then let teams in with `python -m station teams --server --base http://localhost:PORT`. It changes no vote
and no pay. It answers this machine only: put HTTPS in front of it before a team uses it from elsewhere.

It holds one key: the validator's hotkey, to sign requests and weights. Never a coldkey.
Private data lives in REGENESYS_VALIDATOR_DATA (default ~/regenesys-private/validator). Evidence is written beside it
unless you choose --evidence, and goes public only when someone puts it in the repo.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import signal
import subprocess
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "packages")]

from pydantic import TypeAdapter  # noqa: E402

from chain import NETWORKS, connect  # noqa: E402
from chain.metagraph import Watcher, read  # noqa: E402
from core.evidence import Run  # noqa: E402
from core.evidence import read as entries  # noqa: E402
from core.protocol import Hotkey  # noqa: E402
from validator import scheduler as rounds  # noqa: E402
from validator.epochs import Epochs  # noqa: E402
from validator.miners import Miners  # noqa: E402
from validator.run import Validator, setup  # noqa: E402
from validator.scheduler import Scheduler  # noqa: E402


def folder() -> Path:
    return Path(os.environ.get("REGENESYS_VALIDATOR_DATA", Path.home() / "regenesys-private" / "validator"))


def load_benchmark(path: Path | None, network: str) -> tuple[dict, bool]:
    """Language rates come from the measured test. Without one every rate is zero and everything is burned."""
    if path is None:
        return {}, False
    data = json.loads(path.read_text())
    if data.get("simulated") and network != "local":
        raise SystemExit("Made-up language rates can only be used on the local chain.")
    fields = ("native_right", "native_n", "ai_right", "ai_n")
    return {x: {k: int(b[k]) for k in fields} for x, b in data["languages"].items()}, bool(data.get("simulated"))


def code() -> str:
    def git(*a):
        try:
            return subprocess.run(["git", "-C", str(ROOT), *a], capture_output=True, text=True).stdout.strip()
        except FileNotFoundError:       # nor Git itself
            return ""
    built = os.environ.get("RAILWAY_GIT_COMMIT_SHA", "")       # a hosted image has no Git folder to ask
    return (git("rev-parse", "HEAD") or built or "unknown") + (" with local changes" if git("status", "--porcelain") else "")


def serve_school(scheduler: Scheduler, port: int) -> None:
    import uvicorn

    from station.learn import Learning
    from station.school import school_app
    app = school_app(Learning(scheduler, scheduler, scheduler.now), os.environ.get("OWNER_KEY", ""))
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, access_log=False, server_header=False, limit_concurrency=64))
    threading.Thread(target=server.run, daemon=True).start()


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--network", choices=sorted(NETWORKS), default="local")
    r.add_argument("--netuid", type=int, required=True)
    r.add_argument("--wallet", required=True)
    r.add_argument("--hotkey", default="default")
    r.add_argument("--wallet-path", default="~/.bittensor/wallets")
    r.add_argument("--benchmark", type=Path)
    r.add_argument("--capacity", type=float, default=20, help="passed clips at full rate that make a full epoch")
    r.add_argument("--epoch", type=float, default=72 * 60, help="seconds. Testnet's tempo is about 72 minutes")
    r.add_argument("--every", type=float, default=1.5, help="seconds between looks at the stations")
    r.add_argument("--listen", type=float, help="seconds someone has to answer. For tests on the local chain")
    r.add_argument("--gold-delay", type=float, help="most seconds before a known-answer clip arrives. For tests on the local chain")
    r.add_argument("--school-port", type=int, help="let AI teams learn from passed clips, at this port on this machine")
    r.add_argument("--evidence", type=Path, help="this run's folder. The same one after a restart")
    g = sub.add_parser("gold")
    g.add_argument("hotkey")
    sub.add_parser("retire").add_argument("clip")
    sub.add_parser("known")
    sub.add_parser("status")
    a = p.parse_args()

    if a.cmd == "gold":
        Scheduler(folder(), None).trust_as_gold(TypeAdapter(Hotkey).validate_python(a.hotkey))
        return print("Their next clips become known-answer rounds.")
    if a.cmd == "retire":
        return print(f"Taken out, with {Scheduler(folder(), None).retire(a.clip)} answers.")
    if a.cmd == "known":
        return print("\n".join(f"{c['id']}  {c['language']}  {c['right']} of {c['answers']} right" for c in Scheduler(folder(), None).known_clips())
                     or "None yet.")
    if a.cmd == "status":
        return print(json.dumps(Scheduler(folder(), None).summary(), indent=1))

    if a.network != "local" and (a.listen or a.gold_delay is not None):
        p.error("--listen and --gold-delay are only for the local chain")
    rounds.LISTEN_S = a.listen or rounds.LISTEN_S
    rounds.GOLD_DELAY_S = rounds.GOLD_DELAY_S if a.gold_delay is None else a.gold_delay
    import bittensor as bt
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    benchmark, made_up = load_benchmark(a.benchmark, a.network)
    wallet = bt.Wallet(name=a.wallet, hotkey=a.hotkey, path=a.wallet_path)
    chain = connect(a.network, a.netuid)
    subnet = Watcher(lambda: read(chain, a.netuid), every=5 if a.network == "local" else 60)
    scheduler = Scheduler(folder(), Miners(wallet, subnet, public=a.network != "local"), school=bool(a.school_port))
    epochs = Epochs(scheduler, benchmark, a.capacity)
    run = Run(a.evidence) if a.evidence else Run.new(folder() / "evidence")
    if not entries(run.folder):
        run.add("start", **setup(a.network, a.netuid, wallet.hotkey.ss58_address, epochs, a.epoch, code(),
                                 made_up or a.network == "local"))
    validator = Validator(scheduler, epochs, chain, wallet, a.netuid, subnet, run, a.epoch)
    if a.school_port:
        serve_school(scheduler, a.school_port)
    stop = threading.Event()
    for s in (signal.SIGINT, signal.SIGTERM):
        signal.signal(s, lambda *_: stop.set())
    print(f"Validator {wallet.hotkey.ss58_address} on {a.network} subnet {a.netuid}. Evidence: {run.folder}", flush=True)
    while not stop.wait(a.every):
        try:
            validator.step()
        except Exception:           # nothing half-done was saved, so the next step starts clean
            logging.exception("That step failed and will be tried again")


if __name__ == "__main__":
    main()
