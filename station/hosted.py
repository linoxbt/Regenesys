"""The server as it runs on Railway: the app's API, the scheduler, and the 20-clip test under /test. It serves no app pages.

    SITE_URL            where the pages live, e.g. https://your-site.vercel.app. Passkeys belong to this address, so people
                        have to make new ones if it changes
    OWNER_KEY           optional, 32 characters or more. Turns on `python -m station invite --server`
    OPEN                optional. "yes" lets anyone start without an invitation
    SUBNET              optional. Such as "test:123". Puts invited people on the subnet, and runs its validator here: station/subnet.py
    SUBNET_ADDRESS      host:port where validators reach this server's MINER_PORT (8091). On Railway its TCP proxy says it
    SUBNET_MOST         the most test tokens one person's place may cost, 0.02 unless you say    VALIDATOR_ARGS  more for its command
    REGENESYS_APP_DATA  the app's private data        REGENESYS_DATA  the 20-clip test's private data
"""
from __future__ import annotations

import logging
import os
import signal
import sys
import threading

from fastapi import FastAPI
from fastapi.responses import RedirectResponse

from station.__main__ import keep_ticking, keep_tidy, open_all
from station.web import make_app


def on_subnet(station):
    """The server's side of the subnet, or None. A mistake here never stops the app or the 20-clip test."""
    where = os.environ.get("SUBNET", "")
    proxy = f"{os.environ.get('RAILWAY_TCP_PROXY_DOMAIN', '')}:{os.environ.get('RAILWAY_TCP_PROXY_PORT', '')}"
    address = os.environ.get("SUBNET_ADDRESS") or (proxy if len(proxy) > 1 else "")
    if not where or not address:
        return None
    try:
        from station.subnet import Subnet
        network, netuid = where.split(":")
        return Subnet(station, station.folder.parent / "subnet", network, int(netuid), address, int(os.environ.get("MINER_PORT", 8091)),
                      float(os.environ.get("SUBNET_MOST", 0.02)), extra=tuple(os.environ.get("VALIDATOR_ARGS", "").split()))
    except (Exception, SystemExit):
        logging.exception("The subnet side couldn't start. Everything else goes on")
        return None


def hosted(station, scheduler, site: str, owner_key: str = "", subnet=None) -> FastAPI:
    from benchmark import gate1
    site = site.rstrip("/")
    app = make_app(station, os.environ.get("PAY_NOTE", ""), built=None, owner_key=owner_key,
                   trust_as_gold=scheduler.trust_as_gold, scheduler=scheduler, open_doors=scheduler.open_doors, site=site,
                   subnet=subnet)

    @app.get("/")
    def home():
        return RedirectResponse(site + "/")

    # Links made before the pages moved keep working.
    @app.get("/p/{token}")
    @app.get("/test/p/{token}")
    def person(token: str):
        return RedirectResponse(f"{site}/test/p/{token}")

    @app.get("/op/{token}")
    def operator(token: str):
        return RedirectResponse(f"{site}/test/op/{token}")

    gate1.sweep()
    app.mount("/test", gate1.app)
    return app


def main() -> None:
    import uvicorn
    site = os.environ["SITE_URL"]
    os.environ.setdefault("GATE1_BASE", site.rstrip("/") + "/test")
    station, scheduler = open_all(os.environ.get("OPEN", "") == "yes")
    stop, subnet = threading.Event(), on_subnet(station)
    if subnet:
        subnet.start()
    threading.Thread(target=keep_ticking, args=(scheduler, stop), daemon=True).start()
    threading.Thread(target=keep_tidy, args=(station, stop), daemon=True).start()
    signal.signal(signal.SIGTERM, lambda *_: sys.exit())        # so a stopped server takes its validator with it
    try:
        uvicorn.run(hosted(station, scheduler, site, os.environ.get("OWNER_KEY", ""), subnet), host="0.0.0.0",
                    port=int(os.environ.get("PORT", 8000)), access_log=False, server_header=False)
    finally:
        stop.set()
        if subnet:
            subnet.close()


if __name__ == "__main__":
    main()
