"""Hands out rounds, fills panels and decides clips. No chain yet: weights and signed requests come after Gate 1.

Each tick: collect results, clear what ran out of time, decide full panels, then hand out new work.
Everything is saved before it's sent, so a restart mid-round neither loses nor doubles anything.
"""
from __future__ import annotations

import hashlib
import json
import random
import secrets
import time
from pathlib import Path

from core import audio, fingerprint, scenes
from core.protocol import Left, ListenResult, ListenTask, Picture, SpeakResult, SpeakTask, new_id
from core.scoring import MIN_GOLD, MIN_GOLD_ACC, PANEL, GoldRecord, Vote, counted_votes, panel_result, trusted
from station.store import Station, open_database, private_folder, transaction

HERE_S = 120                # someone is here if their page asked for work in the last two minutes
SPEAK_S = 24 * 3600         # a recording made with no signal can still arrive tomorrow
LISTEN_S = 15 * 60          # a held seat blocks a panel, so it's short
GRACE_S = 30                # an answer given just in time may still be on its way to us
AHEAD = 2                   # tasks waiting on each phone, so slow data doesn't mean waiting
GOLD_SHARE = 0.2            # known-answer rounds among trusted listeners' work
WRONG_LANGUAGE_SHARE = 0.25 # of those, how many are planted in another language
MIN_PLANTED = 3             # before missing them costs someone their trust
AUDIT_SHARE = 0.15          # passed clips a second panel hears
MIN_S, MAX_S = 5, 20        # under 5 seconds the duplicate check has too little to compare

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


class Scheduler:
    def __init__(self, folder: Path, station: Station, now=time.time, rng: random.Random | None = None):
        self.folder, self.station, self.now = private_folder(folder), station, now
        self.rng = rng or secrets.SystemRandom()
        self.path = self.folder / "validator.sqlite"
        (self.folder / "clips").mkdir(exist_ok=True)
        open_database(self.path, SCHEMA)

    def db(self):
        return transaction(self.path)

    def sound(self, clip: str) -> Path:
        return self.folder / "clips" / f"{clip}.flac"

    def trust_as_gold(self, person: str) -> None:
        """This person records with the owner beside them, so their clips become known-answer rounds."""
        with self.db() as con:
            con.execute("INSERT OR IGNORE INTO gold_speakers VALUES(?)", (person,))

    def tick(self) -> None:
        with self.db() as con:
            self._collect(con)
            self._expire(con)
            self._decide(con)
            here = [p for p in self.station.roster() if p["last_seen"] > self.now() - HERE_S]
            self.rng.shuffle(here)
            for p in here:
                if "speak" in p["roles"]:
                    self._new_rounds(con, p, here)
                if "listen" in p["roles"]:
                    self._new_seats(con, p)
        self._send()

    # --------------------------------------------------------------- results

    def _collect(self, con) -> None:
        row = con.execute("SELECT value FROM settings WHERE key='cursor'").fetchone()
        for n, r in self.station.results(int(row["value"]) if row else 0):
            if isinstance(r, Left):
                self._forget(con, r.person)
            elif isinstance(r, SpeakResult):
                self._spoken(con, r)
            else:
                self._heard(con, r)
            con.execute("INSERT INTO settings VALUES('cursor',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (n,))

    def _spoken(self, con, r: SpeakResult) -> None:
        q = con.execute("SELECT * FROM rounds WHERE task_id=? AND state='open'", (r.task_id,)).fetchone()
        if q is None:
            return
        con.execute("UPDATE rounds SET state=? WHERE task_id=?", ("answered" if r.status == "done" else r.status, r.task_id))
        if r.status != "done":
            return
        sound = self.station.clip(r.clip_id)
        if sound is None:       # deleted between recording and now
            con.execute("UPDATE rounds SET state='withdrawn' WHERE task_id=?", (r.task_id,))
            return
        status, print_, length = self._check(con, sound, r.audio_sha256)
        if status == "waiting" and con.execute("SELECT 1 FROM gold_speakers WHERE person=?", (q["speaker"],)).fetchone():
            status = "gold"
        con.execute("INSERT INTO clips(id,round,sha256,fingerprint,duration_ms,consent_version,status,at) "
                    "VALUES(?,?,?,?,?,?,?,?)", (r.clip_id, r.task_id, r.audio_sha256, print_, length,
                                                r.consent_version, status, self.now()))
        if status in ("waiting", "gold"):
            self.sound(r.clip_id).write_bytes(sound)

    def _check(self, con, sound: bytes, claimed: str) -> tuple[str, bytes | None, int | None]:
        """A station could send anything, so nothing it says about a clip is taken on trust."""
        if hashlib.sha256(sound).hexdigest() != claimed:
            return "wrong hash", None, None
        try:
            a = audio.process(sound)
            if a.problem(MIN_S, MAX_S):
                return "bad audio", None, a.duration_ms
            mine = fingerprint.fingerprint(sound)
        except audio.BadAudio:
            return "bad audio", None, None
        for old in con.execute("SELECT sha256, fingerprint FROM clips WHERE fingerprint IS NOT NULL OR sha256=?", (claimed,)):
            if old["sha256"] == claimed or fingerprint.distance(old["fingerprint"], mine) < fingerprint.SAME:
                return "duplicate", mine, a.duration_ms
        return "waiting", mine, a.duration_ms

    def _heard(self, con, r: ListenResult) -> None:
        s = con.execute("SELECT * FROM seats WHERE task_id=? AND state='open'", (r.task_id,)).fetchone()
        if s is None:
            return              # late, or the clip was withdrawn
        pick = None if r.pick is None else json.loads(s["picture_order"])[r.pick]
        con.execute("UPDATE seats SET state='answered', pick=?, language_ok=?, answer_ms=? WHERE task_id=?",
                    (pick, r.language_ok, r.answer_ms, r.task_id))

    def _forget(self, con, person: str) -> None:
        """Voices and their fingerprints go. Finished answers stay so results still add up, tied to nobody."""
        nobody = "gone" + secrets.token_hex(14)
        for c in con.execute("SELECT c.id FROM clips c JOIN rounds r ON r.task_id=c.round WHERE r.speaker=?", (person,)).fetchall():
            con.execute("UPDATE clips SET status='withdrawn', fingerprint=NULL WHERE id=?", (c["id"],))
            self.sound(c["id"]).unlink(missing_ok=True)
            for s in con.execute("SELECT task_id FROM seats WHERE clip=? AND state='open'", (c["id"],)).fetchall():
                self._close(con, s["task_id"])
        con.execute("UPDATE rounds SET state='withdrawn' WHERE speaker=? AND state='open'", (person,))
        con.execute("UPDATE rounds SET speaker=? WHERE speaker=?", (nobody, person))
        con.execute("DELETE FROM seats WHERE listener=? AND state<>'answered'", (person,))
        con.execute("UPDATE seats SET listener=? WHERE listener=?", (nobody, person))
        con.execute("DELETE FROM gold_speakers WHERE person=?", (person,))

    def _close(self, con, task_id: str) -> None:
        self.station.cancel(task_id)
        con.execute("UPDATE seats SET state='closed' WHERE task_id=?", (task_id,))

    def _expire(self, con) -> None:
        late = self.now() - GRACE_S
        for s in con.execute("SELECT task_id FROM seats WHERE state='open' AND expires_at<?", (late,)).fetchall():
            self._close(con, s["task_id"])
        con.execute("UPDATE rounds SET state='expired' WHERE state='open' AND expires_at<?", (late,))

    # ------------------------------------------------------------- decisions

    def gold(self, con, language: str) -> dict[str, GoldRecord]:
        """Known-answer record per listener, for one language: good Hausa ears say nothing about Eggon.

        Planted clips in another language are a hurdle, not a way in. Saying "that wasn't Hausa" proves nothing
        about understanding Hausa, but someone who calls them Hausa loses all trust.
        """
        out: dict[str, GoldRecord] = {}
        planted: dict[str, list[bool]] = {}
        for s in con.execute("SELECT s.*, r.target, r.language FROM seats s JOIN clips c ON c.id=s.clip JOIN rounds r "
                             "ON r.task_id=c.round WHERE purpose='gold' AND s.state='answered' AND asked=?", (language,)):
            g = out.setdefault(s["listener"], GoldRecord())
            if s["language"] != s["asked"]:
                planted.setdefault(s["listener"], []).append(s["language_ok"] == "no")
            elif s["pick"] is None or s["language_ok"] == "mixed":
                g.cant_tell += 1
            elif s["pick"] == s["target"] and s["language_ok"] == "yes":
                g.right += 1
            else:
                g.wrong += 1
        for listener, spotted in planted.items():
            if len(spotted) >= MIN_PLANTED and sum(spotted) / len(spotted) < MIN_GOLD_ACC:
                g = out[listener]
                g.right, g.wrong = 0, g.right + g.wrong
        return out

    def votes(self, con, clip: str, purpose: str) -> list[Vote]:
        return [Vote(s["listener"], s["listener"], s["pick"] is not None and s["pick"] == s["target"], s["language_ok"] == "yes")
                for s in con.execute("SELECT s.*, r.target FROM seats s JOIN clips c ON c.id=s.clip JOIN rounds r ON "
                                     "r.task_id=c.round WHERE clip=? AND purpose=? AND s.state='answered' "
                                     "ORDER BY s.given_at, s.rowid", (clip, purpose))]

    OPEN = """SELECT c.*, r.language, r.speaker FROM clips c JOIN rounds r ON r.task_id=c.round
              WHERE status='waiting' OR (status='passed' AND audit=1 AND audit_passed IS NULL)"""

    def _decide(self, con) -> None:
        gold: dict[str, dict[str, GoldRecord]] = {}
        for c in con.execute(self.OPEN).fetchall():
            g = gold.setdefault(c["language"], self.gold(con, c["language"]))
            purpose = "panel" if c["status"] == "waiting" else "audit"
            passed = panel_result(c["speaker"], self.votes(con, c["id"], purpose), g)
            if passed is None:
                continue
            if purpose == "audit":
                con.execute("UPDATE clips SET audit_passed=? WHERE id=?", (passed, c["id"]))
            else:
                con.execute("UPDATE clips SET status=?, audit=? WHERE id=?", (
                    "passed" if passed else "failed", passed and self.rng.random() < AUDIT_SHARE, c["id"]))

    # -------------------------------------------------------------- new work

    def _new_rounds(self, con, p: dict, here: list[dict]) -> None:
        open_ = con.execute("SELECT count(*) FROM rounds WHERE speaker=? AND state='open'", (p["person"],)).fetchone()[0]
        for _ in range(AHEAD - open_):
            language = self.rng.choice(p["languages"])
            is_gold = con.execute("SELECT 1 FROM gold_speakers WHERE person=?", (p["person"],)).fetchone()
            ears = sum("listen" in x["roles"] and language in x["languages"] for x in here)
            unheard = con.execute("SELECT count(*) FROM clips c JOIN rounds r ON r.task_id=c.round WHERE status='waiting' "
                                  "AND language=?", (language,)).fetchone()[0]
            if not is_gold and unheard >= max(PANEL, 3 * ears):
                continue        # don't ask for speech nobody is free to check
            while True:
                r = scenes.make_round(self.rng)
                key = hashlib.sha256("".join(sorted(s.id for s in r.scenes)).encode()).hexdigest()
                if con.execute("INSERT OR IGNORE INTO picture_sets VALUES(?)", (key,)).rowcount:
                    break
            con.execute("INSERT INTO rounds(task_id,language,pictures,target,speaker,made_at,expires_at) VALUES(?,?,?,?,?,?,?)",
                        (new_id(), language, json.dumps([vars(s) for s in r.scenes]), r.target, p["person"],
                         self.now(), self.now() + SPEAK_S))

    def _new_seats(self, con, p: dict) -> None:
        held = con.execute("SELECT count(*) FROM seats WHERE listener=? AND state='open'", (p["person"],)).fetchone()[0]
        for _ in range(AHEAD - held):
            languages = self.rng.sample(p["languages"], len(p["languages"]))
            if not any(self._seat(con, p["person"], x) for x in languages):
                return

    def _seat(self, con, person: str, language: str) -> bool:
        gold = self.gold(con, language)
        mine = gold.get(person, GoldRecord())
        clip = purpose = None
        # Newcomers start on known-answer rounds, or about 50 of their answers would go to waste.
        if mine.answered < MIN_GOLD or self.rng.random() < GOLD_SHARE:
            clip, purpose = self._gold_clip(con, person, language), "gold"
        if clip is None and trusted(mine):
            clip, purpose = self._panel_clip(con, person, language, gold)
        if clip is None:
            return False
        used = {s["picture_order"] for s in con.execute("SELECT picture_order FROM seats WHERE clip=?", (clip,))}
        while (order := json.dumps(self.rng.sample(range(6), 6))) in used and len(used) < 700:
            pass
        con.execute("INSERT INTO seats(task_id,clip,listener,purpose,asked,picture_order,given_at,expires_at) "
                    "VALUES(?,?,?,?,?,?,?,?)", (new_id(), clip, person, purpose, language, order, self.now(),
                                                self.now() + LISTEN_S))
        return True

    NEW_TO_THEM = "r.speaker<>:p AND NOT EXISTS (SELECT 1 FROM seats s WHERE s.clip=c.id AND s.listener=:p AND s.state<>'closed')"

    def _gold_clip(self, con, person: str, language: str) -> str | None:
        found = con.execute(f"SELECT c.id, r.language FROM clips c JOIN rounds r ON r.task_id=c.round WHERE "
                            f"status='gold' AND {self.NEW_TO_THEM}", {"p": person}).fetchall()
        true = [c["id"] for c in found if c["language"] == language]
        planted = [c["id"] for c in found if c["language"] != language]
        if not true:
            return None
        pool = planted if planted and self.rng.random() < WRONG_LANGUAGE_SHARE else true
        return self.rng.choice(pool)

    def _panel_clip(self, con, person: str, language: str, gold: dict) -> tuple[str | None, str | None]:
        """A random clip that still needs ears. Never your own, and never one you've heard."""
        free = []
        for c in con.execute(f"SELECT * FROM ({self.OPEN}) c JOIN rounds r ON r.task_id=c.round WHERE "
                             f"r.language=:l AND {self.NEW_TO_THEM}", {"p": person, "l": language}).fetchall():
            purpose = "panel" if c["status"] == "waiting" else "audit"
            good = len(counted_votes(c["speaker"], self.votes(con, c["id"], purpose), gold))
            held = con.execute("SELECT count(*) FROM seats WHERE clip=? AND purpose=? AND state='open'",
                               (c["id"], purpose)).fetchone()[0]
            if good + held < PANEL:
                free.append((c["id"], purpose))
        return self.rng.choice(free) if free else (None, None)

    def _send(self) -> None:
        """Hand over whatever hasn't been sent, including anything a crash left behind."""
        with self.db() as con:
            for r in con.execute("SELECT * FROM rounds WHERE sent=0 AND state='open'").fetchall():
                ok = self.station.give(SpeakTask(
                    task_id=r["task_id"], person=r["speaker"], language=r["language"], target=r["target"], min_s=MIN_S,
                    max_s=MAX_S, pictures=[Picture(**x) for x in json.loads(r["pictures"])], expires_at=r["expires_at"]))
                con.execute("UPDATE rounds SET sent=1, state=? WHERE task_id=?", ("open" if ok else "expired", r["task_id"]))
            for s in con.execute("SELECT s.*, c.sha256, r.pictures FROM seats s JOIN clips c ON c.id=s.clip JOIN rounds r "
                                 "ON r.task_id=c.round WHERE s.sent=0 AND s.state='open'").fetchall():
                pictures = json.loads(s["pictures"])
                ok = self.sound(s["clip"]).exists() and self.station.give(ListenTask(
                    task_id=s["task_id"], person=s["listener"], language=s["asked"], audio_sha256=s["sha256"],
                    pictures=[Picture(**pictures[i]) for i in json.loads(s["picture_order"])], expires_at=s["expires_at"]),
                    self.sound(s["clip"]).read_bytes())
                con.execute("UPDATE seats SET sent=1, state=? WHERE task_id=?", ("open" if ok else "closed", s["task_id"]))

    def summary(self) -> dict:
        """Counts for the owner."""
        with self.db() as con:
            out: dict = {}
            for r in con.execute("SELECT language, status, count(*) AS n FROM clips c JOIN rounds r ON r.task_id=c.round "
                                 "GROUP BY language, status"):
                out.setdefault(r["language"], {})[r["status"]] = r["n"]
            for language in out:
                out[language]["trusted_listeners"] = sum(trusted(g) for g in self.gold(con, language).values())
            return out
