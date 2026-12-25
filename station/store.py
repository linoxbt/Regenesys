"""A station looks after people: their invite links, consent, tasks and recordings.

It never learns whether an answer was right. Validators give it tasks and collect results, over signed requests
(station/miner_api.py) or, for the hosted app that has no subnet yet, inside one process.

`validator` is the hotkey of whoever gave a task, and "" inside one process. Each sees only its own.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import secrets
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

from pydantic import TypeAdapter

from core.address import is_address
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
ADDED = {"people": {"hotkey": "TEXT", "joined_at": "REAL",        # joined_at is set for people who started by themselves
                    "wallet": "TEXT"},       # a public address they saved for when pay starts. It puts nobody on the subnet
         "consents": {"learn": "INTEGER NOT NULL DEFAULT 0"},      # may AI learn from their recordings? Nobody was asked before 2.3
         "clips": {"at": "REAL"},
         "tasks": {"validator": "TEXT NOT NULL DEFAULT ''", "played": "INTEGER NOT NULL DEFAULT 0",
                   "chosen": "INTEGER NOT NULL DEFAULT 0", "seconds": "INTEGER"},
         "results": {"person": "TEXT", "validator": "TEXT"}}      # a result with no validator is for all of them
INDEXES = """
CREATE TABLE IF NOT EXISTS to_delete(name TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS passkeys(id TEXT PRIMARY KEY, person TEXT NOT NULL, public_key BLOB NOT NULL, uses INTEGER NOT NULL,
  handle TEXT NOT NULL, at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS keys(hash TEXT PRIMARY KEY, person TEXT NOT NULL, at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS passkeys_of ON passkeys(person);
CREATE INDEX IF NOT EXISTS keys_of ON keys(person);
CREATE UNIQUE INDEX IF NOT EXISTS one_hotkey_each ON people(hotkey) WHERE hotkey IS NOT NULL;
CREATE INDEX IF NOT EXISTS results_for ON results(person, n);
CREATE INDEX IF NOT EXISTS consents_of ON consents(person);
UPDATE people SET label='' WHERE label NOT IN ('', 'deleted');
"""
# Somebody with a hotkey is on the subnet, and must have agreed to the words that say their results are published.
AGREED = f"""EXISTS (SELECT 1 FROM consents WHERE person=people.id
  AND (version='{SUBNET_CONSENT_VERSION}' OR (people.hotkey IS NULL AND version='{CONSENT_VERSION}')))"""
TEACHES = "(SELECT learn FROM consents WHERE person=people.id ORDER BY at DESC, rowid DESC LIMIT 1)=1"     # the latest answer counts
MAX_OPEN = 6            # tasks of one kind a validator may have waiting for one person
JOINED_KEEP_S = 24 * 3600    # someone who opened the app and never agreed is forgotten after this
MAX_REDOS = 50          # kept per round. Past that we've learned what we can
SEEN_EVERY_S = 30       # how often an open page is written down as open


class NotAllowed(Exception):
    """Message is safe to show to the person."""


def flac_seconds(sound: bytes) -> int | None:
    """How long a recording is, from the first block of the file. None if it doesn't say."""
    if len(sound) < 26 or sound[:4] != b"fLaC":
        return None
    n = int.from_bytes(sound[18:26])
    rate, samples = n >> 44, n & (1 << 36) - 1
    return max(1, round(samples / rate)) if rate and samples else None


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


@contextmanager
def reading(path: Path):
    """A look that never holds up anyone who is writing."""
    con = sqlite3.connect(path, timeout=20, isolation_level=None)
    con.row_factory = sqlite3.Row
    try:
        con.execute("PRAGMA query_only=ON")
        con.execute("BEGIN")
        yield con
    finally:
        con.close()


def open_database(path: Path, schema: str) -> None:
    """Made under another name first, so a crash halfway never leaves a database with tables missing."""
    if path.exists():
        return
    new = path.with_suffix(".new")
    for left in (new, *path.parent.glob(new.name + "-*")):
        left.unlink(missing_ok=True)
    con = sqlite3.connect(new)
    con.execute("PRAGMA journal_mode=WAL")
    con.executescript(schema)
    con.close()
    new.rename(path)


def write_file(path: Path, data: bytes) -> None:
    """All of it or none of it, even if the power goes."""
    part = path.with_suffix(".part")
    with open(part, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    part.rename(path)


class Bin:
    """Voices that must go. The name is saved in the same step that says so, and is crossed off only once the file is
    gone, so a crash or a full disk in between can't leave a recording behind."""
    def __init__(self, database: Path, root: Path):
        self.database, self.root = database, root

    def add(self, con, path: Path) -> None:
        con.execute("INSERT OR IGNORE INTO to_delete VALUES(?)", (str(path.relative_to(self.root)),))

    def empty(self) -> None:
        with reading(self.database) as con:
            names = [r["name"] for r in con.execute("SELECT name FROM to_delete")]
        gone = []
        for name in names:
            try:
                (self.root / name).unlink(missing_ok=True)
                gone.append((name,))
            except OSError:
                logging.exception("A recording couldn't be deleted yet and will be tried again")
        if gone:
            with transaction(self.database) as con:
                con.executemany("DELETE FROM to_delete WHERE name=?", gone)

    def sweep(self, folder: str, keep: set[str]) -> None:
        """A file that no row knows about is left over from a crash. Call this with the database locked."""
        for f in (self.root / folder).iterdir():
            if f.name not in keep:
                f.unlink()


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
        self.bin = Bin(self.path, self.folder)
        with self.db() as con:
            # Results are numbered from the time this database was made. A validator remembers the last number it read, so a
            # station rebuilt from nothing has to start above it, or its first results would be taken for old ones.
            if not con.execute("SELECT 1 FROM sqlite_sequence WHERE name='results'").fetchone():
                con.execute("INSERT INTO sqlite_sequence VALUES('results',?)", (int(now() * 1000),))
        self.tidy()

    def db(self):
        return transaction(self.path)

    def look(self):
        return reading(self.path)

    def tidy(self) -> None:
        """Finish any deleting that failed, and remove files no row knows about. Nothing can be written meanwhile."""
        self.bin.empty()
        with self.db() as con:
            for t in con.execute("SELECT id FROM tasks WHERE status='open' AND expires_at<=?", (self.now(),)).fetchall():
                con.execute("UPDATE tasks SET status='expired' WHERE id=?", (t["id"],))     # a voice nobody came back to hear
            con.execute("DELETE FROM people WHERE joined_at<? AND NOT EXISTS (SELECT 1 FROM consents WHERE person=people.id) "
                        "AND left_at IS NULL", (self.now() - JOINED_KEEP_S,))
            clips = {f"{c['id']}.flac" for c in con.execute("SELECT id FROM clips")}
            sounds = {f"{t['id']}.flac" for t in con.execute("SELECT id FROM tasks WHERE kind='listen' AND status='open'")}
            self.bin.sweep("recorded", clips)
            self.bin.sweep("to_hear", sounds)

    # ------------------------------------------------------- the owner's side

    def invite(self, label: str, roles: list[str], languages: list[str], hotkey: str | None = None) -> str:
        """Make a personal link key. Only its hash is kept, so a stolen database opens nobody's page. `label` is for whoever
        is inviting. It isn't kept, because it's usually a name, and we say names aren't beside voices.
        `hotkey` is their public address on the subnet. The station never holds its private half."""
        if not roles or set(roles) - {"speak", "listen"} or not languages:
            raise ValueError("Roles are speak and listen, with at least one language.")
        if hotkey is not None:
            TypeAdapter(Hotkey).validate_python(hotkey)
        token = secrets.token_urlsafe(18)
        with self.db() as con:
            old = hotkey and con.execute("SELECT * FROM people WHERE hotkey=?", (hotkey,)).fetchone()
            if old and old["left_at"] is None:
                raise ValueError("That hotkey already belongs to someone. Each person needs their own.")
            if old:         # they deleted everything and are back. Same place in line, so validators hear both in order
                con.execute("UPDATE people SET link_hash=?, label=?, roles=?, languages=?, left_at=NULL WHERE id=?",
                            (link_hash(token), "", json.dumps(sorted(set(roles))), json.dumps(sorted(set(languages))), old["id"]))
                return token
            con.execute("INSERT INTO people(id,link_hash,label,roles,languages,hotkey) VALUES(?,?,?,?,?,?)",
                        (new_id(), link_hash(token), "", json.dumps(sorted(set(roles))),
                         json.dumps(sorted(set(languages))), hotkey))
        return token

    def join(self, languages: list[str]) -> str:
        """Someone starting by themselves, with no invitation. They can speak and listen."""
        if not languages:
            raise ValueError("At least one language.")
        token = secrets.token_urlsafe(18)
        with self.db() as con:
            con.execute("INSERT INTO people(id,link_hash,label,roles,languages,joined_at) VALUES(?,?,'',?,?,?)",
                        (new_id(), link_hash(token), '["listen", "speak"]', json.dumps(sorted(set(languages))), self.now()))
        return token

    def set_languages(self, token: str, languages: list[str]) -> None:
        with self.db() as con:
            p = self.person(con, token)
            con.execute("UPDATE people SET languages=? WHERE id=?", (json.dumps(sorted(set(languages))), p["id"]))
            for t in con.execute("SELECT id, body FROM tasks WHERE person=? AND kind='speak' AND status='open'", (p["id"],)).fetchall():
                if json.loads(t["body"])["language"] not in languages:
                    self._finish(con, t["id"], "skipped", SpeakResult(task_id=t["id"], status="skipped"))

    def choose(self, token: str, public_demo: bool, research: bool, learn: bool | None = None) -> None:
        """Change the answers about sharing. An older page doesn't ask about `learn`, so None leaves that one alone. What they agreed to, and in which words, stays as it was."""
        with self.db() as con:
            p = self.person(con, token)
            now = con.execute("SELECT * FROM consents WHERE person=? ORDER BY at DESC, rowid DESC", (p["id"],)).fetchone()
            learn = bool(now["learn"] if learn is None else learn)
            if (now["public_demo"], now["research"], now["learn"]) != (public_demo, research, learn):
                self._say(con, p["id"], now["version"], public_demo, research, now["screen"], learn)

    def _say(self, con, person: str, version: str, public_demo: bool, research: bool, screen: str, learn: bool) -> None:
        con.execute("INSERT INTO consents(person,version,public_demo,research,screen,learn,at) VALUES(?,?,?,?,?,?,?)",
                    (person, version, public_demo, research, screen, learn, self.now()))

    def set_wallet(self, token: str, address: str | None) -> None:
        """A public address, for when pay starts. Theirs to change or take back."""
        if address is not None and not is_address(address):
            raise NotAllowed("That isn't a Bittensor address. It starts with 5 and has about 48 letters and numbers.")
        with self.db() as con:
            con.execute("UPDATE people SET wallet=? WHERE id=?", (address, self.person(con, token)["id"]))

    def counts(self) -> dict:
        """For the owner: how many people there are. Nobody can be told apart."""
        everyone, languages = self.roster(), {}
        for p in everyone:
            for x in p["languages"]:
                languages[x] = languages.get(x, 0) + 1
        return {"people": len(everyone), "today": sum(p["last_seen"] > self.now() - 86400 for p in everyone), "languages": languages}

    def teachers(self) -> set[str]:
        """People whose latest answer lets AI learn from their recordings. On the subnet the validator asks for this too: see roster."""
        with self.look() as con:
            return {p["id"] for p in con.execute(
                f"SELECT id FROM people WHERE left_at IS NULL AND {AGREED} AND {TEACHES}")}

    def mine(self, token: str, limit: int = 100) -> list[dict]:
        """This person's own recordings, newest first."""
        with self.look() as con:
            p = self.person(con, token)
            return [{"clip": r["id"], "at": r["at"], "task": json.loads(r["body"])} for r in con.execute(
                "SELECT c.id, c.at, t.body FROM clips c JOIN tasks t ON t.id=c.task_id WHERE t.person=? ORDER BY c.rowid DESC LIMIT ?",
                (p["id"], limit))]

    def my_sound(self, token: str, clip: str) -> bytes:
        with self.look() as con:
            p = self.person(con, token)
            if not con.execute("SELECT 1 FROM clips c JOIN tasks t ON t.id=c.task_id WHERE c.id=? AND t.person=?", (clip, p["id"])).fetchone():
                raise NotAllowed("That one isn't yours.")
        return self.recorded(clip).read_bytes()

    def remove(self, clip: str) -> None:
        """The owner took a recording down."""
        with self.db() as con:
            con.execute("DELETE FROM clips WHERE id=?", (clip,))
            self.bin.add(con, self.recorded(clip))
        self.bin.empty()

    def spoken(self, name: str, language: str) -> Path:
        """Words read aloud by a real speaker: consent, speak or listen."""
        return self.folder / "spoken" / f"{name}_{language}.mp3"

    def must_be_read_to(self, languages: list[str]) -> bool:
        """True if this person can't hear what they're agreeing to in any language they speak. Someone has to read it to them."""
        return not any(self.spoken("consent", x).exists() for x in languages)

    def shareable(self, use: str) -> list[dict]:
        """Recordings whose speaker said yes to more than this test. `use` is public_demo or research. The latest answer counts."""
        if use not in ("public_demo", "research"):
            raise ValueError(use)
        with self.look() as con:
            return [{"file": str(self.recorded(r["id"])), "language": json.loads(r["body"])["language"]} for r in con.execute(
                f"SELECT c.id, t.body FROM clips c JOIN tasks t ON t.id=c.task_id WHERE (SELECT {use} FROM consents WHERE "
                "person=t.person ORDER BY at DESC, rowid DESC LIMIT 1)=1 ORDER BY c.rowid")]

    def redo_reasons(self) -> dict[str, int]:
        with self.look() as con:
            return {r["reason"]: r["n"] for r in con.execute("SELECT reason, count(*) AS n FROM redos GROUP BY reason ORDER BY n DESC")}

    def id_of(self, token: str) -> str:
        with self.look() as con:
            return self.person(con, token, agreed=False)["id"]

    def on_subnet(self, token: str) -> str | None:
        """Their hotkey, if they have a place there."""
        with self.look() as con:
            return self.person(con, token, agreed=False)["hotkey"]

    def listen_task(self, token: str, task_id: str) -> str:
        """The same name back, once we know it's theirs."""
        with self.look() as con:
            return self._open(con, self.person(con, token)["id"], task_id, "listen")["id"]

    # --------------------------------------------------- the validator's side

    def by_hotkey(self, hotkey: str) -> str | None:
        with self.look() as con:
            p = con.execute("SELECT id FROM people WHERE hotkey=?", (hotkey,)).fetchone()
            return p and p["id"]

    def sources(self) -> list[str]:
        """Where results come from. Inside one process it's just here."""
        return [""]

    def roster(self) -> list[dict]:
        """Who has agreed and is still here. No labels."""
        with self.look() as con:
            return [{"person": p["id"], "roles": json.loads(p["roles"]), "languages": json.loads(p["languages"]),
                     "last_seen": p["last_seen"], "joined": p["joined_at"] is not None, "learn": bool(p["teaches"]),
                     "on_subnet": p["hotkey"] is not None}
                    for p in con.execute(f"SELECT *, {TEACHES} AS teaches FROM people WHERE left_at IS NULL AND {AGREED}")]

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
                write_file(self.to_hear(task.task_id), sound)
            con.execute("INSERT INTO tasks(id,person,kind,body,given_at,expires_at,validator,seconds) VALUES(?,?,?,?,?,?,?,?)",
                        (task.task_id, task.person, task.kind, task.model_dump_json(), self.now(), task.expires_at, validator,
                         sound and flac_seconds(sound)))
            return True

    def results(self, source: str = "", after: int = 0, limit: int = 50,
                validator: str = "") -> list[tuple[int, SpeakResult | ListenResult | Left]]:
        """`source` is one person, or "" for everyone here."""
        read = TypeAdapter(Result).validate_json
        with self.look() as con:
            return [(r["n"], read(r["body"])) for r in con.execute(
                "SELECT n, body FROM results WHERE n>? AND (?='' OR person=?) AND (validator IS NULL OR validator=?) "
                "ORDER BY n LIMIT ?", (after, source, source, validator, limit))]

    def clip(self, source: str, clip_id: str, validator: str = "") -> bytes | None:
        """None means it's gone, or was never theirs to have."""
        with self.look() as con:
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
                self.bin.add(con, self.to_hear(task_id))
        self.bin.empty()

    # ------------------------------------------------------ the person's side

    def recorded(self, clip_id: str) -> Path:
        return self.folder / "recorded" / f"{clip_id}.flac"

    def to_hear(self, task_id: str) -> Path:
        return self.folder / "to_hear" / f"{task_id}.flac"

    def person(self, con, token: str, agreed: bool = True) -> sqlite3.Row:
        h = link_hash(token)            # their link, or the key a phone got when they signed in
        p = con.execute("SELECT * FROM people WHERE link_hash=? OR id=(SELECT person FROM keys WHERE hash=?)", (h, h)).fetchone()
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

    def agree(self, token: str, public_demo: bool, research: bool, screen: str, learn: bool = False) -> None:
        with self.db() as con:
            p = self.person(con, token, agreed=False)
            if p["left_at"] is not None:
                raise NotAllowed("You deleted your data. Ask for a new link to start again.")
            said = SUBNET_CONSENT_VERSION if p["hotkey"] else CONSENT_VERSION, public_demo, research, screen, learn
            last = con.execute("SELECT version, public_demo, research, screen, learn FROM consents WHERE person=? ORDER BY at DESC, rowid DESC",
                               (p["id"],)).fetchone()
            if last is None or tuple(last) != said:         # saying the same again changes nothing, however often
                self._say(con, p["id"], *said)
            con.execute("UPDATE people SET last_seen=? WHERE id=?", (self.now(), p["id"]))

    def state(self, token: str) -> dict:
        """What this person can do now. Also how we know they're here."""
        with self.look() as con:        # most looks change nothing, and a bad link never gets to hold up the others
            p, now = self.person(con, token, agreed=False), self.now()
            late = con.execute("SELECT 1 FROM tasks WHERE person=? AND status='open' AND expires_at<=?", (p["id"], now)).fetchone()
            work = p["left_at"] is None and self._agreed(con, p["id"])
        if work and (late or p["last_seen"] < now - SEEN_EVERY_S):
            with self.db() as con:
                con.execute("UPDATE people SET last_seen=? WHERE id=? AND left_at IS NULL", (now, p["id"]))
                for t in con.execute("SELECT id FROM tasks WHERE person=? AND status='open' AND expires_at<=?", (p["id"], now)).fetchall():
                    con.execute("UPDATE tasks SET status='expired' WHERE id=?", (t["id"],))
                    self.bin.add(con, self.to_hear(t["id"]))
            self.bin.empty()
        with self.look() as con:
            p = self.person(con, token, agreed=False)
            told = self._agreed(con, p["id"])
            out = {"hotkey": p["hotkey"], "roles": json.loads(p["roles"]), "languages": json.loads(p["languages"]),
                   "step": "left" if p["left_at"] is not None else "work" if told else "consent",
                   "joined": p["joined_at"] is not None}
            if out["step"] != "work":
                return out
            said = con.execute("SELECT * FROM consents WHERE person=? ORDER BY at DESC, rowid DESC", (p["id"],)).fetchone()
            out["choices"] = {k: bool(said[k]) for k in ("public_demo", "research", "learn")}
            out["wallet"] = p["wallet"]
            out["signed"] = bool(con.execute("SELECT 1 FROM passkeys WHERE person=?", (p["id"],)).fetchone())
            done = {k["kind"]: k["n"] for k in con.execute(
                "SELECT kind, count(*) AS n FROM tasks WHERE person=? AND status='done' GROUP BY kind", (p["id"],))}
            for kind in out["roles"]:
                open_ = con.execute("SELECT * FROM tasks WHERE person=? AND kind=? AND status='open' AND expires_at>? AND "
                                    "(kind='listen' OR json_extract(body,'$.language') IN (SELECT value FROM json_each(?))) "
                                    "ORDER BY chosen DESC, given_at, rowid", (p["id"], kind, now, p["languages"])).fetchall()
                out[kind] = {"done": done.get(kind, 0), "task": json.loads(open_[0]["body"]) if open_ else None}
                if kind == "listen":        # they pick any of these. All it says is the language and the length
                    out[kind] |= {"chosen": bool(open_ and open_[0]["chosen"]), "list": [
                        {"task_id": t["id"], "language": json.loads(t["body"])["language"], "seconds": t["seconds"]} for t in open_]}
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
        with self.look() as con:
            t = self._open(con, self.person(con, token)["id"], task_id, "speak")
            return SpeakTask.model_validate_json(t["body"]) if t["status"] == "open" and t["expires_at"] > self.now() else None

    def has_clip(self, token: str, task_id: str) -> bool:
        with self.look() as con:
            return self._open(con, self.person(con, token)["id"], task_id, "speak")["status"] == "done"

    def save_clip(self, token: str, task_id: str, flac: bytes, sha256: str, duration_ms: int) -> bool:
        with self.db() as con:
            p = self.person(con, token)     # they may have deleted everything while we were decoding
            t = self._open(con, p["id"], task_id, "speak")
            if t["status"] != "open" or t["expires_at"] <= self.now():
                return t["status"] == "done"
            clip = new_id()
            version = con.execute("SELECT version FROM consents WHERE person=? ORDER BY at DESC, rowid DESC",
                                  (p["id"],)).fetchone()["version"]
            con.execute("INSERT INTO clips(id,task_id,at) VALUES(?,?,?)", (clip, task_id, self.now()))
            write_file(self.recorded(clip), flac)
            self._finish(con, task_id, "done", SpeakResult(
                task_id=task_id, status="done", clip_id=clip, audio_sha256=sha256, duration_ms=duration_ms,
                consent_version=version, recorded_at=self.now()))
            return True

    def redo(self, token: str, task_id: str, reason: str) -> None:
        with self.db() as con:
            self._open(con, self.person(con, token)["id"], task_id, "speak")
            con.execute("INSERT INTO redos SELECT ?,?,? WHERE (SELECT count(*) FROM redos WHERE task_id=?)<?",
                        (task_id, reason, self.now(), task_id, MAX_REDOS))

    def skip(self, token: str, task_id: str) -> None:
        with self.db() as con:
            t = self._open(con, self.person(con, token)["id"], task_id, "speak")
            if t["status"] == "open":
                self._finish(con, task_id, "skipped", SpeakResult(task_id=task_id, status="skipped"))

    def pick(self, token: str, task_id: str) -> None:
        """Take one from their list. Then it's the only one until it's answered or its time is up. Leaving the hard ones unanswered
        would make somebody look like a better listener than they are."""
        with self.db() as con:
            t = self._open(con, self.person(con, token)["id"], task_id, "listen")
            if t["status"] != "open" or t["expires_at"] <= self.now():
                raise NotAllowed("That recording isn't available any more.")
            if con.execute("SELECT 1 FROM tasks WHERE person=? AND kind='listen' AND status='open' AND chosen=1 AND id<>? AND expires_at>?",
                           (t["person"], task_id, self.now())).fetchone():
                raise NotAllowed("Finish the one you started first.")
            con.execute("UPDATE tasks SET chosen=1 WHERE id=?", (task_id,))

    def sound(self, token: str, task_id: str) -> bytes:
        self.pick(token, task_id)
        with self.look() as con:
            t = self._open(con, self.person(con, token)["id"], task_id, "listen")
        path = self.to_hear(task_id)
        if t["status"] == "open" and not path.exists():
            with self.db() as con:      # lost, for example after a restored backup. Offering it again would go round for ever
                con.execute("UPDATE tasks SET status='expired' WHERE id=? AND status='open'", (task_id,))
        if t["status"] != "open" or not path.exists():
            raise NotAllowed("That recording isn't available any more.")
        if not t["played"]:
            with self.db() as con:
                con.execute("UPDATE tasks SET played=1 WHERE id=?", (task_id,))
        return path.read_bytes()

    def answer(self, token: str, task_id: str, pick: int | None, language_ok: str, answer_ms: int) -> bool:
        """True if it counted. A repeat after a dropped connection changes nothing. Late answers are ignored."""
        with self.db() as con:
            t = self._open(con, self.person(con, token)["id"], task_id, "listen")
            if t["status"] != "open" or t["expires_at"] <= self.now():
                return t["status"] == "done"
            if not t["played"]:
                raise NotAllowed("Play the recording first.")
            self._finish(con, task_id, "done", ListenResult(task_id=task_id, pick=pick, language_ok=language_ok,
                                                            answer_ms=answer_ms))
            self.bin.add(con, self.to_hear(task_id))
        self.bin.empty()
        return True

    def leave(self, token: str) -> None:
        """One tap. Voices go now, and the validator is told to drop the rest."""
        with self.db() as con:
            p = self.person(con, token, agreed=False)
            if p["left_at"] is None:
                self._leave(con, p, link_hash(token))
        self.bin.empty()            # also on a second press, for anything the first one couldn't remove

    def _leave(self, con, p, keep: str) -> None:
        """`keep` is the key they pressed it with. It opens nothing any more, but it lets this phone say that it's done."""
        mine = "SELECT id FROM tasks WHERE person=?"
        files = [self.recorded(c["id"]) for c in con.execute(
            f"SELECT id FROM clips WHERE task_id IN ({mine})", (p["id"],))]
        files += [self.to_hear(t["id"]) for t in con.execute(mine, (p["id"],))]
        told = con.execute("SELECT 1 FROM consents WHERE person=?", (p["id"],)).fetchone()
        con.execute(f"DELETE FROM clips WHERE task_id IN ({mine})", (p["id"],))
        con.execute(f"DELETE FROM redos WHERE task_id IN ({mine})", (p["id"],))
        con.execute("DELETE FROM tasks WHERE person=?", (p["id"],))
        con.execute("DELETE FROM consents WHERE person=?", (p["id"],))
        con.execute("DELETE FROM passkeys WHERE person=?", (p["id"],))
        con.execute("DELETE FROM keys WHERE person=? AND hash<>?", (p["id"], keep))
        con.execute("UPDATE people SET left_at=?, label='deleted', last_seen=0, wallet=NULL WHERE id=?", (self.now(), p["id"]))
        if told:
            con.execute("INSERT INTO results(body,person) VALUES(?,?)", (Left(person=p["id"]).model_dump_json(), p["id"]))
        for f in files:
            self.bin.add(con, f)
