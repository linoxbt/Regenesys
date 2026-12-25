"""Hands out rounds, fills panels and decides clips. Pay is in validator/epochs.py.

Each tick: collect results, clear what ran out of time, decide full panels, then hand out new work.
Everything is saved before it's sent, so a restart mid-round neither loses nor doubles anything.

`station` is where people are: a Station in this same process, or validator/miners.py, which reaches many stations
over signed requests. Either way it's asked outside the database lock, and it can only speak for its own people.
"""
from __future__ import annotations

import hashlib
import json
import logging
import random
import secrets
import shutil
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from core import audio, fingerprint, scenes
from core.config import (AUDIT_SHARE, GOLD_SHARE, MAX_S, MAX_UNCHECKED, MIN_S, SUBNET_CONSENT_VERSION,  # noqa: F401
                         WRONG_LANGUAGE_SHARE)
from core.protocol import Left, ListenResult, ListenTask, Picture, SpeakResult, SpeakTask, new_id
from core.scoring import PANEL, GoldAnswer, GoldRecord, Vote, counted_votes, gold_records, panel_result, trusted
from station.store import Bin, Station, add_columns, open_database, private_folder, reading, transaction, write_file

HERE_S = 120                # someone is here if their page asked for work in the last two minutes
SPEAK_S = 24 * 3600         # a recording made with no signal can still arrive tomorrow
LISTEN_S = 15 * 60          # a held seat blocks a panel, so it's short
GRACE_S = 30                # an answer given just in time may still be on its way to us
AHEAD = 2                   # tasks waiting on each phone, so slow data doesn't mean waiting
HAND = 6                    # recordings on somebody's list. They're dealt by lot, and the person picks from them in any order
AUDIT_WAIT_S = 24 * 3600    # after that a second panel isn't coming, and the speaker is paid on the first
GOLD_DELAY_S = 300          # a known-answer clip comes at some moment up to this long after it was drawn
CLIP_WAIT_S = 7 * 24 * 3600 # a clip too few people came to hear is let go. Those who did are paid
VOICE_KEEP_S = 30 * 24 * 3600   # without word from someone's station for this long, their voice goes. They may have asked it to
# In the open app anyone can start speaking before there's anyone to listen, or any known answer to check listeners with.
# These hold back only people who joined by themselves. Someone invited can always go on, unless the disk is nearly full.
OWN_WAITING = 10            # someone's recordings in one language still short of listeners. Then they wait
CROWDED, FEW = 500, 2       # with this many waiting over everybody, each may have only a few, so a crowd of fake accounts
ALL_WAITING = 1500          # can't use up everyone's room. At this many it stops
A_DAY, COPIES = 60, 5       # recordings, and copies of old ones, somebody may send in a day
OPEN_WAIT_S = 30 * 24 * 3600
MB = 1024 * 1024
FREE, FREE_JOINED = (0.05, 200 * MB), (0.25, 1000 * MB)     # share of the disk kept clear, and never more than this. The 20-clip test is on it too
YES_LASTS_S = 24 * 3600     # on the subnet, a yes to AI learning counts this long after their station last repeated it
EXAM_SHARE = 1 / 3          # heard clips kept to test AI with. The rest may become its lessons. Never both
MAX_REPORTS = 5             # a day from one person. Past that their reports stop hiding clips until the owner looks
MAX_SKIPS = 40              # rounds an hour someone may skip, so nobody shops for easy pictures

SCHEMA = """
CREATE TABLE settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE gold_speakers(person TEXT PRIMARY KEY);
CREATE TABLE rounds(task_id TEXT PRIMARY KEY, language TEXT NOT NULL, pictures TEXT NOT NULL, target INTEGER NOT NULL,
  speaker TEXT NOT NULL, made_at REAL NOT NULL, expires_at REAL NOT NULL, sent INTEGER NOT NULL DEFAULT 0,
  state TEXT NOT NULL DEFAULT 'open');
CREATE TABLE picture_sets(key TEXT PRIMARY KEY);
CREATE TABLE clips(id TEXT PRIMARY KEY, round TEXT UNIQUE NOT NULL REFERENCES rounds(task_id), sha256 TEXT NOT NULL,
  fingerprint BLOB, duration_ms INTEGER, consent_version TEXT, status TEXT NOT NULL, audit INTEGER NOT NULL DEFAULT 0,
  audit_passed INTEGER, at REAL NOT NULL);
CREATE TABLE seats(task_id TEXT PRIMARY KEY, clip TEXT NOT NULL REFERENCES clips(id), listener TEXT NOT NULL,
  purpose TEXT NOT NULL, asked TEXT NOT NULL, picture_order TEXT NOT NULL, given_at REAL NOT NULL,
  expires_at REAL NOT NULL, sent INTEGER NOT NULL DEFAULT 0, state TEXT NOT NULL DEFAULT 'open', pick INTEGER,
  language_ok TEXT, answer_ms INTEGER);
CREATE UNIQUE INDEX one_seat_each ON seats(clip, listener) WHERE state<>'closed';
"""
# Newer tables, added to older databases too. Coldkeys come from the chain, never from a station.
MORE = """
CREATE TABLE IF NOT EXISTS owners(person TEXT PRIMARY KEY, owner TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS to_cancel(task_id TEXT PRIMARY KEY, person TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS to_delete(name TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS heard_by(clip TEXT NOT NULL, owner TEXT NOT NULL, PRIMARY KEY(clip, owner));
CREATE TABLE IF NOT EXISTS reports(clip TEXT NOT NULL, person TEXT NOT NULL, at REAL NOT NULL, PRIMARY KEY(clip, person));
CREATE TABLE IF NOT EXISTS heard_from(person TEXT PRIMARY KEY, at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS may_learn(person TEXT PRIMARY KEY, yes INTEGER NOT NULL, at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS seats_of ON seats(listener, asked, purpose, state);
CREATE INDEX IF NOT EXISTS seats_open ON seats(state) WHERE state='open';
CREATE INDEX IF NOT EXISTS clips_by ON clips(status);
CREATE INDEX IF NOT EXISTS rounds_of ON rounds(speaker, state);
"""
ADDED = {"clips": {"held": "INTEGER NOT NULL DEFAULT 0",      # 1: reported, nobody hears it. 2: the owner said it's fine
                   "audit_at": "REAL", "retired": "INTEGER NOT NULL DEFAULT 0", "retired_epoch": "INTEGER",
                   "exam": "INTEGER", "shared_at": "REAL"}}        # exam is drawn once a panel has decided. shared_at: AI has its answer
# Known answers: recorded beside the owner, or heard by two whole panels of strangers who agreed. The second kind come from
# many voices, so nobody can pass the checks by knowing what the owner's helper sounds like.
KNOWN = "(status='gold' OR (status='passed' AND audit_passed=1)) AND retired=0 AND held<>1"


class Unreachable(Exception):
    """A station didn't answer, or answered nonsense. Try again later."""


class Scheduler:
    def __init__(self, folder: Path, station: Station, now=time.time, rng: random.Random | None = None,
                 open_doors: bool = False, school: bool = False):
        """`open_doors` is for the app anyone can join. The subnet never uses it, so its rules and pay stay as they were.
        `school` lets AI teams learn from passed clips there too. It changes no vote and no pay."""
        self.open_doors, self.school = open_doors, open_doors or school
        self.folder, self.station, self.now = private_folder(folder), station, now
        self.rng = rng or secrets.SystemRandom()
        self.path = self.folder / "validator.sqlite"
        self.known: dict[str, dict[str, GoldRecord]] | None = None      # everyone's record, kept for one tick
        (self.folder / "clips").mkdir(exist_ok=True)
        open_database(self.path, SCHEMA)
        add_columns(self.path, ADDED, MORE)
        self.bin = Bin(self.path, self.folder)
        with self.db() as con:
            con.execute("INSERT OR IGNORE INTO heard_from SELECT DISTINCT speaker, ? FROM rounds", (self.now(),))
        self.tidied = self.warned = float("-inf")
        self.stopped: dict[str, int] = {}       # times our decoder was stopped on a clip. After a few, the clip is to blame

    def db(self):
        return transaction(self.path)

    def look(self):
        return reading(self.path)

    def sound(self, clip: str) -> Path:
        return self.folder / "clips" / f"{clip}.flac"

    def trust_as_gold(self, person: str) -> None:
        """This person records with the owner beside them, so their clips become known-answer rounds."""
        with self.db() as con:
            con.execute("INSERT OR IGNORE INTO gold_speakers VALUES(?)", (person,))

    def retire(self, clip: str) -> int:
        """A known-answer clip turned out to be wrong, or too well known. Nobody gets it again, and past answers to it stop
        counting. Returns how many there were."""
        with self.db() as con:
            if con.execute(f"UPDATE clips SET retired=1 WHERE id=? AND {KNOWN}", (clip,)).rowcount != 1:
                raise ValueError("No known-answer clip has that name.")
            for s in con.execute("SELECT task_id FROM seats WHERE clip=? AND purpose='gold' AND state='open'", (clip,)).fetchall():
                self._close(con, s["task_id"])
            return con.execute("SELECT count(*) FROM seats WHERE clip=? AND purpose='gold' AND state='answered'", (clip,)).fetchone()[0]

    def known_clips(self) -> list[dict]:
        """Worst first. One that nearly everybody misses is probably wrong, not hard."""
        with self.look() as con:
            return sorted((dict(r) for r in con.execute(
                "SELECT c.id, r.language, r.pictures, r.target, count(s.task_id) AS answers, coalesce(sum(s.pick=r.target AND s.asked=r.language),0) AS right "
                f"FROM clips c JOIN rounds r ON r.task_id=c.round LEFT JOIN seats s ON s.clip=c.id AND s.purpose='gold' AND s.state='answered' "
                f"AND s.asked=r.language WHERE {KNOWN.replace('status', 'c.status')} GROUP BY c.id")),
                key=lambda c: c["right"] / max(1, c["answers"]))

    def tick(self) -> None:
        news = self._fetch()
        everyone = [p for p in self.station.roster() if not p.get("on_subnet")]       # beside a subnet, its people get their rounds from there
        with self.db() as con:
            self._collect(con, news)
            self._expire(con)
            for p in everyone:
                if "owner" in p:
                    con.execute("INSERT INTO owners VALUES(?,?) ON CONFLICT(person) DO UPDATE SET owner=excluded.owner",
                                (p["person"], p["owner"]))
                    con.execute("INSERT INTO may_learn VALUES(?,?,?) ON CONFLICT(person) DO UPDATE SET yes=excluded.yes, at=excluded.at "
                                "WHERE yes<>excluded.yes OR at<excluded.at-3600", (p["person"], p["learn"], self.now()))
                con.execute("INSERT INTO heard_from VALUES(?,?) ON CONFLICT(person) DO UPDATE SET at=excluded.at WHERE at<excluded.at-3600",
                            (p["person"], self.now()))
            self._let_go(con)
            self.known = {}
            self._decide(con)
            here = [p for p in everyone if p["last_seen"] > self.now() - HERE_S]
            self.rng.shuffle(here)
            self.unchecked = self._unchecked(con)
            for p in here:
                con.execute("SAVEPOINT one_person")
                try:
                    if "speak" in p["roles"]:
                        self._new_rounds(con, p, here)
                    if "listen" in p["roles"]:
                        self._teach(con, p)
                except Exception:           # nobody can stop the others' work
                    con.execute("ROLLBACK TO one_person")
                    logging.exception("One person's new work couldn't be made")
                con.execute("RELEASE one_person")
            self._draw_panels(con, [p for p in here if "listen" in p["roles"]])
            self.known = None
            if self.school:
                self._draw_exam(con)
        self.bin.empty()
        if self.now() - self.tidied > 3600:
            with self.db() as con:
                self.bin.sweep("clips", {f"{c['id']}.flac" for c in con.execute("SELECT id FROM clips")})
            self.tidied = self.now()
        self._send()

    # --------------------------------------------------------------- results

    @staticmethod
    def _cursor(source: str) -> str:
        return f"cursor:{source}" if source else "cursor"

    def _fetch(self) -> list[tuple]:
        """New results and their recordings, from every station at once so a slow one holds up nobody. Recordings are decoded
        and compared here too, before the database is locked, because that's the slow part."""
        sources = self.station.sources()
        with self.look() as con:
            read = {r["key"]: int(r["value"]) for r in con.execute("SELECT * FROM settings WHERE key GLOB 'cursor*'")}
            waiting = {(r["task_id"], r["speaker"]) for r in con.execute("SELECT * FROM rounds WHERE state='open'")}

        def one(source: str) -> list[tuple]:
            got = []
            try:
                for n, r in self.station.results(source, read.get(self._cursor(source), 0)):
                    sound = None
                    if isinstance(r, SpeakResult) and r.status == "done" and r.clip_id and any(
                            (r.task_id, who) in waiting for who in ([source] if source else {w for _, w in waiting})):
                        sound = self.station.clip(source, r.clip_id)
                        sound = None if sound is None else self._check(sound, r.audio_sha256)
                    got.append((source, n, r, sound))
            except Exception as e:
                if not isinstance(e, Unreachable):
                    logging.exception("One station's results couldn't be read")
                pass            # what did arrive still counts, and the rest is asked for again
            return got

        if len(sources) < 2:
            return self._compare([x for s in sources for x in one(s)])
        with ThreadPoolExecutor(min(16, len(sources))) as pool:
            return self._compare([x for got in pool.map(one, sources) for x in got])

    def _compare(self, news: list[tuple]) -> list[tuple]:
        """Mark copies, of anything we've ever had or of something else that just arrived."""
        if not any(sound and sound[0] == "waiting" for *_, sound in news):
            return news
        with self.look() as con:
            old = con.execute("SELECT sha256, fingerprint FROM clips WHERE fingerprint IS NOT NULL OR status='withdrawn'").fetchall()
        hashes, prints = {o["sha256"] for o in old}, [o["fingerprint"] for o in old if o["fingerprint"]]
        out = []
        for source, n, r, sound in news:
            if sound and sound[0] == "waiting":
                _, data, mine, length = sound
                sha = hashlib.sha256(data).hexdigest()
                if sha in hashes or fingerprint.copied(mine, prints):
                    sound = "duplicate", data, mine, length
                hashes.add(sha), prints.append(mine)
            out.append((source, n, r, sound))
        return out

    def _collect(self, con, news: list[tuple]) -> None:
        for source, n, r, sound in news:
            if isinstance(r, Left):
                self._forget(con, source or r.person)
            elif isinstance(r, SpeakResult):
                self._spoken(con, source, r, sound)
            else:
                self._heard(con, source, r)
            con.execute("INSERT INTO settings VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                        (self._cursor(source), n))

    def _spoken(self, con, source: str, r: SpeakResult, sound: tuple | None) -> None:
        q = con.execute("SELECT * FROM rounds WHERE task_id=? AND state='open'", (r.task_id,)).fetchone()
        if q is None or source not in ("", q["speaker"]):       # late, or about somebody else's round
            return
        con.execute("UPDATE rounds SET state=? WHERE task_id=?", ("answered" if r.status == "done" else r.status, r.task_id))
        if r.status != "done":
            return
        if sound is None or con.execute("SELECT 1 FROM clips WHERE id=?", (r.clip_id,)).fetchone():
            # deleted between recording and now, or a station reused a clip's name
            con.execute("UPDATE rounds SET state='withdrawn' WHERE task_id=?", (r.task_id,))
            return
        status, sound, print_, length = sound
        # On the subnet results are published, so only consent that says so counts.
        if not r.consent_version or (source and r.consent_version != SUBNET_CONSENT_VERSION):
            status = "no consent"
        if status == "waiting" and con.execute("SELECT 1 FROM gold_speakers WHERE person=?", (q["speaker"],)).fetchone():
            status = "gold"
        con.execute("INSERT INTO clips(id,round,sha256,fingerprint,duration_ms,consent_version,status,at) "
                    "VALUES(?,?,?,?,?,?,?,?)", (r.clip_id, r.task_id, hashlib.sha256(sound).hexdigest(), print_, length,
                                                r.consent_version, status, self.now()))
        if status in ("waiting", "gold"):
            write_file(self.sound(r.clip_id), sound)

    def _check(self, sound: bytes, claimed: str | None) -> tuple[str, bytes, bytes | None, int | None]:
        """A station could send anything, so nothing it says about a clip is taken on trust. What goes on to listeners is
        our own re-encoding, so nothing can hide in the file."""
        if hashlib.sha256(sound).hexdigest() != claimed:
            return "wrong hash", sound, None, None
        try:
            a = audio.process(sound)
            if a.problem(MIN_S, MAX_S):
                return "bad audio", sound, None, a.duration_ms
            sound = a.flac
            mine = fingerprint.fingerprint(sound)
        except audio.Unwell:
            self.stopped[claimed] = self.stopped.get(claimed, 0) + 1
            if self.stopped[claimed] < 5:
                raise Unreachable from None
            return "bad audio", sound, None, None
        except audio.BadAudio:
            return "bad audio", sound, None, None
        return "waiting", sound, mine, a.duration_ms

    def _heard(self, con, source: str, r: ListenResult) -> None:
        s = con.execute("SELECT * FROM seats WHERE task_id=? AND state='open'", (r.task_id,)).fetchone()
        if s is None or source not in ("", s["listener"]):
            return              # late, the clip was withdrawn, or it's somebody else's seat
        pick = None if r.pick is None else json.loads(s["picture_order"])[r.pick]
        con.execute("UPDATE seats SET state='answered', pick=?, language_ok=?, answer_ms=? WHERE task_id=?",
                    (pick, r.language_ok, r.answer_ms, r.task_id))

    def _forget(self, con, person: str) -> None:
        """Voices and their fingerprints go. Finished answers stay so results still add up, tied to nobody."""
        nobody = "gone" + secrets.token_hex(14)
        for c in con.execute("SELECT c.id FROM clips c JOIN rounds r ON r.task_id=c.round WHERE r.speaker=?", (person,)).fetchall():
            con.execute("UPDATE clips SET status='withdrawn', fingerprint=NULL WHERE id=?", (c["id"],))
            self.bin.add(con, self.sound(c["id"]))
            for s in con.execute("SELECT task_id FROM seats WHERE clip=? AND state='open'", (c["id"],)).fetchall():
                self._close(con, s["task_id"])
        con.execute("UPDATE rounds SET state='withdrawn' WHERE speaker=? AND state='open'", (person,))
        con.execute("UPDATE rounds SET speaker=? WHERE speaker=?", (nobody, person))
        # Their answers stay, so the same coldkey can't come back under a new link and answer the same clip again
        con.execute("INSERT OR IGNORE INTO heard_by SELECT clip, coalesce((SELECT owner FROM owners WHERE person=?), ?) FROM seats "
                    "WHERE listener=? AND state='answered'", (person, person, person))
        con.execute("DELETE FROM seats WHERE listener=? AND state<>'answered'", (person,))
        con.execute("UPDATE seats SET listener=? WHERE listener=?", (nobody, person))
        con.execute("DELETE FROM gold_speakers WHERE person=?", (person,))
        con.execute("DELETE FROM owners WHERE person=?", (person,))
        con.execute("DELETE FROM heard_from WHERE person=?", (person,))
        con.execute("DELETE FROM may_learn WHERE person=?", (person,))
        con.execute("UPDATE reports SET person=? WHERE person=?", (nobody, person))      # the owner still has to hear it

    def _let_go(self, con) -> None:
        """Voices we have no more reason to hold: too few people came to hear them, or their station has gone quiet."""
        for c in con.execute("SELECT id FROM clips WHERE status='waiting' AND at<?",
                             (self.now() - (OPEN_WAIT_S if self.open_doors else CLIP_WAIT_S),)).fetchall():
            self._end(con, c["id"], "unheard")
        con.execute("DELETE FROM heard_by WHERE clip NOT IN (SELECT c.id FROM (" + self.OPEN + ") c)")     # only while it can still matter
        for p in con.execute("SELECT person FROM heard_from h WHERE at<? AND EXISTS (SELECT 1 FROM clips c JOIN rounds r ON "
                             "r.task_id=c.round WHERE r.speaker=h.person AND status<>'withdrawn')", (self.now() - VOICE_KEEP_S,)).fetchall():
            self._forget(con, p["person"])

    def _end(self, con, clip: str, status: str) -> None:
        """Stop work on a clip without blaming anyone. Listeners who answered are still paid for it."""
        con.execute("UPDATE clips SET status=? WHERE id=?", (status, clip))
        self.bin.add(con, self.sound(clip))
        for s in con.execute("SELECT task_id FROM seats WHERE clip=? AND state='open'", (clip,)).fetchall():
            self._close(con, s["task_id"])

    def _close(self, con, task_id: str) -> None:
        """The listener's station may hold a copy of the voice, so telling it is saved until it has heard.
        Seats we think were never sent are told too: a crash can happen just after sending."""
        con.execute("INSERT OR IGNORE INTO to_cancel SELECT task_id, listener FROM seats WHERE task_id=?", (task_id,))
        con.execute("UPDATE seats SET state='closed' WHERE task_id=?", (task_id,))

    def _expire(self, con) -> None:
        late = self.now() - GRACE_S
        for s in con.execute("SELECT task_id FROM seats WHERE state='open' AND expires_at<?", (late,)).fetchall():
            self._close(con, s["task_id"])
        con.execute("UPDATE rounds SET state='expired' WHERE state='open' AND expires_at<?", (late,))
        con.execute("UPDATE clips SET audit=2 WHERE status='passed' AND audit=1 AND audit_passed IS NULL AND coalesce(audit_at, at)<?",
                    (self.now() - AUDIT_WAIT_S,))       # 2 means it was wanted and given up on

    # ------------------------------------------------------------- decisions

    def gold(self, con, language: str) -> dict[str, GoldRecord]:
        if self.known is None:
            return gold_records(self.gold_answers(con, language))
        if language not in self.known:
            self.known[language] = gold_records(self.gold_answers(con, language))
        return self.known[language]

    @staticmethod
    def gold_answers(con, language: str) -> list[GoldAnswer]:
        return [GoldAnswer(s["listener"], s["language"] != s["asked"], s["pick"], s["target"], s["language_ok"]) for s in con.execute(
            "SELECT s.*, r.target, r.language FROM seats s JOIN clips c ON c.id=s.clip JOIN rounds r ON r.task_id=c.round "
            "WHERE purpose='gold' AND s.state='answered' AND asked=? AND c.retired=0 ORDER BY s.given_at, s.rowid", (language,))]

    def votes(self, con, clip: str, purpose: str) -> list[Vote]:
        return [Vote(s["listener"], s["owner"], s["pick"] is not None and s["pick"] == s["target"], s["language_ok"] == "yes")
                for s in con.execute("SELECT s.*, r.target, coalesce(o.owner, s.listener) AS owner FROM seats s JOIN clips c ON "
                                     "c.id=s.clip JOIN rounds r ON r.task_id=c.round LEFT JOIN owners o ON o.person=s.listener "
                                     "WHERE clip=? AND purpose=? AND s.state='answered' "
                                     "ORDER BY s.given_at, s.rowid", (clip, purpose))]

    OPEN = """SELECT c.*, r.language, r.speaker, coalesce(o.owner, r.speaker) AS owner
              FROM clips c JOIN rounds r ON r.task_id=c.round LEFT JOIN owners o ON o.person=r.speaker
              WHERE held<>1 AND (status='waiting' OR (status='passed' AND audit=1 AND audit_passed IS NULL))"""

    def _decide(self, con) -> None:
        for c in con.execute(self.OPEN).fetchall():
            g = self.gold(con, c["language"])
            purpose = "panel" if c["status"] == "waiting" else "audit"
            passed = panel_result(c["owner"], self.votes(con, c["id"], purpose), g)
            if passed is None:
                continue
            if purpose == "audit":
                con.execute("UPDATE clips SET audit_passed=? WHERE id=?", (passed, c["id"]))
            else:
                again = passed and self.rng.random() < AUDIT_SHARE and self._fresh_ears(con, c, g) >= PANEL
                con.execute("UPDATE clips SET status=?, audit=max(audit,?), audit_at=? WHERE id=?",
                            ("passed" if passed else "failed", again, self.now(), c["id"]))

    def _draw_exam(self, con) -> None:
        """Which clips will test AI and which may teach it. Drawn whether they passed or not, so the tests aren't only easy ones,
        and before anybody has asked. Clips recorded beside the owner are left out, because their answers must stay secret."""
        for c in con.execute("SELECT id FROM clips WHERE exam IS NULL AND status IN ('passed','failed')").fetchall():
            con.execute("UPDATE clips SET exam=? WHERE id=?", (self.rng.random() < EXAM_SHARE, c["id"]))

    def _fresh_ears(self, con, c, gold: dict) -> int:
        """Trusted coldkeys that could still judge this clip. Drawing a second panel that can't be filled would leave
        the speaker unpaid for good."""
        owners = {r["person"]: r["owner"] for r in con.execute("SELECT * FROM owners")}
        heard = {r["listener"] for r in con.execute("SELECT listener FROM seats WHERE clip=? AND state<>'closed'", (c["id"],))}
        used = {owners.get(x, x) for x in heard} | {c["owner"]} | self._came_back(con, c["id"])
        return len({owners.get(x, x) for x, record in gold.items() if trusted(record)} - used)

    # -------------------------------------------------------------- new work

    def _new_rounds(self, con, p: dict, here: list[dict]) -> None:
        open_ = con.execute("SELECT count(*) FROM rounds WHERE speaker=? AND state='open'", (p["person"],)).fetchone()[0]
        skipped = con.execute("SELECT count(*) FROM rounds WHERE speaker=? AND state='skipped' AND made_at>?",
                              (p["person"], self.now() - 3600)).fetchone()[0]
        for _ in range(AHEAD - open_ if skipped < MAX_SKIPS else 0):
            language = self.rng.choice(p["languages"])
            is_gold = con.execute("SELECT 1 FROM gold_speakers WHERE person=?", (p["person"],)).fetchone()
            ears = sum("listen" in x["roles"] and language in x["languages"] for x in here)
            unheard = con.execute("SELECT count(*) FROM clips c JOIN rounds r ON r.task_id=c.round WHERE status='waiting' "
                                  "AND language=?", (language,)).fetchone()[0]
            if not is_gold and (self._full(con, p, language) if self.open_doors else unheard >= max(PANEL, 3 * ears)):
                continue        # don't ask for speech nobody is free to check
            while True:
                r = scenes.make_round(self.rng)
                key = hashlib.sha256("".join(sorted(s.id for s in r.scenes)).encode()).hexdigest()
                if con.execute("INSERT OR IGNORE INTO picture_sets VALUES(?)", (key,)).rowcount:
                    break
            con.execute("INSERT INTO rounds(task_id,language,pictures,target,speaker,made_at,expires_at) VALUES(?,?,?,?,?,?,?)",
                        (new_id(), language, json.dumps([vars(s) for s in r.scenes]), r.target, p["person"],
                         self.now(), self.now() + SPEAK_S))

    def _full(self, con, p: dict, language: str) -> bool:
        disk = shutil.disk_usage(self.folder)
        joined = p.get("joined", False)
        share, most = FREE_JOINED if joined else FREE
        if disk.free < min(disk.total * share, most):
            if self.now() - self.warned > 3600:
                logging.error("The disk is nearly full, so some or all speakers get no new pictures. Make it bigger")
                self.warned = self.now()
            return True
        if not joined:
            return False
        day = con.execute("SELECT count(*) AS n, coalesce(sum(status='duplicate'),0) AS copies FROM rounds r JOIN clips c ON c.round=r.task_id "
                          "WHERE speaker=? AND c.at>?", (p["person"], self.now() - 86400)).fetchone()
        if day["n"] >= A_DAY or day["copies"] >= COPIES:
            return True
        # A clip that as many strangers have heard as ever will isn't holding anybody up
        own = con.execute(f"SELECT count(*) FROM rounds r JOIN clips c ON c.round=r.task_id WHERE speaker=? AND language=? AND "
                          f"c.status='waiting' AND {self.EARS}<?", (p["person"], language, PANEL)).fetchone()[0]
        everyone = con.execute("SELECT count(*) FROM clips WHERE status='waiting'").fetchone()[0]
        return everyone >= ALL_WAITING or own >= (FEW if everyone >= CROWDED else OWN_WAITING)

    def _teach(self, con, p: dict) -> None:
        """Known-answer clips for anyone who hasn't earned trust in a language yet, has lost it, or hasn't been checked for a
        while. Real clips would be wasted on them."""
        held = con.execute("SELECT count(*) FROM seats WHERE listener=? AND state='open'", (p["person"],)).fetchone()[0]
        learning = [x for x in p["languages"] if not self._ready(con, p["person"], x)]
        for _ in range(HAND - held):
            for language in self.rng.sample(learning, len(learning)):
                if clip := self._gold_clip(con, p["person"], language):
                    self._seat(con, clip, p["person"], "gold", language)
                    break
                if self.open_doors and (clip := self._early_clip(con, p["person"], language)):
                    self._seat(con, clip, p["person"], "early", language)
                    break

    def _early_clip(self, con, person: str, language: str) -> str | None:
        """Nobody can be checked in this language yet, so nobody's answers can count. They still show a speaker whether they were
        understood. The clip waits for a real panel, without the people who already heard it."""
        c = con.execute(f"SELECT c.id FROM clips c JOIN rounds r ON r.task_id=c.round WHERE c.status='waiting' AND held<>1 AND "
                        f"r.language=:l AND {self.NEW_TO_THEM} AND {self.EARS}<:n ORDER BY {self.EARS}, c.at, c.rowid LIMIT 1",
                        {"p": person, "l": language, "n": PANEL}).fetchone()
        return c and c["id"]

    EARS = "(SELECT count(*) FROM seats e WHERE e.clip=c.id AND e.purpose='early' AND e.state<>'closed')"

    def _ready(self, con, person: str, language: str) -> bool:
        return trusted(self.gold(con, language).get(person)) and self.unchecked.get((person, language), 0) < MAX_UNCHECKED

    @staticmethod
    def _unchecked(con) -> dict[tuple[str, str], int]:
        """Real clips each person has had since they last answered a known one. When known-answer clips ran out, checks used to
        stop and trust went on for ever. Now the work stops too, until the owner records more."""
        return {(r["listener"], r["asked"]): r["n"] for r in con.execute(
            "WITH checked AS (SELECT listener, asked, max(rowid) AS last FROM seats WHERE purpose='gold' AND state='answered' "
            "GROUP BY listener, asked) SELECT s.listener, s.asked, count(*) AS n FROM seats s LEFT JOIN checked k ON "
            "k.listener=s.listener AND k.asked=s.asked WHERE s.purpose IN ('panel','audit') AND s.state<>'closed' AND s.rowid>coalesce(k.last,0) "
            "GROUP BY s.listener, s.asked")}

    def _draw_panels(self, con, here: list[dict]) -> None:
        """By lot, from everyone here who could judge the clip, however busy or slow they are. Giving clips to whoever is
        free first let friends who never leave and answer at once take over a cheat's panels."""
        owners = {r["person"]: r["owner"] for r in con.execute("SELECT * FROM owners")}
        for c in con.execute(self.OPEN + " ORDER BY c.at, c.rowid").fetchall():
            purpose, gold = "panel" if c["status"] == "waiting" else "audit", self.gold(con, c["language"])
            able = [p["person"] for p in here if c["language"] in p["languages"] and self._ready(con, p["person"], c["language"])]
            if not able:
                continue
            seats = con.execute("SELECT * FROM seats WHERE clip=?", (c["id"],)).fetchall()
            held = sum(s["state"] == "open" and s["purpose"] == purpose for s in seats)
            need = PANEL - held - len(counted_votes(c["owner"], self.votes(con, c["id"], purpose), gold))
            used = {owners.get(s["listener"], s["listener"]) for s in seats if s["state"] != "closed"} | {c["owner"]} | self._came_back(con, c["id"])
            lapsed = {s["listener"] for s in seats if s["state"] == "closed"}
            self.rng.shuffle(able)
            able.sort(key=lambda x: x in lapsed)        # someone who already let this one run out goes last
            for person in able:
                if need <= 0:
                    break
                if (owner := owners.get(person, person)) in used:
                    continue
                used.add(owner)
                need -= 1
                self.unchecked[person, c["language"]] = self.unchecked.get((person, c["language"]), 0) + 1
                self._seat(con, c["id"], person, purpose, c["language"])
                # A known-answer clip comes at its own moment. Right beside a real one, the pair gave it away.
                if self.rng.random() * (1 - GOLD_SHARE) < GOLD_SHARE and (extra := self._gold_clip(con, person, c["language"])):
                    self._seat(con, extra, person, "gold", c["language"], self.rng.uniform(0, GOLD_DELAY_S))

    @staticmethod
    def _came_back(con, clip: str) -> set[str]:
        """Coldkeys whose answer to this clip is kept under nobody's name, because they deleted everything since."""
        return {r["owner"] for r in con.execute("SELECT owner FROM heard_by WHERE clip=?", (clip,))}

    def _seat(self, con, clip: str, person: str, purpose: str, language: str, wait: float = 0) -> None:
        used = {s["picture_order"] for s in con.execute("SELECT picture_order FROM seats WHERE clip=?", (clip,))}
        while (order := json.dumps(self.rng.sample(range(6), 6))) in used and len(used) < 700:
            pass
        con.execute("INSERT INTO seats(task_id,clip,listener,purpose,asked,picture_order,given_at,expires_at) "
                    "VALUES(?,?,?,?,?,?,?,?)", (new_id(), clip, person, purpose, language, order, self.now() + wait,
                                                self.now() + wait + LISTEN_S))

    NEW_TO_THEM = "r.speaker<>:p AND NOT EXISTS (SELECT 1 FROM seats s WHERE s.clip=c.id AND s.listener=:p AND s.state<>'closed')"

    def _gold_clip(self, con, person: str, language: str) -> str | None:
        found = con.execute(f"SELECT c.id, c.status, r.language FROM clips c JOIN rounds r ON r.task_id=c.round WHERE "
                            f"{KNOWN} AND shared_at IS NULL AND {self.NEW_TO_THEM}", {"p": person}).fetchall()
        true = [c for c in found if c["language"] == language]
        by_strangers = [c for c in true if c["status"] == "passed"]
        true = [c["id"] for c in (by_strangers if by_strangers and self.rng.random() < 0.75 else true)]
        planted = [c["id"] for c in found if c["language"] != language]
        if not true:
            return None
        pool = planted if planted and self.rng.random() < WRONG_LANGUAGE_SHARE else true
        return self.rng.choice(pool)

    def _send(self) -> None:
        """Hand over whatever hasn't been sent, including anything a crash or a dead station left behind. One that fails never
        holds up the rest."""
        with self.db() as con:
            rounds = con.execute("SELECT * FROM rounds WHERE sent=0 AND state='open'").fetchall()
            # A phone holds a few at a time. The rest of someone's seats wait here, and their time starts when they're sent.
            seats = [s for s in con.execute(
                "SELECT s.*, c.sha256, r.pictures, row_number() OVER (PARTITION BY s.listener ORDER BY s.sent=0, s.given_at, s.rowid) "
                "AS place FROM seats s JOIN clips c ON c.id=s.clip JOIN rounds r ON r.task_id=c.round WHERE s.state='open' "
                "AND (s.sent<>0 OR s.given_at<=?)", (self.now(),))
                if s["place"] <= HAND and s["sent"] != 1]
            con.executemany("UPDATE seats SET sent=2, expires_at=? WHERE task_id=?",        # 2 means tried, not delivered yet
                            [(self.now() + LISTEN_S, s["task_id"]) for s in seats if s["sent"] == 0])
            cancel = con.execute("SELECT * FROM to_cancel").fetchall()
        jobs = [(self._drop, c) for c in cancel] + [(self._give_round, r) for r in rounds] + [(self._give_seat, s) for s in seats]
        if len(self.station.sources()) < 2:
            for job in jobs:
                self._try(*job)
        elif jobs:
            with ThreadPoolExecutor(16) as pool:
                list(pool.map(lambda job: self._try(*job), jobs))

    @staticmethod
    def _try(do, row) -> None:
        try:
            do(row)
        except Exception:
            logging.exception("One task couldn't be sent and will be tried again")

    def _drop(self, c) -> None:
        try:
            self.station.cancel(c["person"], c["task_id"])
        except Unreachable:
            return
        with self.db() as con:
            con.execute("DELETE FROM to_cancel WHERE task_id=?", (c["task_id"],))

    def _give_round(self, r) -> None:
        try:
            ok = self.station.give(SpeakTask(
                task_id=r["task_id"], person=r["speaker"], language=r["language"], target=r["target"], min_s=MIN_S,
                max_s=MAX_S, pictures=[Picture(**x) for x in json.loads(r["pictures"])], expires_at=r["expires_at"]))
        except Unreachable:
            return
        with self.db() as con:
            con.execute("UPDATE rounds SET sent=1, state=? WHERE task_id=? AND state='open'",
                        ("open" if ok else "expired", r["task_id"]))

    def _give_seat(self, s) -> None:
        pictures, file = json.loads(s["pictures"]), self.sound(s["clip"])
        sound = file.read_bytes() if file.exists() else b""
        if hashlib.sha256(sound).hexdigest() != s["sha256"]:
            return self._damaged(s["clip"])
        try:
            ok = self.station.give(ListenTask(
                task_id=s["task_id"], person=s["listener"], language=s["asked"], audio_sha256=s["sha256"],
                pictures=[Picture(**pictures[i]) for i in json.loads(s["picture_order"])],
                expires_at=s["expires_at"] if s["sent"] else self.now() + LISTEN_S),
                sound)
        except Unreachable:
            return
        with self.db() as con:
            con.execute("UPDATE seats SET sent=1, state=? WHERE task_id=? AND state='open'",
                        ("open" if ok else "closed", s["task_id"]))

    def _damaged(self, clip: str) -> None:
        """Our copy went bad. One such file used to stop everything queued behind it, for good."""
        with self.db() as con:
            c = con.execute("SELECT * FROM clips WHERE id=?", (clip,)).fetchone()
            if c["status"] == "withdrawn":
                return
            logging.error("Our copy of clip %s is damaged or missing, so nobody will be asked to hear it", clip)
            if c["status"] == "waiting":
                return self._end(con, clip, "damaged")
            con.execute("UPDATE clips SET retired=1, audit=CASE WHEN audit=1 AND audit_passed IS NULL THEN 2 ELSE audit END WHERE id=?", (clip,))
            for s in con.execute("SELECT task_id FROM seats WHERE clip=? AND state='open'", (clip,)).fetchall():
                self._close(con, s["task_id"])

    # ------------------------------------------------- the open app, in this same process

    def waiting_for(self, person: str, languages: list[str]) -> int:
        """Recordings that still need a listener like this one."""
        with self.look() as con:
            return con.execute(f"SELECT count(*) FROM clips c JOIN rounds r ON r.task_id=c.round WHERE c.status='waiting' AND held<>1 AND "
                               f"r.language IN (SELECT value FROM json_each(:l)) AND {self.NEW_TO_THEM} AND {self.EARS}<:n",
                               {"p": person, "l": json.dumps(languages), "n": PANEL}).fetchone()[0]

    def progress(self, person: str) -> dict[str, dict]:
        """What became of someone's recordings: how many strangers heard each, and how many found the picture."""
        with self.look() as con:
            return {c["id"]: {"status": c["status"], "heard": c["heard"], "found": c["found"], "taught": c["shared_at"] is not None} for c in con.execute(
                "SELECT c.id, c.status, c.shared_at, count(s.task_id) AS heard, coalesce(sum(s.pick=r.target AND s.language_ok='yes'),0) AS found "
                "FROM clips c JOIN rounds r ON r.task_id=c.round LEFT JOIN seats s ON s.clip=c.id AND s.state='answered' "
                "WHERE r.speaker=? GROUP BY c.id", (person,))}

    # Whether AI may have a clip is up to its speaker, so who said yes is asked every time. station/learn.py decides who may ask.
    LESSON = "exam=0 AND c.status='passed' AND (audit<>1 OR audit_passed=1) AND held<>1 AND retired=0"
    EXAM = "exam=1 AND c.status IN ('passed','failed') AND held<>1 AND retired=0"

    def teachers(self) -> set[str]:
        """On the subnet: hotkeys whose station says yes. If it goes quiet we can't know they still do, so the yes runs out."""
        with self.look() as con:
            return {r["person"] for r in con.execute("SELECT person FROM may_learn WHERE yes=1 AND at>?", (self.now() - YES_LASTS_S,))}

    def for_ai(self, kind: str, teachers: set[str], language: str | None = None, clips: list[str] | None = None) -> list[dict]:
        """Clips whose speakers let AI learn from them. `kind` is LESSON or EXAM."""
        with self.look() as con:
            return [dict(c) for c in con.execute(
                f"SELECT c.id, c.duration_ms, c.at, r.language, r.pictures, r.target FROM clips c JOIN rounds r ON r.task_id=c.round WHERE {kind} "
                "AND r.speaker IN (SELECT value FROM json_each(:t)) AND (:l IS NULL OR r.language=:l) AND "
                "(:c IS NULL OR c.id IN (SELECT value FROM json_each(:c))) ORDER BY c.at, c.rowid",
                {"t": json.dumps(sorted(teachers)), "l": language, "c": clips and json.dumps(clips)})]

    def hand_over(self, clips: list[str]) -> None:
        """AI is about to get these with their answers. From now on nobody is checked with them, or a cheat could buy the answers."""
        with self.db() as con:
            for clip in clips:
                con.execute("UPDATE clips SET shared_at=coalesce(shared_at, ?) WHERE id=?", (self.now(), clip))
                for s in con.execute("SELECT task_id FROM seats WHERE clip=? AND purpose='gold' AND state='open'", (clip,)).fetchall():
                    self._close(con, s["task_id"])

    def people_on(self, clips: list[str]) -> tuple[int, int]:
        """How strangers did on these: how many found the picture, out of how many who listened."""
        with self.look() as con:
            return tuple(con.execute(
                "SELECT coalesce(sum(s.pick=r.target),0), count(*) FROM seats s JOIN clips c ON c.id=s.clip JOIN rounds r ON r.task_id=c.round "
                "WHERE s.purpose='panel' AND s.state='answered' AND c.id IN (SELECT value FROM json_each(?))", (json.dumps(clips),)).fetchone())

    def report(self, person: str, task_id: str) -> bool:
        """A listener says a recording shouldn't be here. True if nobody else hears it until the owner has. One person's sixth
        report in a day only goes on the owner's list, or anyone could hide everything."""
        with self.db() as con:
            s = con.execute("SELECT clip FROM seats WHERE task_id=? AND listener=?", (task_id, person)).fetchone()
            if s is None:
                return False
            con.execute("INSERT OR IGNORE INTO reports VALUES(?,?,?)", (s["clip"], person, self.now()))
            self._close(con, task_id)
            con.execute("DELETE FROM seats WHERE task_id=?", (task_id,))
            con.execute("INSERT INTO seats(task_id,clip,listener,purpose,asked,picture_order,given_at,expires_at,sent,state) "
                        "SELECT ?, ?, ?, 'reported', language, '[]', ?, ?, 1, 'answered' FROM clips c JOIN rounds r ON r.task_id=c.round "
                        "WHERE c.id=?", (new_id(), s["clip"], person, self.now(), self.now(), s["clip"]))    # so it never comes back to them
            if con.execute("SELECT count(*) FROM reports WHERE person=? AND at>?", (person, self.now() - 86400)).fetchone()[0] > MAX_REPORTS:
                return con.execute("SELECT held FROM clips WHERE id=?", (s["clip"],)).fetchone()["held"] == 1
            if con.execute("UPDATE clips SET held=1 WHERE id=? AND held=0", (s["clip"],)).rowcount:
                for other in con.execute("SELECT task_id FROM seats WHERE clip=? AND state='open'", (s["clip"],)).fetchall():
                    self._close(con, other["task_id"])
            return con.execute("SELECT held FROM clips WHERE id=?", (s["clip"],)).fetchone()["held"] == 1

    def reported(self) -> list[dict]:
        """For the owner: what's hidden and waiting for a decision, oldest first."""
        with self.look() as con:
            return [dict(r) for r in con.execute(
                "SELECT c.id AS clip, r.language, r.pictures, r.target, count(p.person) AS reports, c.held=1 AS hidden FROM reports p JOIN clips c ON c.id=p.clip "
                "JOIN rounds r ON r.task_id=c.round WHERE c.held<>2 AND c.status<>'withdrawn' AND c.status<>'removed' "
                "GROUP BY c.id ORDER BY min(p.at)")]

    def review(self, clip: str, keep: bool) -> None:
        """The owner listened. Either it's fine, or it goes for good."""
        with self.db() as con:
            if con.execute("UPDATE clips SET held=2 WHERE id=?", (clip,)).rowcount != 1:
                raise ValueError("No clip has that name.")
            if not keep:
                self._end(con, clip, "removed")
        self.bin.empty()

    def summary(self) -> dict:
        """Counts for the owner."""
        with self.look() as con:
            out: dict = {}
            for r in con.execute("SELECT language, status, count(*) AS n FROM clips c JOIN rounds r ON r.task_id=c.round "
                                 "GROUP BY language, status"):
                out.setdefault(r["language"], {})[r["status"]] = r["n"]
            for language in out:
                out[language]["trusted_listeners"] = sum(trusted(g) for g in self.gold(con, language).values())
                stuck = sum(n >= MAX_UNCHECKED for (_, x), n in self._unchecked(con).items() if x == language)
                if stuck:
                    out[language]["listeners_out_of_known_answers"] = stuck     # record more, or they get no more work
                oldest = con.execute("SELECT min(c.at) FROM clips c JOIN rounds r ON r.task_id=c.round WHERE status='waiting' "
                                     "AND language=?", (language,)).fetchone()[0]
                if oldest is not None:
                    out[language]["oldest_waiting_hours"] = round((self.now() - oldest) / 3600, 1)
            return out
