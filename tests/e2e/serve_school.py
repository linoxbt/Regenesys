"""Serve a school full of simulated pupils, to look at the chart. Every voice is a tone, every team is made up and named so.

    python tests/e2e/serve_school.py PORT
"""
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "packages"), str(ROOT / "tests")]
import uvicorn  # noqa: E402
from test_learn import School, ai  # noqa: E402

from station.web import make_app  # noqa: E402

w, folder = School(Path(tempfile.mkdtemp(prefix="school-"))), Path(tempfile.mkdtemp(prefix="lessons-"))
for language, sizes in {"yor": (12, 30, 60, 90), "ibo": (25,), "hau": ()}.items():
    a = w.teacher(language=language)
    if not sizes:
        w.heard(a, 7, language, exam=0)
        continue
    keys = [w.team(f"Simulated team {n}{'' if language == 'yor' else ' ' + language}", language) for n in ("A", "B")]
    w.heard(a, 20 * len(sizes) + 20, language, exam=1, found=4)
    done = 0
    for n in sizes:
        w.heard(a, n - done, language, exam=0)
        done = n
        school = ai.School(w.web, keys[0], folder / language)
        school.test(language, school.study(language)[0])
    school = ai.School(w.web, keys[1], folder / (language + "-b"))
    school.test(language, ai.Ears())
print("ready", flush=True)
uvicorn.run(make_app(w.station, scheduler=w.s, open_doors=True, site=f"http://localhost:{sys.argv[1]}"), port=int(sys.argv[1]), access_log=False, log_level="error")
