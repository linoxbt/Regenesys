"""Hands out rounds, fills panels and decides clips. Pay is in validator/epochs.py.

Each tick: collect results, clear what ran out of time, decide full panels, then hand out new work.
Everything is saved before it's sent, so a restart mid-round neither loses nor doubles anything.

`station` is where people are: a Station in this same process, or validator/miners.py, which reaches many stations
over signed requests. Either way it's asked outside the database lock, and it can only speak for its own people.
"""
from __future__ import annotations

import hashlib
import json
import random
import secrets
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from core import audio, fingerprint, scenes
from core.config import SUBNET_CONSENT_VERSION
from core.protocol import Left, ListenResult, ListenTask, Picture, SpeakResult, SpeakTask, new_id
from core.scoring import PANEL, GoldAnswer, GoldRecord, Vote, counted_votes, gold_records, panel_result, trusted
from station.store import Station, add_columns, open_database, private_folder, transaction

HERE_S = 120                # someone is here if their page asked for work in the last two minutes
SPEAK_S = 24 * 3600         # a recording made with no signal can still arrive tomorrow
LISTEN_S = 15 * 60          # a held seat blocks a panel, so it's short
GRACE_S = 30                # an answer given just in time may still be on its way to us
AHEAD = 2                   # tasks waiting on each phone, so slow data doesn't mean waiting
GOLD_SHARE = 0.2            # known-answer rounds among trusted listeners' work
WRONG_LANGUAGE_SHARE = 0.25 # of those, how many are planted in another language
AUDIT_SHARE = 0.15          # passed clips a second panel hears
AUDIT_WAIT_S = 24 * 3600    # after that a second panel isn't coming, and the speaker is paid on the first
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
# Newer tables, added to older databases too. Coldkeys come from the chain, never from a station.
MORE = """
CREATE TABLE IF NOT EXISTS owners(person TEXT PRIMARY KEY, owner TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS to_cancel(task_id TEXT PRIMARY KEY, person TEXT NOT NULL);
"""


class Unreachable(Exception):
    """A station didn't answer, or answered nonsense. Try again later."""


class Scheduler:
    def __init__(self, folder: Path, station: Station, now=time.time, rng: random.Random | None = None):
        self.folder, self.station, self.now = private_folder(folder), station, now
        self.rng = rng or secrets.SystemRandom()
        self.path = self.folder / "validator.sqlite"
        self.known: dict[str, dict[str, GoldRecord]] | None = None      # everyone's record, kept for one tick
        (self.folder / "clips").mkdir(exist_ok=True)
        open_database(self.path, SCHEMA)
        add_columns(self.path, {}, MORE)

    def db(self):
        return transaction(self.path)

    def sound(self, clip: str) -> Path:
        return self.folder / "clips" / f"{clip}.flac"

    def trust_as_gold(self, person: str) -> None:
        """This person records with the owner beside them, so their clips become known-answer rounds."""
        with self.db() as con:
            con.execute("INSERT OR IGNORE INTO gold_speakers VALUES(?)", (person,))

    def tick(self) -> None:
        news, everyone = self._fetch(), self.station.roster()
        with self.db() as con:
            self._collect(con, news)
            self._expire(con)
            for p in everyone:
                if "owner" in p:
                    con.execute("INSERT INTO owners VALUES(?,?) ON CONFLICT(person) DO UPDATE SET owner=excluded.owner",
                                (p["person"], p["owner"]))
            self.known = {}
            self._decide(con)
            here = [p for p in everyone if p["last_seen"] > self.now() - HERE_S]
            self.rng.shuffle(here)
            for p in here:
                if "speak" in p["roles"]:
                    self._new_rounds(con, p, here)
                if "listen" in p["roles"]:
                    self._teach(con, p)
            self._draw_panels(con, [p for p in here if "listen" in p["roles"]])
            self.known = None
        self._send()

    # --------------------------------------------------------------- results

    @staticmethod
    def _cursor(source: str) -> str:
        return f"cursor:{source}" if source else "cursor"

    def _fetch(self) -> list[tuple]:
        """New results and their recordings, from every station at once so a slow one holds up nobody."""
        sources = self.station.sources()
        with self.db() as con:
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
                    got.append((source, n, r, sound))
            except Unreachable:
                pass            # what did arrive still counts, and the rest is asked for again
            return got

        if len(sources) < 2:
            return [x for s in sources for x in one(s)]
        with ThreadPoolExecutor(min(16, len(sources))) as pool:
            return [x for got in pool.map(one, sources) for x in got]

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

    def _spoken(self, con, source: str, r: SpeakResult, sound: bytes | None) -> None:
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
        status, sound, print_, length = self._check(con, sound, r.audio_sha256)
        # On the subnet results are published, so only consent that says so counts.
        if not r.consent_version or (source and r.consent_version != SUBNET_CONSENT_VERSION):
            status = "no consent"
        if status == "waiting" and con.execute("SELECT 1 FROM gold_speakers WHERE person=?", (q["speaker"],)).fetchone():
            status = "gold"
        con.execute("INSERT INTO clips(id,round,sha256,fingerprint,duration_ms,consent_version,status,at) "
                    "VALUES(?,?,?,?,?,?,?,?)", (r.clip_id, r.task_id, hashlib.sha256(sound).hexdigest(), print_, length,
                                                r.consent_version, status, self.now()))
        if status in ("waiting", "gold"):
            self.sound(r.clip_id).write_bytes(sound)

    def _check(self, con, sound: bytes, claimed: str | None) -> tuple[str, bytes, bytes | None, int | None]:
        """A station could send anything, so nothing it says about a clip is taken on trust. What goes on to listeners is
        our own re-encoding, so nothing can hide in the file."""
        if hashlib.sha256(sound).hexdigest() != claimed:
            return "wrong hash", sound, None, None
        try:
            a = audio.process(sound)
            if a.problem(MIN_S, MAX_S):
                return "bad audio", sound, None, a.duration_ms
            sound, claimed = a.flac, a.sha256
            mine = fingerprint.fingerprint(sound)
        except audio.BadAudio:
            return "bad audio", sound, None, None
        for old in con.execute("SELECT sha256, fingerprint FROM clips WHERE fingerprint IS NOT NULL OR sha256=?", (claimed,)):
            if old["sha256"] == claimed or fingerprint.distance(old["fingerprint"], mine) < fingerprint.SAME:
                return "duplicate", sound, mine, a.duration_ms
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
            self.sound(c["id"]).unlink(missing_ok=True)
            for s in con.execute("SELECT task_id FROM seats WHERE clip=? AND state='open'", (c["id"],)).fetchall():
                self._close(con, s["task_id"])
        con.execute("UPDATE rounds SET state='withdrawn' WHERE speaker=? AND state='open'", (person,))
        con.execute("UPDATE rounds SET speaker=? WHERE speaker=?", (nobody, person))
        con.execute("DELETE FROM seats WHERE listener=? AND state<>'answered'", (person,))
        con.execute("UPDATE seats SET listener=? WHERE listener=?", (nobody, person))
        con.execute("DELETE FROM gold_speakers WHERE person=?", (person,))
        con.execute("DELETE FROM owners WHERE person=?", (person,))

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
        con.execute("UPDATE clips SET audit=2 WHERE status='passed' AND audit=1 AND audit_passed IS NULL AND at<?",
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
            "WHERE purpose='gold' AND s.state='answered' AND asked=? ORDER BY s.given_at, s.rowid", (language,))]

    def votes(self, con, clip: str, purpose: str) -> list[Vote]:
        return [Vote(s["listener"], s["owner"], s["pick"] is not None and s["pick"] == s["target"], s["language_ok"] == "yes")
                for s in con.execute("SELECT s.*, r.target, coalesce(o.owner, s.listener) AS owner FROM seats s JOIN clips c ON "
                                     "c.id=s.clip JOIN rounds r ON r.task_id=c.round LEFT JOIN owners o ON o.person=s.listener "
                                     "WHERE clip=? AND purpose=? AND s.state='answered' "
                                     "ORDER BY s.given_at, s.rowid", (clip, purpose))]

    OPEN = """SELECT c.*, r.language, r.speaker, coalesce(o.owner, r.speaker) AS owner
              FROM clips c JOIN rounds r ON r.task_id=c.round LEFT JOIN owners o ON o.person=r.speaker
              WHERE status='waiting' OR (status='passed' AND audit=1 AND audit_passed IS NULL)"""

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
                con.execute("UPDATE clips SET status=?, audit=max(audit,?) WHERE id=?",
                            ("passed" if passed else "failed", again, c["id"]))

    def _fresh_ears(self, con, c, gold: dict) -> int:
        """Trusted coldkeys that could still judge this clip. Drawing a second panel that can't be filled would leave
        the speaker unpaid for good."""
        owners = {r["person"]: r["owner"] for r in con.execute("SELECT * FROM owners")}
        heard = {r["listener"] for r in con.execute("SELECT listener FROM seats WHERE clip=? AND state<>'closed'", (c["id"],))}
        used = {owners.get(x, x) for x in heard} | {c["owner"]}
        return len({owners.get(x, x) for x, record in gold.items() if trusted(record)} - used)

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

    def _teach(self, con, p: dict) -> None:
        """Known-answer clips for anyone who hasn't earned trust in a language yet, or has lost it. Their votes don't count,
        so real clips would be wasted on them."""
        held = con.execute("SELECT count(*) FROM seats WHERE listener=? AND state='open'", (p["person"],)).fetchone()[0]
        learning = [x for x in p["languages"] if not trusted(self.gold(con, x).get(p["person"]))]
        for _ in range(AHEAD - held):
            for language in self.rng.sample(learning, len(learning)):
                if clip := self._gold_clip(con, p["person"], language):
                    self._seat(con, clip, p["person"], "gold", language)
                    break

    def _draw_panels(self, con, here: list[dict]) -> None:
        """By lot, from everyone here who could judge the clip, however busy or slow they are. Giving clips to whoever is
        free first let friends who never leave and answer at once take over a cheat's panels."""
        owners = {r["person"]: r["owner"] for r in con.execute("SELECT * FROM owners")}
        for c in con.execute(self.OPEN + " ORDER BY c.at, c.rowid").fetchall():
            purpose, gold = "panel" if c["status"] == "waiting" else "audit", self.gold(con, c["language"])
            seats = con.execute("SELECT * FROM seats WHERE clip=?", (c["id"],)).fetchall()
            held = sum(s["state"] == "open" and s["purpose"] == purpose for s in seats)
            need = PANEL - held - len(counted_votes(c["owner"], self.votes(con, c["id"], purpose), gold))
            used = {owners.get(s["listener"], s["listener"]) for s in seats if s["state"] != "closed"} | {c["owner"]}
            lapsed = {s["listener"] for s in seats if s["state"] == "closed"}
            able = [p["person"] for p in here if c["language"] in p["languages"] and trusted(gold.get(p["person"]))]
            self.rng.shuffle(able)
            able.sort(key=lambda x: x in lapsed)        # someone who already let this one run out goes last
            for person in able:
                if need <= 0:
                    break
                if (owner := owners.get(person, person)) in used:
                    continue
                used.add(owner)
                need -= 1
                # Slipped in beside real work, in either order, so nobody can tell which is which.
                extra = self._gold_clip(con, person, c["language"]) if self.rng.random() * (1 - GOLD_SHARE) < GOLD_SHARE else None
                work = [(c["id"], purpose)] + ([(extra, "gold")] if extra else [])
                for clip, why in self.rng.sample(work, len(work)):
                    self._seat(con, clip, person, why, c["language"])

    def _seat(self, con, clip: str, person: str, purpose: str, language: str) -> None:
        used = {s["picture_order"] for s in con.execute("SELECT picture_order FROM seats WHERE clip=?", (clip,))}
        while (order := json.dumps(self.rng.sample(range(6), 6))) in used and len(used) < 700:
            pass
        con.execute("INSERT INTO seats(task_id,clip,listener,purpose,asked,picture_order,given_at,expires_at) "
                    "VALUES(?,?,?,?,?,?,?,?)", (new_id(), clip, person, purpose, language, order, self.now(),
                                                self.now() + LISTEN_S))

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

    def _send(self) -> None:
        """Hand over whatever hasn't been sent, including anything a crash or a dead station left behind."""
        with self.db() as con:
            rounds = con.execute("SELECT * FROM rounds WHERE sent=0 AND state='open'").fetchall()
            # A phone holds two at a time. The rest of someone's seats wait here, and their time starts when they're sent.
            seats = [s for s in con.execute(
                "SELECT s.*, c.sha256, r.pictures, row_number() OVER (PARTITION BY s.listener ORDER BY s.sent=0, s.given_at, s.rowid) "
                "AS place FROM seats s JOIN clips c ON c.id=s.clip JOIN rounds r ON r.task_id=c.round WHERE s.state='open'")
                if s["place"] <= AHEAD and s["sent"] != 1]
            con.executemany("UPDATE seats SET sent=2, expires_at=? WHERE task_id=?",        # 2 means tried, not delivered yet
                            [(self.now() + LISTEN_S, s["task_id"]) for s in seats if s["sent"] == 0])
            cancel = con.execute("SELECT * FROM to_cancel").fetchall()
        jobs = [(self._drop, c) for c in cancel] + [(self._give_round, r) for r in rounds] + [(self._give_seat, s) for s in seats]
        if len(self.station.sources()) < 2:
            for do, row in jobs:
                do(row)
        elif jobs:
            with ThreadPoolExecutor(16) as pool:
                list(pool.map(lambda job: job[0](job[1]), jobs))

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
        pictures = json.loads(s["pictures"])
        try:
            ok = self.sound(s["clip"]).exists() and self.station.give(ListenTask(
                task_id=s["task_id"], person=s["listener"], language=s["asked"], audio_sha256=s["sha256"],
                pictures=[Picture(**pictures[i]) for i in json.loads(s["picture_order"])],
                expires_at=s["expires_at"] if s["sent"] else self.now() + LISTEN_S),
                self.sound(s["clip"]).read_bytes())
        except Unreachable:
            return
        with self.db() as con:
            con.execute("UPDATE seats SET sent=1, state=? WHERE task_id=? AND state='open'",
                        ("open" if ok else "closed", s["task_id"]))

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
