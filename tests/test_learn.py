"""AI that learns from people. Everyone here is simulated, and the "language" is tones: each word is its own pitch."""
import hashlib
import importlib.util
import io
import json
import sqlite3
from pathlib import Path

import numpy as np
import pytest
import soundfile
from fastapi.testclient import TestClient
from test_app import World
from test_open import KEY, Open

from core import scenes
from station import learn
from station.web import make_app
from validator import scheduler as sched
from validator.scheduler import Scheduler

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("ai_learner", ROOT / "examples/ai_learner.py")
ai = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ai)
WORDS = [(k, v) for k, values in scenes.ATTRIBUTES.items() for v in values]
PITCH = dict(zip(WORDS, np.geomspace(200, 6000, len(WORDS))))


def synthetic_speech(scene, rng):
    """One tone for each word, in any order, by a "voice" that is never quite in tune, with some noise."""
    rate, voice, out = 16000, rng.normal(1, .004), []
    for k in rng.permutation(list(scenes.ATTRIBUTES)):
        n = int(rate * rng.uniform(.25, .4))
        out.append(np.sin(2 * np.pi * PITCH[k, scene[k]] * voice * np.arange(n) / rate) * np.hanning(n) * rng.uniform(.2, .5))
    x, f = np.concatenate(out), io.BytesIO()
    soundfile.write(f, x + rng.normal(0, .01, len(x)), rate, format="FLAC")
    return f.getvalue()


class School(Open):
    owner = {"Authorization": "Bearer " + KEY}

    def teacher(self, learn=True, language="yor"):
        a = self.start(language)
        assert self.call(a, "POST", "choices", json={"public_demo": False, "research": False, "learn": learn}).status_code == 200
        return a

    def heard(self, speaker, n, language="yor", status="passed", exam=None, found=5, **k):
        """Clips that have been through a panel. Written straight in, because test_app.py covers how they get there."""
        self.made = getattr(self, "made", 0) + 1
        rng, names, who = np.random.default_rng(self.made), [], self.person(speaker)
        with self.s.db() as con:
            for _ in range(n):
                r, c = scenes.make_round(self.s.rng), sched.new_id()
                pictures = [vars(x) for x in r.scenes]
                con.execute("INSERT INTO rounds(task_id,language,pictures,target,speaker,made_at,expires_at,state) VALUES(?,?,?,?,?,1,1,'answered')",
                            (c, language, json.dumps(pictures), r.target, who))
                sound = synthetic_speech(pictures[r.target], rng)
                row = {"id": c, "round": c, "sha256": hashlib.sha256(sound).hexdigest(), "duration_ms": 6000, "consent_version": "2.3", "status": status, "at": self.t, "exam": exam} | k
                con.execute(f"INSERT INTO clips({','.join(row)}) VALUES({','.join('?' * len(row))})", tuple(row.values()))
                for i in range(5):
                    con.execute("INSERT INTO seats(task_id,clip,listener,purpose,asked,picture_order,given_at,expires_at,state,pick,language_ok) "
                                "VALUES(?,?,?,'panel',?,'[0,1,2,3,4,5]',1,1,'answered',?,'yes')",
                                (sched.new_id(), c, f"ear{i}", language, r.target if i < found else (r.target + 1) % 6))
                self.s.sound(c).write_bytes(sound)
                names.append(c)
        return names

    def team(self, name="Ada's lab", *languages):
        r = self.web.post("/api/owner/team", json={"name": name, "languages": list(languages or ["yor"])}, headers=self.owner)
        assert r.status_code == 200, r.text
        return r.json()["key"]

    def ask(self, key, method, path, **k): return self.call(key, method, "ai/" + path, **k)
    def lessons(self, key, language="yor"): return self.ask(key, "GET", "lessons", params={"language": language}).json()
    def chart(self, language="yor"):
        self.web = TestClient(make_app(self.station, scheduler=self.s, open_doors=True, owner_key=KEY))       # its answer is kept for 20 seconds
        return next(x for x in self.web.get("/api/ai").json()["languages"] if x["code"] == language)


@pytest.fixture
def w(tmp_path):
    return School(tmp_path)


def test_ai_learns_a_language_from_its_speakers_and_the_chart_shows_it(w, tmp_path):
    """The whole loop with a real learner: a test before any lesson, lessons, and a test on clips it has never heard."""
    speakers = [w.teacher() for _ in range(4)]
    for a in speakers:
        w.heard(a, 45, exam=0), w.heard(a, 10, exam=1, found=4)
    key = w.team()
    school = ai.School(w.web, key, tmp_path / "lessons")
    before = school.test("yor", ai.Ears())
    ears, n = school.study("yor")
    after = school.test("yor", ears)
    print("before", before, "after", after)
    assert n == 180 and before["right"] == 0 and before["lessons"] == 0
    assert after["right"] >= 14 and after["clips"] == 20 and after["lessons"] == 180      # a guesser gets about 3
    assert (after["people_right"], after["people"]) == (80, 100)
    shown = w.chart()
    assert [(t["team"], t["right"]) for t in shown["tests"]] == [("Ada's lab", before["right"]), ("Ada's lab", after["right"])] and shown["lessons"] == 180
    assert set(shown["tests"][0]) == {"team", "lessons", "right", "clips", "people_right", "people", "at"}


def test_nothing_is_taught_unless_its_speaker_said_yes(w):
    no, yes = w.start("yor"), w.teacher()
    kept, taught = w.heard(no, 3, exam=0), w.heard(yes, 3, exam=0)
    key = w.team()
    page = w.lessons(key)
    assert {x["id"] for x in page["lessons"]} == set(taught)
    assert w.ask(key, "GET", "sound/" + taught[0]).content[:4] == b"fLaC" and w.ask(key, "GET", "sound/" + kept[0]).status_code == 403
    assert w.state(no)["choices"]["learn"] is False                                         # it starts at no
    w.call(yes, "POST", "choices", json={"public_demo": True, "research": False})           # an older page changes something else
    assert w.state(yes)["choices"]["learn"] is True


@pytest.mark.parametrize("how", ["no", "leave", "report"])
def test_a_speaker_who_changes_their_mind_is_forgotten_by_the_school(w, how):
    a, b = w.teacher(), w.teacher()
    mine, other = w.heard(a, 3, exam=0), w.heard(b, 1, exam=0)
    key = w.team()
    assert len(w.lessons(key)["lessons"]) == 4
    if how == "no":
        w.call(a, "POST", "choices", json={"public_demo": False, "research": False, "learn": False})
    elif how == "leave":
        w.call(a, "POST", "leave")
    else:
        with w.s.db() as con:
            con.execute("UPDATE clips SET held=1 WHERE id IN (?,?,?)", mine)
    assert w.lessons(key)["delete"] == sorted(mine)
    assert w.ask(key, "GET", "sound/" + mine[0]).status_code == 403 and w.ask(key, "GET", "sound/" + other[0]).status_code == 200


def test_a_test_clip_is_never_a_lesson_and_its_answer_is_never_told(w):
    a = w.teacher()
    lessons, tests = w.heard(a, 5, exam=0), w.heard(a, 21, exam=1)
    key = w.team()
    assert {x["id"] for x in w.lessons(key)["lessons"]} == set(lessons)
    now = w.ask(key, "POST", "test", json={"language": "yor"}).json()
    assert set(now["question"]) == {"id", "language", "pictures"} and now["question"]["id"] not in tests
    assert w.ask(key, "GET", "sound/" + tests[0]).status_code == 403                        # not by its own name either
    first = now["question"]["id"]
    now = w.ask(key, "POST", "answer", json={"question": first, "pick": 0}).json()
    assert set(now) == {"exam", "left", "question"} and now["left"] == 19                     # no word on whether it was right
    assert w.ask(key, "GET", "sound/" + first).status_code == 403
    again = w.ask(key, "POST", "answer", json={"question": first, "pick": 1}).json()
    assert again["left"] == 19 and w.ask(key, "POST", "test", json={"language": "yor"}).json() == again      # it can't be changed or restarted


def test_answers_given_to_ai_no_longer_check_people(w):
    """Clips two panels agreed on also check listeners. A team that got the answer could sell it, so that clip stops."""
    a, ear = w.teacher(), w.start("yor")
    taught, secret = w.heard(a, 1, exam=0, audit=1, audit_passed=1)[0], w.heard(a, 1, exam=1, audit=1, audit_passed=1)[0]
    for _ in range(3):
        w.s.tick()
    held = {r["clip"] for r in w.rows("SELECT clip FROM seats WHERE purpose='gold' AND state='open'")}
    assert held == {taught, secret}
    w.lessons(w.team())
    assert [r["clip"] for r in w.rows("SELECT clip FROM seats WHERE purpose='gold' AND state='open'")] == [secret]
    late = w.start("yor")
    for _ in range(3):
        w.s.tick()
    assert {r["clip"] for r in w.rows("SELECT clip FROM seats WHERE listener=? AND state='open'", w.person(late))} == {secret}
    assert w.state(ear)["step"] == "work"


@pytest.mark.parametrize("why", [{"status": "failed"}, {"status": "waiting"}, {"status": "gold"}, {"audit": 1}, {"audit": 1, "audit_passed": 0},
                                 {"held": 1}, {"retired": 1}])
def test_only_settled_clips_become_lessons(w, why):
    w.heard(w.teacher(), 2, exam=0, **why)
    assert w.lessons(w.team())["lessons"] == []


def test_ai_has_no_vote_and_no_pay(w):
    a = w.teacher()
    w.heard(a, 5, exam=0), w.heard(a, 20, exam=1)
    key = w.team()
    before = w.rows("SELECT * FROM seats ORDER BY rowid"), w.rows("SELECT id, status, audit FROM clips ORDER BY id")
    w.lessons(key)
    now = w.ask(key, "POST", "test", json={"language": "yor"}).json()
    while "result" not in now:
        now = w.ask(key, "POST", "answer", json={"question": now["question"]["id"], "pick": 3}).json()
    assert before == (w.rows("SELECT * FROM seats ORDER BY rowid"), w.rows("SELECT id, status, audit FROM clips ORDER BY id"))
    for path in ("state", "mine"):
        assert w.call(key, "GET", path).status_code == 403              # its key is nobody's account
    assert w.call(key, "POST", "answer", json={"task_id": "0" * 32, "pick": 0, "language_ok": "yes", "answer_ms": 1}).status_code == 403
    code = "".join(f.read_text() for f in (ROOT / "validator").glob("*.py"))
    assert "learn.sqlite" not in code and "station.learn" not in code


def test_a_test_nobody_finished_still_counts(w):
    a = w.teacher()
    w.heard(a, 20, exam=1)
    key = w.team()
    now = w.ask(key, "POST", "test", json={"language": "yor"}).json()
    w.ask(key, "POST", "answer", json={"question": now["question"]["id"], "pick": 0})
    assert w.chart()["tests"] == []
    w.t += learn.EXAM_S
    done = w.chart()["tests"][0]
    assert done["clips"] == 20 and done["right"] <= 1
    assert w.ask(key, "POST", "answer", json={"question": now["question"]["id"], "pick": 0}).json()["result"]["right"] == done["right"]
    r = w.ask(key, "POST", "test", json={"language": "yor"})
    assert r.status_code == 403 and "There are 0 so far" in r.json()["detail"]          # never the same clip twice


def test_a_voice_withdrawn_halfway_through_a_test_counts_for_nobody(w):
    a, b = w.teacher(), w.teacher()
    w.heard(a, 5, exam=1), w.heard(b, 15, exam=1)
    key = w.team()
    now = w.ask(key, "POST", "test", json={"language": "yor"}).json()
    w.call(a, "POST", "leave")
    while "result" not in now:
        now = w.ask(key, "POST", "answer", json={"question": now["question"]["id"], "pick": None}).json()
    assert 15 <= now["result"]["clips"] <= 16 and now["result"]["people"] == now["result"]["clips"] * 5


def test_only_teams_the_owner_let_in_hear_anything(w):
    clip = w.heard(w.teacher(), 1, exam=0)[0]
    person = w.start("yor")
    for key in ("", "x", person, KEY):
        assert w.ask(key, "GET", "lessons", params={"language": "yor"}).status_code == 403
        assert w.ask(key, "GET", "sound/" + clip).status_code == 403
    assert w.web.post("/api/owner/team", json={"name": "me", "languages": ["yor"]}, headers={"Authorization": "Bearer " + person}).status_code == 404
    key = w.team()
    assert w.ask(key, "GET", "lessons", params={"language": "fra"}).status_code == 403
    assert w.ask(w.team("Other lab"), "GET", "sound/" + clip).status_code == 403            # not until it's their lesson too
    w.lessons(key)
    assert w.web.post("/api/owner/team", json={"name": "Ada's lab", "languages": ["yor"]}, headers=w.owner).status_code == 400
    assert w.web.post("/api/owner/team/stop", json={"name": "Ada's lab"}, headers=w.owner).status_code == 200
    assert w.ask(key, "GET", "sound/" + clip).status_code == 403
    assert key not in str([tuple(r) for r in sqlite3.connect(w.s.folder / "learn.sqlite").execute("SELECT * FROM learners")])


def test_clips_are_drawn_for_teaching_or_testing_whether_they_passed_or_not(w):
    a = w.teacher()
    w.heard(a, 150), w.heard(a, 150, status="failed"), w.heard(a, 5, status="gold")
    w.s.tick()
    n = {(r["status"], r["exam"]): r["n"] for r in w.rows("SELECT status, exam, count(*) AS n FROM clips GROUP BY 1, 2")}
    assert n["gold", None] == 5 and all(30 <= n[s, 1] <= 70 for s in ("passed", "failed"))
    assert n["passed", 0] + n["passed", 1] == 150


def test_nobody_on_the_subnet_is_asked_or_taught_from(tmp_path):
    w = World(tmp_path)
    token = w.station.invite("a", ["speak"], ["ego"], "5" + "F" * 47)
    assert w.call(token, "POST", "agree", json={"adult": True, "testing": True, "learn": True}).status_code == 200
    assert w.station.teachers() == set() and w.state(token)["teaches"] is False
    assert w.web.get("/api/ai").status_code == 404                                          # and no school on that server


def test_the_speaker_sees_that_ai_is_learning_from_a_clip(w):
    a = w.teacher()
    clip = w.heard(a, 1, exam=0)[0]
    assert w.s.progress(w.person(a))[clip]["taught"] is False
    w.lessons(w.team())
    assert w.s.progress(w.person(a))[clip]["taught"] is True


def test_a_database_from_before_this_opens_and_nobody_is_taken_to_have_said_yes(tmp_path):
    w = Open(tmp_path)
    a = w.start("yor")
    for path, drop in ((w.station.path, "ALTER TABLE consents DROP COLUMN learn"), (w.station.path, "DROP TABLE passkeys"),
                       (w.s.path, "ALTER TABLE clips DROP COLUMN exam"), (w.s.path, "ALTER TABLE clips DROP COLUMN shared_at")):
        con = sqlite3.connect(path)
        con.execute(drop), con.commit(), con.close()
    again = Open(tmp_path)
    assert again.state(a)["choices"]["learn"] is False and again.station.teachers() == set()
    again.s.tick()
    assert isinstance(again.s, Scheduler)
