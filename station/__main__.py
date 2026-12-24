"""Run the app: the station that phones talk to, and the scheduler that hands out rounds.

    python -m station invite "Amina" --speak --listen --languages ego hau --base https://your-address
    python -m station invite "Recorder" --speak --gold --languages ego      known-answer clips, recorded beside you
    OWNER_KEY=... python -m station invite "Amina" --speak --languages ego --server --base https://your-address
                                              makes the link on the hosted server
    python -m station serve [--host 0.0.0.0 --port 8000]
    python -m station serve --drafts          also shows screens no native speaker has checked. For checking only
    python -m station status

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
from station.web import make_app  # noqa: E402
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
    i.add_argument("--base", default="http://localhost:8000")
    v = sub.add_parser("serve")
    v.add_argument("--host", default="127.0.0.1")
    v.add_argument("--port", type=int, default=int(os.environ.get("PORT", 8000)))
    v.add_argument("--drafts", action="store_true", help="also show unchecked translations. Never with real people")
    sub.add_parser("status")
    a = p.parse_args()
    if a.cmd == "invite" and a.gold and (a.listen or not a.speak):
        p.error("--gold is for people who only speak")
    if a.cmd == "invite" and a.server:
        import httpx
        r = httpx.post(a.base + "/api/owner/invite", headers={"Authorization": "Bearer " + os.environ["OWNER_KEY"]}, timeout=30,
                       json={k: getattr(a, k) for k in ("label", "speak", "listen", "languages", "gold")})
        if r.status_code != 200:
            p.exit(1, f"The server said {r.status_code}: {r.text[:200]}\n")
        print(f"{a.label}: {a.base}/app#{r.json()['key']}\nSend it to this person only. It can't be shown again.")
        return
    station, scheduler = open_all()
    if a.cmd == "invite":
        token = station.invite(a.label, [r for r in ("speak", "listen") if getattr(a, r)], a.languages)
        if a.gold:
            scheduler.trust_as_gold(station.id_of(token))
        print(f"{a.label}: {a.base}/app#{token}\nSend it to this person only. It can't be shown again.")
    elif a.cmd == "status":
        print(json.dumps(scheduler.summary(), indent=1))
    else:
        import uvicorn
        stop = threading.Event()
        threading.Thread(target=keep_ticking, args=(scheduler, stop), daemon=True).start()
        uvicorn.run(make_app(station, os.environ.get("PAY_NOTE", ""), a.drafts), host=a.host, port=a.port, access_log=False,
                    server_header=False)
        stop.set()


if __name__ == "__main__":
    main()
