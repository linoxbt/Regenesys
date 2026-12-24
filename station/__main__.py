"""Run the app: the station that phones talk to, and the scheduler that hands out rounds.

    python -m station invite "Amina" --speak --listen --languages ego hau --base https://your-address
    python -m station invite "Recorder" --speak --gold --languages ego      known-answer clips, recorded beside you
    OWNER_KEY=... python -m station invite "Amina" --speak --languages ego --server --base https://your-address
                                              makes the link on the hosted server
    python -m station serve [--host 0.0.0.0 --port 8000]
    python -m station serve --drafts          also shows screens no native speaker has checked. For checking only
    python -m station serve --netuid 2 --miner-host 10.0.0.5 --miner-port 8091 --validator HOTKEY
                                              the subnet's miner: validators ask over signed requests, and rounds come
                                              from them. Invite people with --hotkey, their address on the subnet
    python -m station certificate             the key each hotkey publishes, so validators can seal what they send
    python -m station status
    python -m station shareable public_demo   recordings whose speakers said yes to the website and video, or `research`

Private data lives in REGENESYS_APP_DATA (default ~/regenesys-private/app), never in the repo.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "packages")]

from core.config import LANGUAGES  # noqa: E402
from station.store import Station  # noqa: E402
from station.web import READ_IT, make_app  # noqa: E402
from validator.scheduler import Scheduler  # noqa: E402


def open_all() -> tuple[Station, Scheduler]:
    folder = Path(os.environ.get("REGENESYS_APP_DATA", Path.home() / "regenesys-private" / "app"))
    station = Station(folder / "station")
    return station, Scheduler(folder / "validator", station)


def keep_ticking(scheduler: Scheduler, stop: threading.Event, every: float = 1.5) -> None:
    while not stop.wait(every):
        try:
            scheduler.tick()
        except Exception:           # one bad tick must not end the session; nothing was saved, so it retries
            logging.exception("The scheduler failed and will try again")


def keep_tidy(station: Station, stop: threading.Event) -> None:
    """Once an hour, finish any deleting that failed."""
    while not stop.wait(3600):
        try:
            station.tidy()
        except Exception:
            logging.exception("Tidying failed and will be tried again")


def station_key(station: Station):
    from chain.seal import StationKey
    return StationKey(station.folder / "station.key")


def join_subnet(station: Station, network: str, netuid: int, host: str, port: int, validators: list[str]):
    """Answer validators on their own port. The rounds then come from them, not from this program.
    Returns how to look up what the chain holds for somebody."""
    import uvicorn

    from chain import connect
    from chain.auth import Nonces
    from chain.metagraph import Watcher, earned_by, read
    from station.miner_api import make_miner_app
    chain = connect(network, netuid)
    subnet = Watcher(lambda: read(chain, netuid), every=5 if network == "local" else 60)
    app = make_miner_app(station, subnet, Nonces(station.folder / "nonces.sqlite"), set(validators), station_key(station))
    server = uvicorn.Server(uvicorn.Config(app, host=host, port=port, access_log=False, server_header=False))
    threading.Thread(target=server.run, daemon=True).start()
    return lambda hotkey: earned_by(subnet, hotkey)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    i = sub.add_parser("invite")
    i.add_argument("label", help="for your eyes only, stored privately")
    i.add_argument("--speak", action="store_true")
    i.add_argument("--listen", action="store_true")
    i.add_argument("--languages", nargs="+", required=True, choices=sorted(LANGUAGES))
    i.add_argument("--gold", action="store_true", help="their clips become known-answer rounds. Sit beside them")
    i.add_argument("--server", action="store_true", help="ask the server at --base to make the link. Needs OWNER_KEY")
    i.add_argument("--read-aloud", action="store_true", help="I'll read them the consent words myself, before they agree")
    i.add_argument("--hotkey", help="their public address on the subnet. Never a private key")
    i.add_argument("--base", default="http://localhost:8000")
    v = sub.add_parser("serve")
    v.add_argument("--host", default="127.0.0.1")
    v.add_argument("--port", type=int, default=int(os.environ.get("PORT", 8000)))
    v.add_argument("--drafts", action="store_true", help="also show unchecked translations. Never with real people")
    v.add_argument("--network", default="local")
    v.add_argument("--netuid", type=int, help="join a subnet instead of running rounds in this program")
    v.add_argument("--miner-host", default="127.0.0.1", help="the address you published on the chain")
    v.add_argument("--miner-port", type=int, default=8091)
    v.add_argument("--validator", action="append", default=[], metavar="HOTKEY",
                   help="who may ask your people for recordings. Needed with --netuid, and can be repeated")
    sub.add_parser("status")
    sub.add_parser("certificate")
    sub.add_parser("shareable").add_argument("use", choices=["public_demo", "research"])
    a = p.parse_args()
    if a.cmd == "serve" and a.netuid is not None and not a.validator:
        p.error("Name the validators you trust with people's voices: --validator HOTKEY")
    if a.cmd == "invite" and a.gold and (a.listen or not a.speak):
        p.error("--gold is for people who only speak")
    if a.cmd == "invite" and a.gold and a.hotkey:
        p.error("On a subnet the validator decides that: python -m validator gold HOTKEY")
    if a.cmd == "invite" and a.server:
        import httpx
        r = httpx.post(a.base + "/api/owner/invite", headers={"Authorization": "Bearer " + os.environ["OWNER_KEY"]}, timeout=30,
                       json={k: getattr(a, k) for k in ("label", "speak", "listen", "languages", "gold", "read_aloud")})
        if r.status_code != 200:
            p.exit(1, f"The server said {r.status_code}: {r.text[:200]}\n")
        print(f"{a.label}: {a.base}/app#{r.json()['key']}\nSend it to this person only. It can't be shown again.")
        return
    station, scheduler = open_all()
    if a.cmd == "invite":
        if station.must_be_read_to(a.languages) and not a.read_aloud:
            p.error(READ_IT)
        token = station.invite(a.label, [r for r in ("speak", "listen") if getattr(a, r)], a.languages, a.hotkey)
        if a.gold:
            scheduler.trust_as_gold(station.id_of(token))
        print(f"{a.label}: {a.base}/app#{token}\nSend it to this person only. It can't be shown again.")
    elif a.cmd == "status":
        print(json.dumps(scheduler.summary() | {"recorded_again_because": station.redo_reasons()}, indent=1))
    elif a.cmd == "certificate":
        print(station_key(station).certificate)
    elif a.cmd == "shareable":
        print("\n".join(f"{c['language']}  {c['file']}" for c in station.shareable(a.use)) or "None yet.")
    else:
        import uvicorn
        stop, earned = threading.Event(), None
        threading.Thread(target=keep_tidy, args=(station, stop), daemon=True).start()
        if a.netuid is None:
            threading.Thread(target=keep_ticking, args=(scheduler, stop), daemon=True).start()
        else:
            earned = join_subnet(station, a.network, a.netuid, a.miner_host, a.miner_port, a.validator)
        uvicorn.run(make_app(station, os.environ.get("PAY_NOTE", ""), a.drafts, earned_by=earned), host=a.host, port=a.port,
                    access_log=False, server_header=False)
        stop.set()


if __name__ == "__main__":
    main()
