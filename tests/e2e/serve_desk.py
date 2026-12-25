"""Serve the app with things for the owner and an AI team to do. Every voice is a tone, everyone is simulated and named so.

    python tests/e2e/serve_desk.py PORT        the owner's key is 32 times k
"""
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "packages"), str(ROOT / "tests")]
import uvicorn  # noqa: E402
from test_learn import School  # noqa: E402
from test_open import KEY  # noqa: E402

from station.web import make_app  # noqa: E402
from validator.scheduler import Scheduler, new_id  # noqa: E402

w = School(Path(tempfile.mkdtemp(prefix="desk-")))
w.t = time.time()
a, b = w.teacher(language="yor"), w.teacher(language="ibo")
w.heard(a, 54, exam=0), w.heard(a, 21, exam=1, found=4), w.heard(a, 6, status="failed"), w.heard(a, 4, status="waiting"), w.heard(b, 7, "ibo", exam=0)
w.heard(a, 3, status="gold")
bad = w.heard(b, 1, "ibo", status="waiting")[0]
with w.s.db() as con:
    con.execute("INSERT INTO reports VALUES(?,?,?)", (bad, new_id(), w.t))
    con.execute("UPDATE clips SET held=1 WHERE id=?", (bad,))
w.team("Simulated team A", "yor")


class MadeUpSubnet:
    """What station/subnet.py tells the control page. No chain is behind it."""
    me, rounds = "5" + "V" * 47, Scheduler(Path(tempfile.mkdtemp(prefix="desk-subnet-")), None)

    def earned(self, hotkey: str) -> None:
        return None

    def new_place(self) -> str:
        return "5GrwvaEF5zXb26Fz9rcQpDWS57CtERHpNehXCPcNoHGKutQY"

    def status(self) -> dict:
        return {"network": "local", "netuid": 2, "block": 900, "validator": self.me, "people": 3,
                "pay": {"epoch": 4, "at": "2026-12-25T10:14:44Z", "burned": 1.0, "clips": 2, "seen": 4}}

    def for_owner(self) -> dict:
        return {**self.status(), "payer": "5" + "P" * 47, "payer_has": 0.012, "validator_ready": True, "validator_joined": True, "places": 4, "places_ready": 3}


print(a, flush=True)      # the key of a simulated speaker with many recordings
uvicorn.run(make_app(w.station, scheduler=w.s, open_doors=True, owner_key=KEY, trust_as_gold=w.s.trust_as_gold, subnet=MadeUpSubnet(), site=f"http://localhost:{sys.argv[1]}"),
            port=int(sys.argv[1]), access_log=False, log_level="error")
