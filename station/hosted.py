"""The server as it runs on Railway: the app's API, the scheduler, and the 20-clip test under /test. It serves no app pages.

    SITE_URL            where the pages live, e.g. https://your-site.vercel.app. Passkeys belong to this address, so people
                        have to make new ones if it changes
    OWNER_KEY           optional, 32 characters or more. Turns on `python -m station invite --server`
    OPEN                optional. "yes" lets anyone start without an invitation
    REGENESYS_APP_DATA  the app's private data        REGENESYS_DATA  the 20-clip test's private data
"""
from __future__ import annotations

import os
import threading

from fastapi import FastAPI
from fastapi.responses import RedirectResponse

from station.__main__ import keep_ticking, keep_tidy, open_all
from station.web import make_app


def hosted(station, scheduler, site: str, owner_key: str = "") -> FastAPI:
    from benchmark import gate1
    site = site.rstrip("/")
    app = make_app(station, os.environ.get("PAY_NOTE", ""), built=None, owner_key=owner_key,
                   trust_as_gold=scheduler.trust_as_gold, scheduler=scheduler, open_doors=scheduler.open_doors, site=site)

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
    stop = threading.Event()
    threading.Thread(target=keep_ticking, args=(scheduler, stop), daemon=True).start()
    threading.Thread(target=keep_tidy, args=(station, stop), daemon=True).start()
    uvicorn.run(hosted(station, scheduler, site, os.environ.get("OWNER_KEY", "")), host="0.0.0.0",
                port=int(os.environ.get("PORT", 8000)), access_log=False, server_header=False)
    stop.set()


if __name__ == "__main__":
    main()
