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
    python -m station serve --open            anyone can start without an invitation
    python -m station reports                 recordings that listeners reported. Nobody hears them until you decide
    python -m station review CLIP keep        or `remove`, which deletes every copy. Add --server for the hosted app
    python -m station team "Team name" --languages yor      lets an AI team learn from speakers who said yes. The name is public
    python -m station teams [--stop "Team name"]            who's in. Add --server to both for the hosted app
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
from station.control import READ_IT, decide  # noqa: E402
from station.learn import Learning  # noqa: E402
from station.store import Station, private_folder  # noqa: E402
from station.web import make_app  # noqa: E402
from validator.scheduler import Scheduler  # noqa: E402


def open_all(open_doors: bool = False) -> tuple[Station, Scheduler]:
    folder = Path(os.environ.get("REGENESYS_APP_DATA", Path.home() / "regenesys-private" / "app"))
    station = Station(folder / "station")
    return station, Scheduler(folder / "validator", station, open_doors=open_doors)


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
    server = uvicorn.Server(uvicorn.Config(app, host=host, port=port, access_log=False, server_header=False, limit_concurrency=128))
    threading.Thread(target=server.run, daemon=True).start()
    return lambda hotkey: earned_by(subnet, hotkey)


TEAM_KEY = "{}: {}\nSend it to this team only. It opens recordings of people's voices, and it can't be shown again."


def show_teams(teams: list[dict], asking: list[dict]) -> None:
    for x in asking:
        print(f"Waiting for your answer: {x['name']}  {' '.join(x['languages'])}  {x['link']}\n    {x['about']}\n    teams --yes {x['id']}  or  --no {x['id']}")
    for x in teams:
        print(f"{x['name']}  {' '.join(x['languages'])}  lessons: {x['lessons']}{'  stopped' if x['stopped'] else ''}")


def on_the_server(p, a) -> None:
    """The same commands, asked of the hosted app."""
    import httpx

    def ask(method: str, path: str, **k):
        r = httpx.request(method, a.base + "/api/owner/" + path, headers={"Authorization": "Bearer " + os.environ["OWNER_KEY"]}, timeout=30, **k)
        if r.status_code != 200:
            p.exit(1, f"The server said {r.status_code}: {r.text[:200]}\n")
        return r
    if a.cmd == "invite":
        body = {k: getattr(a, k) for k in ("label", "speak", "listen", "languages", "gold")} | ({"read_aloud": True} if a.read_aloud else {})
        print(f"{a.label}: {a.base}/app#{ask('POST', 'invite', json=body).json()['key']}\nSend it to this person only. It can't be shown again.")
    elif a.cmd == "team":
        print(TEAM_KEY.format(a.name, ask("POST", "team", json={"name": a.name, "languages": a.languages}).json()["key"]))
    elif a.cmd == "teams":
        if a.stop:
            ask("POST", "team/stop", json={"name": a.stop})
        if a.yes or a.no:
            ask("POST", "team/decide", json={"team": a.yes or a.no, "yes": bool(a.yes)})
        show_teams(**ask("GET", "teams").json())
    elif a.cmd == "review":
        ask("POST", "review", json={"clip": a.clip, "keep": a.then == "keep"})
    else:
        folder = a.save and private_folder(a.save)
        for c in ask("GET", "reports").json()["reports"]:
            if folder:
                (folder / f"{c['clip']}.flac").write_bytes(ask("GET", f"sound/{c['clip']}").content)
            print(f"{c['clip']}  {c['language']}  reports: {c['reports']}")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    i = sub.add_parser("invite")
    i.add_argument("label", help="printed beside the link so you know whose it is. It isn't saved")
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
    v.add_argument("--open", action="store_true", help="let anyone start without an invitation")
    v.add_argument("--network", default="local")
    v.add_argument("--netuid", type=int, help="join a subnet instead of running rounds in this program")
    v.add_argument("--miner-host", default="127.0.0.1", help="the address you published on the chain")
    v.add_argument("--miner-port", type=int, default=8091)
    v.add_argument("--validator", action="append", default=[], metavar="HOTKEY",
                   help="who may ask your people for recordings. Needed with --netuid, and can be repeated")
    r, w = sub.add_parser("reports"), sub.add_parser("review")
    w.add_argument("clip")
    w.add_argument("then", choices=["keep", "remove"])
    g, gs = sub.add_parser("team"), sub.add_parser("teams")
    g.add_argument("name", help="shown to everyone on the public chart")
    g.add_argument("--languages", nargs="+", required=True, choices=sorted(LANGUAGES))
    gs.add_argument("--stop", metavar="NAME", help="its key stops working")
    said = gs.add_mutually_exclusive_group()
    said.add_argument("--yes", metavar="ID", help="let in a team that asked")
    said.add_argument("--no", metavar="ID", help="turn it down")
    for x in (r, w, g, gs):
        x.add_argument("--server", action="store_true", help="on the server at --base. Needs OWNER_KEY")
        x.add_argument("--base", default="http://localhost:8000")
    r.add_argument("--save", type=Path, help="with --server: put the recordings in this folder, outside the repo, so you can hear them")
    sub.add_parser("status")
    sub.add_parser("certificate")
    sub.add_parser("shareable").add_argument("use", choices=["public_demo", "research"])
    a = p.parse_args()
    if a.cmd == "serve" and a.netuid is not None and a.open:
        p.error("--open is for the app by itself. On a subnet everyone needs their own hotkey")
    if a.cmd == "serve" and a.netuid is not None and not a.validator:
        p.error("Name the validators you trust with people's voices: --validator HOTKEY")
    if a.cmd == "invite" and a.gold and (a.listen or not a.speak):
        p.error("--gold is for people who only speak")
    if a.cmd == "invite" and a.gold and a.hotkey:
        p.error("On a subnet the validator decides that: python -m validator gold HOTKEY")
    if getattr(a, "server", False):
        return on_the_server(p, a)
    station, scheduler = open_all(a.cmd == "serve" and a.open)
    if a.cmd == "invite":
        if station.must_be_read_to(a.languages) and not a.read_aloud:
            p.error(READ_IT)
        token = station.invite(a.label, [r for r in ("speak", "listen") if getattr(a, r)], a.languages, a.hotkey)
        if a.gold:
            scheduler.trust_as_gold(station.id_of(token))
        print(f"{a.label}: {a.base}/app#{token}\nSend it to this person only. It can't be shown again.")
    elif a.cmd == "reports":
        for c in scheduler.reported():
            print(f"{c['clip']}  {c['language']}  reports: {c['reports']}  {scheduler.sound(c['clip'])}")
    elif a.cmd == "review":
        decide(station, scheduler, a.clip, a.then == "keep")
    elif a.cmd == "team":
        try:
            print(TEAM_KEY.format(a.name, Learning(station, scheduler).let_in(a.name, a.languages)))
        except ValueError as e:
            p.error(str(e))
    elif a.cmd == "teams":
        learning = Learning(station, scheduler)
        if a.stop:
            learning.stop(a.stop)
        if a.yes or a.no:
            learning.decide(a.yes or a.no, bool(a.yes))
        show_teams(learning.teams(), learning.asking())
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
        uvicorn.run(make_app(station, os.environ.get("PAY_NOTE", ""), a.drafts, earned_by=earned, open_doors=a.open,
                             site=os.environ.get("SITE_URL", f"http://localhost:{a.port}"),
                             scheduler=scheduler if a.netuid is None else None), host=a.host, port=a.port,
                    access_log=False, server_header=False)
        stop.set()


if __name__ == "__main__":
    main()
