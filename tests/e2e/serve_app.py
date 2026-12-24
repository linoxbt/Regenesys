"""Serve the app for the browser test, with SYNTHETIC listeners filling the panels. Nothing here is a real person.

First line printed is JSON with the browser's links. GET /test/clips shows what the scheduler decided.
"""
import json
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "packages"), str(ROOT / "tests")]
import uvicorn  # noqa: E402
from test_app import World  # noqa: E402

from station.web import make_app  # noqa: E402


class Live(World):
    t = property(lambda self: time.time(), lambda self, _: None)


w = Live(Path(tempfile.mkdtemp(prefix="app-e2e-")))
robots = [w.join(f"synthetic {i}", roles=("listen",)) for i in range(5)]
w.qualify(robots, gold=12)
links = {k: w.join(k, roles=r, agree=False) for k, r in
         {"speaker": ("speak",), "listener": ("listen",), "both": ("speak", "listen")}.items()}
links |= {k: w.join(k, roles=r, agree=False) for k, r in {"rough": ("speak",), "other": ("speak",), "closed": ("listen",)}.items()}
links["hausa"] = w.join("hausa", roles=("speak", "listen"), languages=("hau", "ego"), agree=False)
links["languages"] = w.join("languages", roles=("speak", "listen"), languages=("hau", "ego"), agree=False)


def run():
    while True:
        w.s.tick()
        for x in robots:
            w.listen(x)
        time.sleep(0.3)


app = make_app(w.station, drafts=True)


@app.get("/test/clips")
def clips():
    return w.rows("SELECT c.status, r.speaker=? AS theirs FROM clips c JOIN rounds r ON r.task_id=c.round "
                  "WHERE status<>'gold'", w.station.id_of(links["speaker"]))


app.router.routes.insert(0, app.router.routes.pop())
threading.Thread(target=run, daemon=True).start()
print(json.dumps(links), flush=True)
uvicorn.run(app, port=int(sys.argv[1]), access_log=False, log_level="error")
