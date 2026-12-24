"""Serve the app that anyone can join, for the browser test. Empty at first: nobody here yet, and no known answers."""
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "packages")]
import uvicorn  # noqa: E402

from station.store import Station  # noqa: E402
from station.web import make_app  # noqa: E402
from validator.scheduler import Scheduler  # noqa: E402

folder = Path(tempfile.mkdtemp(prefix="app-open-"))
station = Station(folder / "station")
scheduler = Scheduler(folder / "validator", station, open_doors=True)


def run():
    while True:
        scheduler.tick()
        time.sleep(0.3)


threading.Thread(target=run, daemon=True).start()
uvicorn.run(make_app(station, scheduler=scheduler, open_doors=True, site=f"http://localhost:{sys.argv[1]}"), port=int(sys.argv[1]), access_log=False, log_level="error")
