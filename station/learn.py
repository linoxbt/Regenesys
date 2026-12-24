"""Where AI learns a language from the people who speak it, and is tested on what it learned.

Every heard clip is drawn for one of two uses. A lesson comes with its answer: the recording and the picture it's about.
A test clip never does: the AI hears it, sees six pictures and picks one, the same task a person gets. Only clips whose
speaker said yes are used, asked afresh every time, and a team hears which lessons to delete once a speaker changes their mind.

AI never votes. Nothing here writes a vote, and nothing in validator/ reads a test, so a team can't earn or judge anything.
Teams are let in one at a time by the owner, because they're given people's voices.
"""
from __future__ import annotations

import json
import secrets
import time

from core import scenes
from core.config import LANGUAGES
from core.protocol import new_id
from station.store import NotAllowed, link_hash, open_database, reading, transaction

EXAM_CLIPS = 20         # clips in a test. All new to that team
EXAM_S = 24 * 3600      # a test nobody finished ends then. What wasn't answered counts as wrong, so a bad start can't be thrown away
PAGE = 50               # lessons in one reply

SCHEMA = """
CREATE TABLE learners(id TEXT PRIMARY KEY, key_hash TEXT UNIQUE NOT NULL, name TEXT UNIQUE NOT NULL, languages TEXT NOT NULL,
  at REAL NOT NULL, stopped_at REAL);
CREATE TABLE handed(learner TEXT NOT NULL, clip TEXT NOT NULL, language TEXT NOT NULL, at REAL NOT NULL, PRIMARY KEY(learner, clip));
CREATE TABLE exams(id TEXT PRIMARY KEY, learner TEXT NOT NULL, language TEXT NOT NULL, lessons INTEGER NOT NULL, at REAL NOT NULL,
  ended_at REAL, right INTEGER, clips INTEGER, people_right INTEGER, people INTEGER);
CREATE UNIQUE INDEX one_exam_at_once ON exams(learner, language) WHERE ended_at IS NULL;
CREATE TABLE questions(id TEXT PRIMARY KEY, exam TEXT NOT NULL REFERENCES exams(id), clip TEXT NOT NULL, picture_order TEXT NOT NULL,
  state TEXT NOT NULL DEFAULT 'open', pick INTEGER);
CREATE INDEX questions_of ON questions(exam, state);
"""


class Learning:
    def __init__(self, station, scheduler, now=time.time):
        self.station, self.scheduler, self.now = station, scheduler, now
        self.path = scheduler.folder / "learn.sqlite"
        open_database(self.path, SCHEMA)

    def db(self):
        return transaction(self.path)

    def look(self):
        return reading(self.path)

    # ----------------------------------------------------------------- the owner

    def let_in(self, name: str, languages: list[str]) -> str:
        """Its key. Only the hash is kept. The name goes on the public chart."""
        key = "ai_" + secrets.token_urlsafe(24)
        with self.db() as con:
            if con.execute("SELECT 1 FROM learners WHERE name=?", (name,)).fetchone():
                raise ValueError("A team with that name is here already.")
            con.execute("INSERT INTO learners(id,key_hash,name,languages,at) VALUES(?,?,?,?,?)",
                        (new_id(), link_hash(key), name, json.dumps(sorted(set(languages))), self.now()))
        return key

    def stop(self, name: str) -> None:
        with self.db() as con:
            if con.execute("UPDATE learners SET stopped_at=? WHERE name=? AND stopped_at IS NULL", (self.now(), name)).rowcount != 1:
                raise ValueError("No team here has that name.")

    def teams(self) -> list[dict]:
        with self.look() as con:
            return [{"name": x["name"], "languages": json.loads(x["languages"]), "stopped": x["stopped_at"] is not None, "lessons": x["n"]}
                    for x in con.execute("SELECT l.*, (SELECT count(*) FROM handed WHERE learner=l.id) AS n FROM learners l ORDER BY at")]

    # ------------------------------------------------------------------ the team

    def who(self, key: str) -> dict:
        with self.look() as con:
            x = con.execute("SELECT * FROM learners WHERE key_hash=? AND stopped_at IS NULL", (link_hash(key),)).fetchone()
        if x is None:
            raise NotAllowed("That key doesn't open anything.")
        return dict(x) | {"languages": json.loads(x["languages"])}

    @staticmethod
    def _may(team: dict, language: str) -> None:
        if language not in team["languages"]:
            raise NotAllowed("Your key doesn't cover that language.")

    def overview(self, team: dict) -> dict:
        s, teachers = self.scheduler, self.station.teachers()
        seen = self._seen(team)
        return {"team": team["name"], "test_size": EXAM_CLIPS, "languages": {x: {
            "name": LANGUAGES[x], "lessons": len(s.for_ai(s.LESSON, teachers, x)),
            "new_test_clips": sum(c["id"] not in seen for c in s.for_ai(s.EXAM, teachers, x))} for x in team["languages"]}}

    def lessons(self, team: dict, language: str) -> dict:
        """Up to a page of lessons this team doesn't have yet, and the ones it must delete."""
        self._may(team, language)
        s, teachers = self.scheduler, self.station.teachers()
        open_ = {c["id"]: c for c in s.for_ai(s.LESSON, teachers, language)}
        with self.look() as con:
            had = {r["clip"] for r in con.execute("SELECT clip FROM handed WHERE learner=? AND language=?", (team["id"], language))}
        new = [c for i, c in open_.items() if i not in had]
        page = new[:PAGE]
        s.hand_over([c["id"] for c in page])        # first, so there's no moment when they have an answer we still check people with
        with self.db() as con:
            con.executemany("INSERT OR IGNORE INTO handed VALUES(?,?,?,?)", [(team["id"], c["id"], language, self.now()) for c in page])
        return {"lessons": [{"id": c["id"], "language": language, "seconds": round((c["duration_ms"] or 0) / 1000, 1),
                             "pictures": self._pictures(c), "answer": c["target"]} for c in page],
                "more": len(new) > len(page), "delete": sorted(had - set(open_))}

    @staticmethod
    def _pictures(c: dict, order: list[int] | None = None) -> list[dict]:
        """In words, because what's being taught is a language and not how to see."""
        all_ = [p | {"in_english": scenes.Scene(**p).describe()} for p in json.loads(c["pictures"])]
        return [all_[i] for i in order] if order else all_

    def sound(self, team: dict, name: str) -> bytes:
        """A lesson they were given, or the test question they're on."""
        s = self.scheduler
        with self.look() as con:
            lesson = con.execute("SELECT clip FROM handed WHERE learner=? AND clip=?", (team["id"], name)).fetchone()
            q = con.execute("SELECT q.clip FROM questions q JOIN exams e ON e.id=q.exam WHERE q.id=? AND e.learner=? AND q.state='open' "
                            "AND e.ended_at IS NULL", (name, team["id"])).fetchone()
        clip = (lesson or q or {"clip": ""})["clip"]
        if not s.for_ai(s.LESSON if lesson else s.EXAM, self.station.teachers(), clips=[clip]) or not s.sound(clip).exists():
            raise NotAllowed("That recording isn't available any more.")
        return s.sound(clip).read_bytes()

    # ------------------------------------------------------------------- the test

    def _seen(self, team: dict) -> set[str]:
        with self.look() as con:
            return {r["clip"] for r in con.execute("SELECT q.clip FROM questions q JOIN exams e ON e.id=q.exam WHERE e.learner=?", (team["id"],))}

    def exam(self, team: dict, language: str) -> dict:
        """Starts a test, or goes on with the one they're in."""
        self._may(team, language)
        self.close_late()
        with self.look() as con:
            now = con.execute("SELECT id FROM exams WHERE learner=? AND language=? AND ended_at IS NULL", (team["id"], language)).fetchone()
        if now:
            return self._next(now["id"])
        s, seen = self.scheduler, self._seen(team)
        fresh = [c["id"] for c in s.for_ai(s.EXAM, self.station.teachers(), language) if c["id"] not in seen]
        if len(fresh) < EXAM_CLIPS:
            raise NotAllowed(f"A test needs {EXAM_CLIPS} clips you haven't heard. There are {len(fresh)} so far.")
        name, draw = new_id(), secrets.SystemRandom()
        with self.db() as con:
            n = con.execute("SELECT count(*) FROM handed WHERE learner=? AND language=?", (team["id"], language)).fetchone()[0]
            if con.execute("INSERT OR IGNORE INTO exams(id,learner,language,lessons,at) VALUES(?,?,?,?,?)",
                           (name, team["id"], language, n, self.now())).rowcount:
                con.executemany("INSERT INTO questions(id,exam,clip,picture_order) VALUES(?,?,?,?)",
                                [(new_id(), name, c, json.dumps(draw.sample(range(6), 6))) for c in draw.sample(fresh, EXAM_CLIPS)])
            else:           # they asked twice at once
                name = con.execute("SELECT id FROM exams WHERE learner=? AND language=? AND ended_at IS NULL", (team["id"], language)).fetchone()["id"]
        return self._next(name)

    def _next(self, exam: str) -> dict:
        """The next question. A clip whose speaker has changed their mind is dropped and counts for nobody."""
        s, teachers = self.scheduler, self.station.teachers()
        with self.look() as con:
            left = con.execute("SELECT * FROM questions WHERE exam=? AND state='open' ORDER BY rowid", (exam,)).fetchall()
        have = {c["id"]: c for c in s.for_ai(s.EXAM, teachers, clips=[q["clip"] for q in left])} if left else {}
        gone = [q["id"] for q in left if q["clip"] not in have]
        with self.db() as con:
            con.executemany("UPDATE questions SET state='gone' WHERE id=? AND state='open'", [(q,) for q in gone])
        left = [q for q in left if q["id"] not in gone]
        if not left:
            return self._finish(exam)
        q, c = left[0], have[left[0]["clip"]]
        return {"exam": exam, "left": len(left), "question": {"id": q["id"], "language": c["language"],
                                                             "pictures": self._pictures(c, json.loads(q["picture_order"]))}}

    def answer(self, team: dict, question: str, pick: int | None) -> dict:
        """No word on whether it was right until the whole test is over. The same clips check people, so that would give answers away."""
        self.close_late()
        with self.db() as con:
            q = con.execute("SELECT q.*, e.ended_at FROM questions q JOIN exams e ON e.id=q.exam WHERE q.id=? AND e.learner=?", (question, team["id"])).fetchone()
            if q is None:
                raise NotAllowed("That question isn't yours.")
            if q["state"] == "open" and q["ended_at"] is None:
                con.execute("UPDATE questions SET state='answered', pick=? WHERE id=?",
                            (None if pick is None else json.loads(q["picture_order"])[pick], question))
        return self._next(q["exam"]) if q["ended_at"] is None else self._result(q["exam"])

    def close_late(self) -> None:
        with self.look() as con:
            late = [e["id"] for e in con.execute("SELECT id FROM exams WHERE ended_at IS NULL AND at<=?", (self.now() - EXAM_S,))]
        for e in late:
            self._finish(e)

    def _finish(self, exam: str) -> dict:
        """Marks it. The marks are kept as plain numbers, so they stay when a voice goes."""
        with self.look() as con:
            all_ = con.execute("SELECT * FROM questions WHERE exam=? AND state<>'gone'", (exam,)).fetchall()
        with self.scheduler.look() as con:
            truth = {c["id"]: c["target"] for c in con.execute(
                "SELECT c.id, r.target FROM clips c JOIN rounds r ON r.task_id=c.round WHERE c.id IN (SELECT value FROM json_each(?))",
                (json.dumps([q["clip"] for q in all_]),))}
        right = sum(q["state"] == "answered" and q["pick"] is not None and q["pick"] == truth.get(q["clip"]) for q in all_)
        found, heard = self.scheduler.people_on([q["clip"] for q in all_])
        with self.db() as con:
            con.execute("UPDATE exams SET ended_at=?, right=?, clips=?, people_right=?, people=? WHERE id=? AND ended_at IS NULL",
                        (self.now(), right, len(all_), found, heard, exam))
        return self._result(exam)

    def _result(self, exam: str) -> dict:
        with self.look() as con:
            e = con.execute("SELECT * FROM exams WHERE id=?", (exam,)).fetchone()
        return {"exam": exam, "left": 0, "result": {k: e[k] for k in ("right", "clips", "people_right", "people", "lessons")}}

    # ------------------------------------------------------------------ the public

    def chart(self) -> dict:
        """Every test anyone started, good or bad, and how many lessons there are. No voices, no speakers, no clip names."""
        self.close_late()
        s, teachers = self.scheduler, self.station.teachers()
        n: dict[str, int] = {}
        for c in s.for_ai(s.LESSON, teachers):
            n[c["language"]] = n.get(c["language"], 0) + 1
        with self.look() as con:
            tests = [dict(e) for e in con.execute(
                "SELECT l.name AS team, e.language, e.lessons, e.right, e.clips, e.people_right, e.people, e.ended_at AS at FROM exams e "
                "JOIN learners l ON l.id=e.learner WHERE e.ended_at IS NOT NULL AND e.clips>0 ORDER BY e.ended_at")]
        return {"test_size": EXAM_CLIPS, "languages": [{"code": x, "name": name, "lessons": n.get(x, 0),
                                                        "tests": [{k: v for k, v in t.items() if k != "language"} for t in tests if t["language"] == x]}
                                                       for x, name in LANGUAGES.items()]}
