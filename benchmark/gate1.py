"""Gate 1 tool: record, listen, pick, export. One page, nothing more.

    python benchmark/gate1.py setup --eggon-speakers 5 --hausa-speakers 2 --listeners 8
    python benchmark/gate1.py serve [--host 0.0.0.0 --port 8000]
    python benchmark/gate1.py links --base https://your-address
    python benchmark/gate1.py status
    python benchmark/gate1.py drop CLIP_ID --reason "why"
    python benchmark/gate1.py reassign "Eggon speaker 3" "Eggon speaker 1"
    python benchmark/gate1.py export

Voices, links and consent live in REGENESYS_DATA (default ~/regenesys-private/gate1), never in the repo.
"""
from __future__ import annotations

import argparse
import io
import json
import os
import random
import secrets
import sqlite3
import sys
import tempfile
import time
import zipfile
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "packages")]

from fastapi import FastAPI, HTTPException, Request  # noqa: E402
from fastapi.responses import HTMLResponse, JSONResponse, Response  # noqa: E402
from pydantic import BaseModel, ConfigDict, Field  # noqa: E402

from core import audio, scenes  # noqa: E402
from core.limits import Busy, SmallBodies, Uploads  # noqa: E402

CONSENT_VERSION = "1.0"
CLIPS = {"ego": 20, "hau": 10}
NAMES = {"ego": "Eggon", "hau": "Hausa"}
LISTENERS_PER_CLIP = 3
MIN_S, MAX_S = 5, 15
HOLD_S = 15 * 60        # an unanswered listen goes back in the pool after this long
rng = secrets.SystemRandom()

SCHEMA = """
CREATE TABLE people(id TEXT PRIMARY KEY, token TEXT UNIQUE NOT NULL, label TEXT NOT NULL, role TEXT NOT NULL,
  languages TEXT NOT NULL, consent_version TEXT, public_demo INTEGER DEFAULT 0, research INTEGER DEFAULT 0,
  consented_at REAL, withdrawn_at REAL);
CREATE TABLE rounds(id TEXT PRIMARY KEY, language TEXT NOT NULL, scenes TEXT NOT NULL, target INTEGER NOT NULL,
  varied TEXT NOT NULL, speaker TEXT NOT NULL REFERENCES people(id), position INTEGER NOT NULL);
CREATE TABLE clips(id TEXT PRIMARY KEY, round_id TEXT UNIQUE NOT NULL REFERENCES rounds(id), sha256 TEXT NOT NULL,
  duration_ms INTEGER NOT NULL, loudest_dbfs REAL NOT NULL, clipped REAL NOT NULL, consent_version TEXT NOT NULL,
  dropped TEXT);
CREATE TABLE faults(round_id TEXT NOT NULL REFERENCES rounds(id), reason TEXT NOT NULL);
CREATE TABLE listens(id TEXT PRIMARY KEY, clip_id TEXT NOT NULL REFERENCES clips(id),
  person TEXT NOT NULL REFERENCES people(id), picture_order TEXT NOT NULL, assigned_at REAL NOT NULL,
  answered_at REAL, pick INTEGER, language_ok TEXT, answer_ms INTEGER, UNIQUE(clip_id, person));
CREATE TABLE settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""


def data_dir() -> Path:
    return Path(os.environ.get("REGENESYS_DATA", Path.home() / "regenesys-private" / "gate1"))


@contextmanager
def db(write: bool = False, name: str = "gate1.sqlite"):
    con = sqlite3.connect(data_dir() / name, timeout=20, isolation_level=None)
    con.row_factory = sqlite3.Row
    con.executescript("PRAGMA journal_mode=WAL; PRAGMA foreign_keys=ON; PRAGMA secure_delete=ON;")
    try:
        con.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        yield con
        con.execute("COMMIT")
    except BaseException:
        if con.in_transaction:
            con.execute("ROLLBACK")
        raise
    finally:
        con.close()


def clip_path(clip_id: str) -> Path:
    return data_dir() / "clips" / f"{clip_id}.flac"


def sweep() -> None:
    """Remove every recording that shouldn't be there: withdrawn, dropped, or left over from a crash. Dropping is saved first,
    so if the server stops before the file is gone, this finishes the job."""
    if not (data_dir() / "gate1.sqlite").exists():
        return
    with db(write=True) as con:
        keep = {f"{c['id']}.flac" for c in con.execute("SELECT id FROM clips WHERE dropped IS NULL")}
        for f in (data_dir() / "clips").iterdir():
            if f.name not in keep:
                f.unlink()


def setup(eggon_speakers: int, hausa_speakers: int, listeners: int, attributes: dict | None = None) -> None:
    if eggon_speakers < 4:
        raise SystemExit("The protocol needs at least 4 Eggon speakers.")
    if hausa_speakers < 1 or listeners < LISTENERS_PER_CLIP:
        raise SystemExit(f"Need at least 1 Hausa speaker and {LISTENERS_PER_CLIP} listeners.")
    # A hosted copy gets its operator key as a secret setting, so no link is ever printed to a log.
    operator_key = os.environ.get("GATE1_OPERATOR_KEY") or secrets.token_urlsafe(16)
    if len(operator_key) < 20:
        raise SystemExit("GATE1_OPERATOR_KEY must be at least 20 characters.")
    root = data_dir()
    if ROOT == root.resolve() or ROOT in root.resolve().parents:
        raise SystemExit("REGENESYS_DATA must be outside the repo, so voices can't end up in Git.")
    if (root / "gate1.sqlite").exists():
        raise SystemExit(f"{root} already holds a session. Set REGENESYS_DATA to a new folder to start another.")
    (root / "clips").mkdir(parents=True, exist_ok=True)
    os.chmod(root, 0o700)
    # Made under another name, so a crash halfway can't leave a session with people missing.
    for f in root.glob("gate1.new*"):
        f.unlink()
    con = sqlite3.connect(root / "gate1.new")
    con.executescript(SCHEMA)
    con.close()
    with db(write=True, name="gate1.new") as con:
        def person(label, role, languages):
            pid = f"{role[0]}_{secrets.token_hex(4)}"
            con.execute("INSERT INTO people(id,token,label,role,languages) VALUES(?,?,?,?,?)",
                        (pid, secrets.token_urlsafe(16), label, role, json.dumps(languages)))
            return pid

        who = {"ego": [person(f"Eggon speaker {i+1}", "speaker", ["ego"]) for i in range(eggon_speakers)],
               "hau": [person(f"Hausa speaker {i+1}", "speaker", ["hau"]) for i in range(hausa_speakers)]}
        for i in range(listeners):
            person(f"Listener {i+1}", "listener", [])
        for n, (language, r) in enumerate(zip([k for k, v in CLIPS.items() for _ in range(v)],
                                              scenes.make_rounds(sum(CLIPS.values()), attributes=attributes))):
            con.execute("INSERT INTO rounds VALUES(?,?,?,?,?,?,?)",
                        (secrets.token_hex(8), language, json.dumps([vars(s) for s in r.scenes]), r.target,
                         json.dumps(r.varied), who[language][n % len(who[language])], n))
        con.execute("INSERT INTO settings VALUES('operator', ?)", (operator_key,))
    (root / "gate1.new").rename(root / "gate1.sqlite")


# ------------------------------------------------------------------- web app

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
PAGE = Path(__file__).with_name("gate1.html")
uploads = Uploads()
app.add_middleware(SmallBodies, big=lambda path: "/clip/" in path)


@app.exception_handler(Busy)
async def busy(_, e):
    return JSONResponse({"detail": "The server is busy. Please press send again in a minute."}, 429)


@app.middleware("http")
async def headers(request: Request, call_next):
    r = await call_next(request)
    r.headers.update({
        "Cache-Control": "no-store", "Referrer-Policy": "no-referrer", "X-Robots-Tag": "noindex",
        "X-Content-Type-Options": "nosniff", "Permissions-Policy": "microphone=(self)",
        "Content-Security-Policy": "default-src 'self'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
                                   "img-src data:; media-src 'self' blob:; frame-ancestors 'none'"})
    return r


def person_for(con, token: str, consented: bool = True) -> sqlite3.Row:
    p = con.execute("SELECT * FROM people WHERE token=?", (token,)).fetchone()
    if p is None:
        raise HTTPException(404, "This link isn't valid. Ask for a new one.")
    if consented and (p["consented_at"] is None or p["withdrawn_at"] is not None):
        raise HTTPException(403, "Please agree to take part first.")
    return p


class Consent(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    adult: bool
    testing: bool
    public_demo: bool = False
    research: bool = False
    languages: list[str] = Field(default_factory=list, max_length=2)


class Fault(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    round_id: str
    reason: str = Field(pattern="^(noise|interrupted|cut off|phone problem)$")


class Answer(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    listen_id: str
    pick: int | None = Field(ge=0, le=5)
    language_ok: str = Field(pattern="^(yes|mixed|no)$")
    answer_ms: int = Field(ge=0, le=24 * 3600 * 1000)


@app.get("/", response_class=HTMLResponse)
def home():
    return HTMLResponse("<!doctype html><title>Regenesys</title><p>Please open the link you were sent.</p>")


@app.get("/healthz")
def healthz():
    return {"ok": True}


@app.get("/p/{token}", response_class=HTMLResponse)
def participant_page(token: str):
    with db() as con:
        person_for(con, token, consented=False)
    return HTMLResponse(PAGE.read_text())


def next_speak(con, p):
    return con.execute("SELECT * FROM rounds r WHERE speaker=? AND NOT EXISTS "
                       "(SELECT 1 FROM clips c WHERE c.round_id=r.id) ORDER BY position", (p["id"],)).fetchone()


def next_listen(con, p):
    now = time.time()
    held = con.execute("SELECT l.* FROM listens l JOIN clips c ON c.id=l.clip_id WHERE person=? "
                       "AND answered_at IS NULL AND c.dropped IS NULL", (p["id"],)).fetchone()
    if held:
        con.execute("UPDATE listens SET assigned_at=? WHERE id=?", (now, held["id"]))
        return held
    languages = json.loads(p["languages"])
    free = con.execute(
        f"""SELECT c.id, (SELECT count(*) FROM listens l WHERE l.clip_id=c.id
                          AND (l.answered_at IS NOT NULL OR l.assigned_at>?)) AS taken
            FROM clips c JOIN rounds r ON r.id=c.round_id
            WHERE c.dropped IS NULL AND r.speaker<>? AND r.language IN ({','.join('?' * len(languages))})
              AND NOT EXISTS (SELECT 1 FROM listens l WHERE l.clip_id=c.id AND l.person=?)""",
        (now - HOLD_S, p["id"], *languages, p["id"])).fetchall()
    free = [f for f in free if f["taken"] < LISTENERS_PER_CLIP]
    if not free:
        return None
    fewest = min(f["taken"] for f in free)
    clip = rng.choice([f["id"] for f in free if f["taken"] == fewest])
    used = {o["picture_order"] for o in con.execute("SELECT picture_order FROM listens WHERE clip_id=?", (clip,))}
    while (order := json.dumps(rng.sample(range(6), 6))) in used:
        pass
    lid = secrets.token_urlsafe(12)
    con.execute("INSERT INTO listens(id,clip_id,person,picture_order,assigned_at) VALUES(?,?,?,?,?)",
                (lid, clip, p["id"], order, now))
    return con.execute("SELECT * FROM listens WHERE id=?", (lid,)).fetchone()


@app.get("/api/{token}/state")
def state(token: str):
    with db(write=True) as con:
        p = person_for(con, token, consented=False)
        spoken = {k: (data_dir() / f"consent_{k}.mp3").exists() for k in NAMES}
        base = {"role": p["role"], "consent_audio": [k for k, v in spoken.items() if v],
                "min_s": MIN_S, "max_s": MAX_S}
        if p["withdrawn_at"] is not None:
            return {**base, "step": "withdrawn"}
        if p["consented_at"] is None:
            return {**base, "step": "consent", "languages": json.loads(p["languages"])}
        if p["role"] == "speaker":
            total = con.execute("SELECT count(*) FROM rounds WHERE speaker=?", (p["id"],)).fetchone()[0]
            r = next_speak(con, p)
            left = con.execute("SELECT count(*) FROM rounds r WHERE speaker=? AND NOT EXISTS (SELECT 1 FROM clips c "
                               "WHERE c.round_id=r.id)", (p["id"],)).fetchone()[0]
            if r is None:
                return {**base, "step": "done", "done": total}
            return {**base, "step": "speak", "round_id": r["id"], "language": NAMES[r["language"]],
                    "pictures": [scenes.svg(scenes.Scene(**s)) for s in json.loads(r["scenes"])],
                    "target": r["target"], "done": total - left, "total": total}
        done = con.execute("SELECT count(*) FROM listens WHERE person=? AND answered_at IS NOT NULL",
                           (p["id"],)).fetchone()[0]
        l = next_listen(con, p)
        if l is None:
            missing = con.execute("SELECT count(*) FROM rounds r WHERE NOT EXISTS (SELECT 1 FROM clips c "
                                  "WHERE c.round_id=r.id)").fetchone()[0]
            return {**base, "step": "wait" if missing else "done", "done": done}
        r = con.execute("SELECT r.* FROM rounds r JOIN clips c ON c.round_id=r.id WHERE c.id=?",
                        (l["clip_id"],)).fetchone()
        s = json.loads(r["scenes"])
        # Same question for every clip: is it the language this round is meant to be in?
        return {**base, "step": "listen", "listen_id": l["id"], "language": NAMES[r["language"]],
                "pictures": [scenes.svg(scenes.Scene(**s[i])) for i in json.loads(l["picture_order"])], "done": done}


@app.post("/api/{token}/consent")
def consent(token: str, body: Consent):
    if not (body.adult and body.testing):
        raise HTTPException(400, "You need to be 18 or over and agree to the test to take part.")
    if any(x not in NAMES for x in body.languages):
        raise HTTPException(400, "Unknown language.")
    with db(write=True) as con:
        p = person_for(con, token, consented=False)
        if p["withdrawn_at"] is not None:
            raise HTTPException(403, "You deleted your data from this test. Ask for a new link to start again.")
        languages = json.loads(p["languages"]) if p["role"] == "speaker" else sorted(set(body.languages))
        if not languages:
            raise HTTPException(400, "Please tick at least one language you understand well.")
        con.execute("UPDATE people SET consent_version=?, public_demo=?, research=?, languages=?, consented_at=? "
                    "WHERE id=?", (CONSENT_VERSION, body.public_demo, body.research, json.dumps(languages),
                                   time.time(), p["id"]))
    return {"ok": True}


@app.post("/api/{token}/clip/{round_id}")
async def upload(token: str, round_id: str, request: Request):
    await _in_thread(_known, token)     # no valid link, no upload
    with uploads.one(token):
        raw = bytearray()
        async for chunk in request.stream():
            raw += chunk
            if len(raw) > audio.MAX_UPLOAD:
                raise HTTPException(413, "That recording is too big. Please keep it short.")
        return await _in_thread(_store_clip, token, round_id, bytes(raw))


def _known(token: str) -> None:
    with db() as con:
        person_for(con, token)


async def _in_thread(fn, *args):
    from starlette.concurrency import run_in_threadpool
    return await run_in_threadpool(fn, *args)


def _store_clip(token: str, round_id: str, raw: bytes):
    with db() as con:
        p = person_for(con, token)
        r = con.execute("SELECT * FROM rounds WHERE id=? AND speaker=?", (round_id, p["id"])).fetchone()
        if r is None:
            raise HTTPException(404, "That recording doesn't belong to you.")
        if con.execute("SELECT 1 FROM clips WHERE round_id=?", (round_id,)).fetchone():
            return {"ok": True}         # the phone retried after a dropped connection
    try:
        with uploads.decode():
            a = audio.process(raw)
        problem = a.problem(MIN_S, MAX_S)
    except audio.BadAudio as e:
        problem = str(e)
    with db(write=True) as con:
        if problem:
            con.execute("INSERT INTO faults VALUES(?,?)", (round_id, "rejected: " + problem))
            return JSONResponse({"ok": False, "detail": problem}, 422)
        if con.execute("SELECT 1 FROM clips WHERE round_id=?", (round_id,)).fetchone():
            return {"ok": True}
        person_for(con, token)      # consent may have been withdrawn while we decoded
        cid = secrets.token_hex(8)
        con.execute("INSERT INTO clips VALUES(?,?,?,?,?,?,?,NULL)",
                    (cid, round_id, a.sha256, a.duration_ms, a.loudest_dbfs, a.clipped, p["consent_version"]))
        part = clip_path(cid).with_suffix(".part")
        part.write_bytes(a.flac)
        part.rename(clip_path(cid))
    return {"ok": True}


@app.post("/api/{token}/fault")
def fault(token: str, body: Fault):
    with db(write=True) as con:
        p = person_for(con, token)
        if not con.execute("SELECT 1 FROM rounds WHERE id=? AND speaker=?", (body.round_id, p["id"])).fetchone():
            raise HTTPException(404, "That recording doesn't belong to you.")
        con.execute("INSERT INTO faults VALUES(?,?)", (body.round_id, "redone: " + body.reason))
    return {"ok": True}


@app.get("/api/{token}/audio/{listen_id}")
def hear(token: str, listen_id: str):
    with db() as con:
        p = person_for(con, token)
        l = con.execute("SELECT l.clip_id FROM listens l JOIN clips c ON c.id=l.clip_id WHERE l.id=? AND person=? "
                        "AND answered_at IS NULL AND c.dropped IS NULL", (listen_id, p["id"])).fetchone()
    if l is None or not clip_path(l["clip_id"]).exists():
        raise HTTPException(404, "That clip isn't available any more.")
    return Response(clip_path(l["clip_id"]).read_bytes(), media_type="audio/flac")


@app.get("/api/{token}/consent-audio/{language}")
def consent_audio(token: str, language: str):
    with db() as con:
        person_for(con, token, consented=False)
    if language not in NAMES or not (f := data_dir() / f"consent_{language}.mp3").exists():
        raise HTTPException(404, "No spoken version yet.")
    return Response(f.read_bytes(), media_type="audio/mpeg")


@app.post("/api/{token}/answer")
def answer(token: str, body: Answer):
    with db(write=True) as con:
        p = person_for(con, token)
        l = con.execute("SELECT * FROM listens WHERE id=? AND person=?", (body.listen_id, p["id"])).fetchone()
        if l is None:
            raise HTTPException(404, "That clip isn't yours to answer.")
        if l["answered_at"] is None:    # a repeat after a dropped connection changes nothing
            answered = con.execute("SELECT count(*) FROM listens WHERE clip_id=? AND answered_at IS NOT NULL",
                                   (l["clip_id"],)).fetchone()[0]
            if answered >= LISTENERS_PER_CLIP:      # too late: someone else took the place
                con.execute("DELETE FROM listens WHERE id=?", (l["id"],))
            else:
                pick = None if body.pick is None else json.loads(l["picture_order"])[body.pick]
                con.execute("UPDATE listens SET answered_at=?, pick=?, language_ok=?, answer_ms=? WHERE id=?",
                            (time.time(), pick, body.language_ok, body.answer_ms, l["id"]))
    return {"ok": True}


@app.post("/api/{token}/withdraw")
def withdraw(token: str):
    with db(write=True) as con:
        p = person_for(con, token, consented=False)
        for c in con.execute("SELECT c.id FROM clips c JOIN rounds r ON r.id=c.round_id WHERE r.speaker=?",
                             (p["id"],)).fetchall():
            con.execute("UPDATE clips SET dropped='withdrawn by the speaker' WHERE id=?", (c["id"],))
        con.execute("DELETE FROM listens WHERE person=?", (p["id"],))
        con.execute("UPDATE people SET withdrawn_at=? WHERE id=?", (time.time(), p["id"]))
    sweep()
    return {"ok": True}


def progress(con) -> dict:
    out = {}
    for k, want in CLIPS.items():
        one = lambda q: con.execute(q, (k,)).fetchone()[0]  # noqa: E731
        out[NAMES[k]] = {
            "clips": one("SELECT count(*) FROM clips c JOIN rounds r ON r.id=c.round_id WHERE language=? "
                         "AND dropped IS NULL"),
            "clips_wanted": want,
            "dropped": one("SELECT count(*) FROM clips c JOIN rounds r ON r.id=c.round_id WHERE language=? "
                           "AND dropped IS NOT NULL"),
            "listens": one("SELECT count(*) FROM listens l JOIN clips c ON c.id=l.clip_id JOIN rounds r ON "
                           "r.id=c.round_id WHERE language=? AND answered_at IS NOT NULL AND dropped IS NULL"),
        }
        out[NAMES[k]]["listens_wanted"] = (want - out[NAMES[k]]["dropped"]) * LISTENERS_PER_CLIP
    return out


def finished(counts: dict) -> bool:
    return all(v["clips"] + v["dropped"] == v["clips_wanted"] and v["listens"] == v["listens_wanted"]
               for v in counts.values())


def check_operator(con, token: str) -> None:
    real = con.execute("SELECT value FROM settings WHERE key='operator'").fetchone()["value"]
    if not secrets.compare_digest(real.encode(), token.encode()):
        raise HTTPException(404, "Not found")


@app.get("/op/{token}/session.zip")
def session_zip(token: str):
    """The finished session: anonymous votes plus the voices the AI step needs. Locked until every listen is in."""
    with db() as con:
        check_operator(con, token)
        if not finished(progress(con)):
            raise HTTPException(409, "Not finished yet. The download opens when every clip and listen is in.")
        keep = [c["id"] for c in con.execute("SELECT id FROM clips WHERE dropped IS NULL")]
    packed = io.BytesIO()
    with tempfile.TemporaryDirectory() as tmp, zipfile.ZipFile(packed, "w") as z:
        export(Path(tmp))
        for f in sorted(Path(tmp).iterdir()):
            z.write(f, f"export/{f.name}")
        for clip in keep:
            z.write(clip_path(clip), f"clips/{clip}.flac")
    return Response(packed.getvalue(), media_type="application/zip",
                    headers={"Content-Disposition": "attachment; filename=gate1-session.zip"})


@app.get("/op/{token}", response_class=HTMLResponse)
def operator(token: str, request: Request):
    """Links and counts only. It never shows whether anyone is right, so nobody can steer the test."""
    with db() as con:
        check_operator(con, token)
        counts, people = progress(con), con.execute("SELECT * FROM people ORDER BY rowid").fetchall()
        did = {p["id"]: con.execute("SELECT (SELECT count(*) FROM clips c JOIN rounds r ON r.id=c.round_id WHERE "
                                    "speaker=:p) + (SELECT count(*) FROM listens WHERE person=:p AND answered_at "
                                    "IS NOT NULL)", {"p": p["id"]}).fetchone()[0] for p in people}
    base = os.environ.get("GATE1_BASE") or str(request.base_url).rstrip("/")
    if request.headers.get("x-forwarded-proto") == "https":
        base = base.replace("http://", "https://", 1)
    bars = "".join(f"<p><b>{k}</b>: {v['clips']} of {v['clips_wanted']} clips, {v['listens']} of "
                   f"{v['listens_wanted']} listens, {v['dropped']} dropped</p>" for k, v in counts.items())
    rows = "".join(f"<tr><td>{p['label']}<td>{'deleted' if p['withdrawn_at'] else 'joined' if p['consented_at'] else 'not yet'}"
                   f"<td>{did[p['id']]}<td><input readonly value='{base}/p/{p['token']}' onclick='this.select()'>"
                   for p in people)
    return HTMLResponse("<!doctype html><meta name=viewport content='width=device-width'><title>Gate 1</title><style>"
                        "body{font:18px system-ui;margin:20px;max-width:900px}td,th{padding:6px;text-align:left}"
                        "input{width:100%;min-width:220px;font:15px monospace}</style><h1>Gate 1</h1>"
                        f"{bars}<p>One link per person. Refresh to update.</p><table><tr><th>Who<th>Status<th>Done"
                        f"<th>Link{rows}</table>")


# -------------------------------------------------------------------- export

def export(out: Path, partial: bool = False) -> dict:
    """Anonymous rounds, clip hashes and votes. No voices, links, labels or times."""
    with db() as con:
        counts = progress(con)
        complete = finished(counts)
        if not complete and not partial:
            raise SystemExit(f"Not finished yet: {json.dumps(counts)}\nEvery clip counts, so export waits. "
                             "Use --partial only to test the tool.")
        rows = {
            "rounds": [{"round_id": r["id"], "language": r["language"], "scenes": json.loads(r["scenes"]),
                        "target": r["target"], "varied": json.loads(r["varied"])}
                       for r in con.execute("SELECT * FROM rounds ORDER BY position")],
            "clips": [{"clip_id": c["id"], "round_id": c["round_id"], "speaker": c["speaker"],
                       "audio_sha256": c["sha256"], "duration_ms": c["duration_ms"],
                       "loudest_dbfs": round(c["loudest_dbfs"], 1), "consent_version": c["consent_version"],
                       "dropped": c["dropped"]}
                      for c in con.execute("SELECT c.*, r.speaker FROM clips c JOIN rounds r ON r.id=c.round_id "
                                           "ORDER BY r.position")],
            "votes": [{"clip_id": v["clip_id"], "listener": v["person"], "pick": v["pick"],
                       "language_ok": v["language_ok"], "answer_ms": v["answer_ms"],
                       "order": json.loads(v["picture_order"])}
                      for v in con.execute("SELECT l.* FROM listens l JOIN clips c ON c.id=l.clip_id WHERE "
                                           "answered_at IS NOT NULL ORDER BY l.clip_id, l.id")],
            "faults": [dict(f) for f in con.execute("SELECT * FROM faults")],
        }
    out.mkdir(parents=True, exist_ok=True)
    for name, data in rows.items():
        (out / f"{name}.jsonl").write_text("".join(json.dumps(d, sort_keys=True) + "\n" for d in data))
    manifest = {"complete": complete, "counts": counts, "consent_version": CONSENT_VERSION,
                "listeners_per_clip": LISTENERS_PER_CLIP}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1) + "\n")
    return manifest


def drop(clip_id: str, reason: str) -> None:
    with db(write=True) as con:
        if con.execute("UPDATE clips SET dropped=? WHERE id=? AND dropped IS NULL", (reason, clip_id)).rowcount != 1:
            raise SystemExit("No such clip, or it was already dropped.")
    sweep()


def reassign(old: str, new: str) -> int:
    """Move rounds nobody has recorded yet from someone who can't finish to another speaker of the language."""
    with db(write=True) as con:
        a, b = (con.execute("SELECT * FROM people WHERE label=? AND role='speaker'", (x,)).fetchone()
                for x in (old, new))
        if a is None or b is None or a["languages"] != b["languages"] or b["withdrawn_at"] is not None:
            raise SystemExit("Both must be speakers of the same language, and the new one must still be taking part.")
        return con.execute("UPDATE rounds SET speaker=? WHERE speaker=? AND NOT EXISTS (SELECT 1 FROM clips c WHERE "
                           "c.round_id=rounds.id)", (b["id"], a["id"])).rowcount


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("setup")
    s.add_argument("--eggon-speakers", type=int, default=5)
    s.add_argument("--hausa-speakers", type=int, default=2)
    s.add_argument("--listeners", type=int, default=8)
    s.add_argument("--remove", nargs="*", default=[], help="objects or colours the speakers rejected, e.g. hoe white")
    v = sub.add_parser("serve")
    v.add_argument("--host", default="127.0.0.1")
    v.add_argument("--port", type=int, default=int(os.environ.get("PORT", 8000)))
    k = sub.add_parser("links")
    k.add_argument("--base", default="http://localhost:8000")
    sub.add_parser("status")
    d = sub.add_parser("drop")
    d.add_argument("clip_id")
    d.add_argument("--reason", required=True)
    m = sub.add_parser("reassign", help='e.g. reassign "Eggon speaker 3" "Eggon speaker 1"')
    m.add_argument("old")
    m.add_argument("new")
    e = sub.add_parser("export")
    e.add_argument("--partial", action="store_true")
    e.add_argument("--out", type=Path, default=ROOT / "evidence" / "benchmark" / "gate1")
    a = p.parse_args()
    if a.cmd == "setup":
        known = {str(v) for vs in scenes.ATTRIBUTES.values() for v in vs}
        if bad := [x for x in a.remove if x not in known]:
            raise SystemExit(f"Not in the pictures: {', '.join(bad)}. Choose from: {', '.join(sorted(known))}")
        keep = {k: tuple(v for v in vs if str(v) not in a.remove) for k, vs in scenes.ATTRIBUTES.items()}
        setup(a.eggon_speakers, a.hausa_speakers, a.listeners, keep)
        print(f"Ready. Private data is in {data_dir()}. Next: serve, then links.")
    elif a.cmd == "serve":
        import uvicorn
        uvicorn.run(app, host=a.host, port=a.port, access_log=False, server_header=False)  # links stay out of logs
    elif a.cmd == "links":
        with db() as con:
            print("Operator page:", a.base + "/op/" + con.execute(
                "SELECT value FROM settings WHERE key='operator'").fetchone()["value"])
            for r in con.execute("SELECT * FROM people ORDER BY rowid"):
                print(f"{r['label']:18} {a.base}/p/{r['token']}")
    elif a.cmd == "status":
        with db() as con:
            print(json.dumps(progress(con), indent=1))
    elif a.cmd == "drop":
        drop(a.clip_id, a.reason)
    elif a.cmd == "reassign":
        print(f"Moved {reassign(a.old, a.new)} recordings.")
    elif a.cmd == "export":
        print(json.dumps(export(a.out, a.partial), indent=1), f"\nWrote {a.out}")


if __name__ == "__main__":
    main()
