"""Serve a tiny Gate 1 session for the browser test. Prints the links as JSON. SYNTHETIC beeps only."""
import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
os.environ["REGENESYS_DATA"] = tempfile.mkdtemp(prefix="gate1-e2e-")
from benchmark import gate1  # noqa: E402

gate1.CLIPS = {"ego": 4, "hau": 1}
gate1.setup(4, 1, 3)
with gate1.db() as con:
    people = [dict(p) for p in con.execute("SELECT label, role, token FROM people ORDER BY rowid")]
    op = con.execute("SELECT value FROM settings").fetchone()["value"]
print(json.dumps({"people": people, "op": op}), flush=True)
import uvicorn  # noqa: E402
uvicorn.run(gate1.app, port=int(sys.argv[1]), access_log=False, log_level="error")
