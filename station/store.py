"""A station looks after people: their invite links, consent, tasks and recordings.

It never learns whether an answer was right. Validators give it tasks and collect results, over signed requests
(station/miner_api.py) or, for the hosted app that has no subnet yet, inside one process.

`validator` is the hotkey of whoever gave a task, and "" inside one process. Each sees only its own.
"""
from __future__ import annotations

import hashlib
import json
import os
import secrets
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

from pydantic import TypeAdapter

from core.config import CONSENT_VERSION, SUBNET_CONSENT_VERSION
from core.protocol import Hotkey, Left, ListenResult, ListenTask, Result, SpeakResult, SpeakTask, Task, new_id

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = """
CREATE TABLE people(id TEXT PRIMARY KEY, link_hash TEXT UNIQUE NOT NULL, label TEXT NOT NULL, roles TEXT NOT NULL,
  languages TEXT NOT NULL, last_seen REAL NOT NULL DEFAULT 0, left_at REAL);
CREATE TABLE consents(person TEXT NOT NULL REFERENCES people(id), version TEXT NOT NULL, public_demo INTEGER NOT NULL,
  research INTEGER NOT NULL, screen TEXT NOT NULL, at REAL NOT NULL);
CREATE TABLE tasks(id TEXT PRIMARY KEY, person TEXT NOT NULL REFERENCES people(id), kind TEXT NOT NULL,
  body TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'open', given_at REAL NOT NULL, expires_at REAL NOT NULL);
CREATE INDEX tasks_open ON tasks(person, kind, status);
CREATE TABLE clips(id TEXT PRIMARY KEY, task_id TEXT UNIQUE NOT NULL REFERENCES tasks(id));
CREATE TABLE redos(task_id TEXT NOT NULL REFERENCES tasks(id), reason TEXT NOT NULL, at REAL NOT NULL);
CREATE TABLE results(n INTEGER PRIMARY KEY AUTOINCREMENT, body TEXT NOT NULL);
"""
ADDED = {"people": {"hotkey": "TEXT"}, "tasks": {"validator": "TEXT NOT NULL DEFAULT ''"},
         "results": {"person": "TEXT", "validator": "TEXT"}}      # a result with no validator is for all of them
INDEXES = """
CREATE UNIQUE INDEX IF NOT EXISTS one_hotkey_each ON people(hotkey) WHERE hotkey IS NOT NULL;
CREATE INDEX IF NOT EXISTS results_for ON results(person, n);
"""
# Somebody with a hotkey is on the subnet, and must have agreed to the words that say their results are published.
AGREED = f"""EXISTS (SELECT 1 FROM consents WHERE person=people.id
  AND (people.hotkey IS NULL OR version='{SUBNET_CONSENT_VERSION}'))"""
MAX_OPEN = 4            # tasks of one kind a validator may have waiting for one person


class NotAllowed(Exception):
    """Message is safe to show to the person."""


def private_folder(folder: Path) -> Path:
    folder = folder.expanduser().resolve()
    if folder == ROOT or ROOT in folder.parents:
        raise SystemExit("Private data must live outside the repo, so voices can't end up in Git.")
    folder.mkdir(parents=True, exist_ok=True)
    os.chmod(folder, 0o700)
    return folder


@contextmanager
def transaction(path: Path):
    con = sqlite3.connect(path, timeout=20, isolation_level=None)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    con.execute("PRAGMA secure_delete=ON")
    try:
        con.execute("BEGIN IMMEDIATE")
        yield con
        con.execute("COMMIT")
    except BaseException:
        if con.in_transaction:
            con.execute("ROLLBACK")
        raise
    finally:
        con.close()


def open_database(path: Path, schema: str) -> None:
    if not path.exists():
        con = sqlite3.connect(path)
        con.execute("PRAGMA journal_mode=WAL")
        con.executescript(schema)
        con.close()


def add_columns(path: Path, added: dict[str, dict[str, str]], more: str = "") -> None:
    """Bring a database made by an older version up to date. Safe to repeat."""
    con = sqlite3.connect(path, timeout=20)
    for table, columns in added.items():
        have = {c[1] for c in con.execute(f"PRAGMA table_info({table})")}
        for name, kind in columns.items():
            if name not in have:
                con.execute(f"ALTER TABLE {table} ADD COLUMN {name} {kind}")
    con.executescript(more)
    con.close()


def link_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class Station:
    def __init__(self, folder: Path, now=time.time):
        self.folder, self.now = private_folder(folder), now
        self.path = self.folder / "station.sqlite"
        for name in ("recorded", "to_hear"):
            (self.folder / name).mkdir(exist_ok=True)
        open_database(self.path, SCHEMA)
        add_columns(self.path, ADDED, INDEXES)

    def db(self):
        return transaction(self.path)

    # ------------------------------------------------------- the owner's side

    def invite(self, label: str, roles: list[str], languages: list[str], hotkey: str | None = None) -> str:
        """Make a personal link key. Only its hash is kept, so a stolen database opens nobody's page.
        `hotkey` is their public address on the subnet. The station never holds its private half."""
        if not roles or set(roles) - {"speak", "listen"} or not languages:
            raise ValueError("Roles are speak and listen, with at least one language.")
        if hotkey is not None:
            TypeAdapter(Hotkey).validate_python(hotkey)
        token = secrets.token_urlsafe(18)
        with self.db() as con:
            if hotkey and con.execute("SELECT 1 FROM people WHERE hotkey=?", (hotkey,)).fetchone():
                raise ValueError("That hotkey already belongs to someone. Each person needs their own.")
            con.execute("INSERT INTO people(id,link_hash,label,roles,languages,hotkey) VALUES(?,?,?,?,?,?)",
                        (new_id(), link_hash(token), label, json.dumps(sorted(set(roles))),
                         json.dumps(sorted(set(languages))), hotkey))
        return token

    def id_of(self, token: str) -> str:
        with self.db() as con:
            return self.person(con, token, agreed=False)["id"]

    # --------------------------------------------------- the validator's side

    def by_hotkey(self, hotkey: str) -> str | None:
        with self.db() as con:
            p = con.execute("SELECT id FROM people WHERE hotkey=?", (hotkey,)).fetchone()
            return p and p["id"]

    def sources(self) -> list[str]:
        """Where results come from. Inside one process it's just here."""
        return [""]

    def roster(self) -> list[dict]:
        """Who has agreed and is still here. No labels."""
        with self.db() as con:
            return [{"person": p["id"], "roles": json.loads(p["roles"]), "languages": json.loads(p["languages"]),
                     "last_seen": p["last_seen"]}
                    for p in con.execute("SELECT * FROM people WHERE left_at IS NULL AND " + AGREED)]

    def give(self, task: Task, sound: bytes | None = None, validator: str = "") -> bool:
        """Repeating a task is safe. False means that person can't take it."""
        if isinstance(task, ListenTask) and (sound is None or hashlib.sha256(sound).hexdigest() != task.audio_sha256):
            raise ValueError("The recording doesn't match its hash.")
        with self.db() as con:
            p = con.execute(f"SELECT * FROM people WHERE id=? AND left_at IS NULL AND {AGREED}", (task.person,)).fetchone()
            role = "listen" if isinstance(task, ListenTask) else "speak"
            if p is None or role not in json.loads(p["roles"]):
                return False
            if old := con.execute("SELECT person, validator FROM tasks WHERE id=?", (task.task_id,)).fetchone():
                return (old["person"], old["validator"]) == (task.person, validator)
            if con.execute("SELECT count(*) FROM tasks WHERE person=? AND kind=? AND validator=? AND status='open' AND "
                           "expires_at>?", (task.person, task.kind, validator, self.now())).fetchone()[0] >= MAX_OPEN:
                return False
            if sound is not None:
                self.to_hear(task.task_id).write_bytes(sound)
            con.execute("INSERT INTO tasks(id,person,kind,body,given_at,expires_at,validator) VALUES(?,?,?,?,?,?,?)",
                        (task.task_id, task.person, task.kind, task.model_dump_json(), self.now(), task.expires_at, validator))
            return True

    def results(self, source: str = "", after: int = 0, limit: int = 50,
                validator: str = "") -> list[tuple[int, SpeakResult | ListenResult | Left]]:
        """`source` is one person, or "" for everyone here."""
        read = TypeAdapter(Result).validate_json
        with self.db() as con:
            return [(r["n"], read(r["body"])) for r in con.execute(
                "SELECT n, body FROM results WHERE n>? AND (?='' OR person=?) AND (validator IS NULL OR validator=?) "
                "ORDER BY n LIMIT ?", (after, source, source, validator, limit))]

    def clip(self, source: str, clip_id: str, validator: str = "") -> bytes | None:
        """None means it's gone, or was never theirs to have."""
        with self.db() as con:
            if not con.execute("SELECT 1 FROM clips c JOIN tasks t ON t.id=c.task_id WHERE c.id=? AND (?='' OR t.person=?) "
                               "AND t.validator=?", (clip_id, source, source, validator)).fetchone():
                return None
        path = self.recorded(clip_id)
        return path.read_bytes() if path.exists() else None

    def cancel(self, person: str, task_id: str, validator: str = "") -> None:
        """A clip was withdrawn or a seat was filled. The listener's copy goes at once."""
        with self.db() as con:
            if con.execute("UPDATE tasks SET status='cancelled' WHERE id=? AND person=? AND validator=? AND status='open'",
                           (task_id, person, validator)).rowcount:
                self.to_hear(task_id).unlink(missing_ok=True)

    # ------------------------------------------------------ the person's side

    def recorded(self, clip_id: str) -> Path:
        return self.folder / "recorded" / f"{clip_id}.flac"

    def to_hear(self, task_id: str) -> Path:
        return self.folder / "to_hear" / f"{task_id}.flac"

    def person(self, con, token: str, agreed: bool = True) -> sqlite3.Row:
        p = con.execute("SELECT * FROM people WHERE link_hash=?", (link_hash(token),)).fetchone()
        if p is None:
            raise NotAllowed("This link isn't valid. Ask for a new one.")
        if agreed:
            if p["left_at"] is not None:
                raise NotAllowed("You deleted your data. Ask for a new link to start again.")
            if not self._agreed(con, p["id"]):
                raise NotAllowed("Please agree to take part first.")
        return p

    @staticmethod
    def _agreed(con, person: str) -> bool:
        return bool(con.execute(f"SELECT 1 FROM people WHERE id=? AND {AGREED}", (person,)).fetchone())

    def agree(self, token: str, public_demo: bool, research: bool, screen: str) -> None:
        with self.db() as con:
            p = self.person(con, token, agreed=False)
            if p["left_at"] is not None:
                raise NotAllowed("You deleted your data. Ask for a new link to start again.")
            con.execute("INSERT INTO consents VALUES(?,?,?,?,?,?)",
                        (p["id"], SUBNET_CONSENT_VERSION if p["hotkey"] else CONSENT_VERSION, public_demo, research, screen, self.now()))
            con.execute("UPDATE people SET last_seen=? WHERE id=?", (self.now(), p["id"]))

    def state(self, token: str) -> dict:
        """What this person can do now. Also how we know they're here."""
        with self.db() as con:
            p, now = self.person(con, token, agreed=False), self.now()
            told = self._agreed(con, p["id"])
            out = {"hotkey": p["hotkey"], "roles": json.loads(p["roles"]), "languages": json.loads(p["languages"]),
                   "step": "left" if p["left_at"] is not None else "work" if told else "consent"}
            if out["step"] != "work":
                return out
            con.execute("UPDATE people SET last_seen=? WHERE id=?", (now, p["id"]))
            for t in con.execute("SELECT id FROM tasks WHERE person=? AND status='open' AND expires_at<=?",
                                 (p["id"], now)).fetchall():
                con.execute("UPDATE tasks SET status='expired' WHERE id=?", (t["id"],))
                self.to_hear(t["id"]).unlink(missing_ok=True)
            done = {k["kind"]: k["n"] for k in con.execute(
                "SELECT kind, count(*) AS n FROM tasks WHERE person=? AND status='done' GROUP BY kind", (p["id"],))}
            for kind in out["roles"]:
                t = con.execute("SELECT body FROM tasks WHERE person=? AND kind=? AND status='open' "
                                "ORDER BY given_at, rowid LIMIT 1", (p["id"], kind)).fetchone()
                out[kind] = {"done": done.get(kind, 0), "task": json.loads(t["body"]) if t else None}
            return out

    def _open(self, con, person: str, task_id: str, kind: str) -> sqlite3.Row:
        t = con.execute("SELECT * FROM tasks WHERE id=? AND person=? AND kind=?", (task_id, person, kind)).fetchone()
        if t is None:
            raise NotAllowed("That one isn't yours.")
        return t

    def _finish(self, con, task_id: str, status: str, result: SpeakResult | ListenResult) -> None:
        con.execute("UPDATE tasks SET status=? WHERE id=?", (status, task_id))
        con.execute("INSERT INTO results(body,person,validator) SELECT ?, person, validator FROM tasks WHERE id=?",
                    (result.model_dump_json(), task_id))

    def speak_task(self, token: str, task_id: str) -> SpeakTask | None:
        """None means it was already answered or ran out of time, so there's nothing to store."""
        with self.db() as con:
            t = self._open(con, self.person(con, token)["id"], task_id, "speak")
            return SpeakTask.model_validate_json(t["body"]) if t["status"] == "open" and t["expires_at"] > self.now() else None

    def save_clip(self, token: str, task_id: str, flac: bytes, sha256: str, duration_ms: int) -> bool:
        with self.db() as con:
            p = self.person(con, token)     # they may have deleted everything while we were decoding
            t = self._open(con, p["id"], task_id, "speak")
            if t["status"] != "open" or t["expires_at"] <= self.now():
                return t["status"] == "done"
            clip = new_id()
            version = con.execute("SELECT version FROM consents WHERE person=? ORDER BY at DESC",
                                  (p["id"],)).fetchone()["version"]
            con.execute("INSERT INTO clips VALUES(?,?)", (clip, task_id))
            self.recorded(clip).write_bytes(flac)
            self._finish(con, task_id, "done", SpeakResult(
                task_id=task_id, status="done", clip_id=clip, audio_sha256=sha256, duration_ms=duration_ms,
                consent_version=version, recorded_at=self.now()))
            return True

    def redo(self, token: str, task_id: str, reason: str) -> None:
        with self.db() as con:
            self._open(con, self.person(con, token)["id"], task_id, "speak")
            con.execute("INSERT INTO redos VALUES(?,?,?)", (task_id, reason, self.now()))

    def skip(self, token: str, task_id: str) -> None:
        with self.db() as con:
            t = self._open(con, self.person(con, token)["id"], task_id, "speak")
            if t["status"] == "open":
                self._finish(con, task_id, "skipped", SpeakResult(task_id=task_id, status="skipped"))

    def sound(self, token: str, task_id: str) -> bytes:
        with self.db() as con:
            t = self._open(con, self.person(con, token)["id"], task_id, "listen")
        path = self.to_hear(task_id)
        if t["status"] != "open" or not path.exists():
            raise NotAllowed("That recording isn't available any more.")
        return path.read_bytes()

    def answer(self, token: str, task_id: str, pick: int | None, language_ok: str, answer_ms: int) -> bool:
        """True if it counted. A repeat after a dropped connection changes nothing. Late answers are ignored."""
        with self.db() as con:
            t = self._open(con, self.person(con, token)["id"], task_id, "listen")
            if t["status"] != "open" or t["expires_at"] <= self.now():
                return t["status"] == "done"
            self._finish(con, task_id, "done", ListenResult(task_id=task_id, pick=pick, language_ok=language_ok,
                                                            answer_ms=answer_ms))
        self.to_hear(task_id).unlink(missing_ok=True)
        return True

    def leave(self, token: str) -> None:
        """One tap. Voices go now, and the validator is told to drop the rest."""
        with self.db() as con:
            p = self.person(con, token, agreed=False)
            if p["left_at"] is not None:
                return
            mine = "SELECT id FROM tasks WHERE person=?"
            files = [self.recorded(c["id"]) for c in con.execute(
                f"SELECT id FROM clips WHERE task_id IN ({mine})", (p["id"],))]
            files += [self.to_hear(t["id"]) for t in con.execute(mine, (p["id"],))]
            told = con.execute("SELECT 1 FROM consents WHERE person=?", (p["id"],)).fetchone()
            con.execute(f"DELETE FROM clips WHERE task_id IN ({mine})", (p["id"],))
            con.execute(f"DELETE FROM redos WHERE task_id IN ({mine})", (p["id"],))
            con.execute("DELETE FROM tasks WHERE person=?", (p["id"],))
            con.execute("DELETE FROM consents WHERE person=?", (p["id"],))
            con.execute("UPDATE people SET left_at=?, label='deleted', last_seen=0 WHERE id=?", (self.now(), p["id"]))
            if told:
                con.execute("INSERT INTO results(body,person) VALUES(?,?)", (Left(person=p["id"]).model_dump_json(), p["id"]))
        for f in files:
            f.unlink(missing_ok=True)
