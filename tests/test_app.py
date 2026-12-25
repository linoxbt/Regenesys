"""The app from invite to decided clip. Everyone here is simulated and every sound is a synthetic tone."""
import asyncio
import io
import json
import random
from pathlib import Path

import numpy as np
import pytest
import soundfile
from fastapi.testclient import TestClient

from core import fingerprint, scoring
from station.store import Station
from station.web import make_app
from validator import scheduler as sched
from validator.scheduler import Scheduler


def synthetic_tune(seed, seconds=6.0, gain=0.3):
    """A random melody. Two seeds sound nothing alike."""
    rng, t = np.random.default_rng(seed), np.arange(int(16000 * 0.2)) / 16000
    notes = [sum(np.sin(2 * np.pi * f * t) for f in rng.uniform(150, 3000, 3)) / 3 for _ in range(int(seconds / 0.2))]
    out = io.BytesIO()
    soundfile.write(out, gain * np.concatenate(notes), 16000, format="WAV")
    return out.getvalue()


class World:
    def __init__(self, folder, seed=1):
        self.t, self.sounds = 1_000_000.0, 0
        self.station = Station(folder / "station", now=lambda: self.t)
        self.s = Scheduler(folder / "validator", self.station, now=lambda: self.t, rng=random.Random(seed))
        self.web = TestClient(make_app(self.station))
        self.folder = folder

    def person(self, token): return self.station.id_of(token)

    def call(self, token, method, path, **k):
        return self.web.request(method, "/api/" + path, headers={"Authorization": "Bearer " + token}, **k)

    def state(self, token): return self.call(token, "GET", "state").json()

    def join(self, label="x", roles=("speak",), languages=("ego",), agree=True):
        token = self.station.invite(label, list(roles), list(languages))
        if agree:
            assert self.call(token, "POST", "agree", json={"adult": True, "testing": True}).status_code == 200
        return token

    def speak(self, token, sound=None):
        task = self.state(token)["speak"]["task"]
        self.sounds += 1
        r = self.call(token, "POST", f"clip/{task['task_id']}", content=sound or synthetic_tune(self.sounds))
        return task, r

    def truth(self, task_id):
        """What only the validator knows about a listen task."""
        with self.s.db() as con:
            return dict(con.execute("SELECT s.*, r.target, r.language, r.speaker, c.status FROM seats s JOIN clips c ON "
                                    "c.id=s.clip JOIN rounds r ON r.task_id=c.round WHERE s.task_id=?", (task_id,)).fetchone())

    def listen(self, token, honest=True, says=None):
        task = self.state(token)["listen"]["task"]
        if task is None:
            return None
        t = self.truth(task["task_id"])
        assert self.call(token, "GET", f"sound/{task['task_id']}").status_code == 200
        right = json.loads(t["picture_order"]).index(t["target"])
        same = t["language"] == t["asked"]
        r = self.call(token, "POST", "answer", json={
            "task_id": task["task_id"], "pick": (right if honest else (right + 1) % 6), "answer_ms": 5,
            "language_ok": says or ("yes" if same or not honest else "no")})
        assert r.status_code == 200
        return t

    def rows(self, sql, *a):
        with self.s.db() as con:
            return [dict(r) for r in con.execute(sql, a)]

    def qualify(self, listeners, gold=14, extra=None):
        """Known-answer clips first, then every listener works through ten of them."""
        for language, n in (("ego", gold), (extra, 8 if extra else 0)):
            if n:
                g = self.join("recorder", languages=(language,))
                self.s.trust_as_gold(self.person(g))
            for _ in range(n):
                self.s.tick()
                assert self.speak(g)[1].status_code == 200
        for _ in range(scoring.MIN_GOLD):
            self.s.tick()
            for x in listeners:
                assert self.listen(x)["purpose"] == "gold"

    def drain(self, listeners):
        """Finish leftover known-answer tasks, so everyone is free for what comes next."""
        while any([self.listen(x) for x in listeners]):
            pass
        self.s.tick()


@pytest.fixture(autouse=True)
def known_answers_come_at_once(monkeypatch):
    """The clock stands still in most tests, so the random wait before a known-answer clip is off unless a test wants it."""
    monkeypatch.setattr(sched, "GOLD_DELAY_S", 0)


@pytest.fixture
def world(tmp_path):
    return World(tmp_path)


def finish(w, listeners, dishonest=(), pending="status='waiting'", rounds=40):
    """Keep listening until nothing is pending."""
    for _ in range(rounds):
        w.s.tick()
        if pending and not w.rows(f"SELECT 1 FROM clips WHERE {pending}"):
            return
        for x in listeners:
            w.listen(x, honest=x not in dishonest)
    assert not pending, "clips were never decided"


# ------------------------------------------------------------ whole rounds

def test_a_clip_five_strangers_understand_passes_and_one_they_dont_fails(world, monkeypatch):
    monkeypatch.setattr(sched, "GOLD_SHARE", 0.0)
    ears = [world.join(f"l{i}", roles=("listen",)) for i in range(6)]
    world.qualify(ears), world.drain(ears)
    a = world.join("speaker")
    world.s.tick()
    world.speak(a)
    finish(world, ears)
    assert [c["status"] for c in world.rows("SELECT * FROM clips WHERE status<>'gold'")] == ["passed"]
    world.speak(a)
    finish(world, ears, dishonest=ears[:3])
    assert sorted(c["status"] for c in world.rows("SELECT * FROM clips WHERE status<>'gold'")) == ["failed", "passed"]


def test_speaker_never_judges_their_own_clip_and_nobody_hears_one_twice(world):
    both = [world.join(f"b{i}", roles=("speak", "listen")) for i in range(7)]
    world.qualify(both)
    for x in both:
        world.speak(x)
    finish(world, both, pending=None, rounds=12)
    seats = world.rows("SELECT s.*, r.speaker FROM seats s JOIN clips c ON c.id=s.clip JOIN rounds r ON r.task_id=c.round "
                       "WHERE s.state<>'closed'")
    assert len(seats) > 100 and all(s["listener"] != s["speaker"] for s in seats)
    assert len({(s["clip"], s["listener"]) for s in seats}) == len(seats)
    assert all(world.rows("SELECT count(*) AS n FROM seats WHERE clip=? AND purpose='panel' AND state='answered'",
                          c["id"])[0]["n"] == 5 for c in world.rows("SELECT id FROM clips WHERE status='passed'"))


def test_newcomers_cannot_judge_real_clips_until_known_answers_say_so(world):
    a, new = world.join("speaker"), world.join("new", roles=("listen",))
    world.s.tick()
    world.speak(a)
    for _ in range(3):
        world.s.tick()
    assert world.state(new)["listen"]["task"] is None      # no known-answer clips exist, so no work


def test_someone_who_keeps_missing_known_answers_never_gets_a_vote(world):
    good, bad = world.join("g", roles=("listen",)), world.join("b", roles=("listen",))
    g = world.join("recorder")
    world.s.trust_as_gold(world.station.id_of(g))
    for _ in range(14):
        world.s.tick(), world.speak(g)
    for _ in range(12):
        world.s.tick()
        world.listen(good), world.listen(bad, honest=False)
    a = world.join("speaker")
    world.s.tick(), world.speak(a)
    for _ in range(4):
        world.s.tick()
        world.listen(good), world.listen(bad, honest=False)
    voters = {s["listener"] for s in world.rows("SELECT * FROM seats WHERE purpose='panel'")}
    assert voters == {world.station.id_of(good)}


def test_yes_to_everything_loses_trust_even_with_every_picture_right(world, monkeypatch):
    honest, yes = (world.join(x, roles=("listen",)) for x in "ab")
    world.qualify([honest, yes], gold=24, extra="hau")
    for _ in range(6):          # until ten were in Eggon
        world.s.tick()
        world.listen(honest), world.listen(yes, says="yes")
    monkeypatch.setattr(sched, "GOLD_SHARE", 0.5)            # a known-answer clip beside every real one
    monkeypatch.setattr(sched, "WRONG_LANGUAGE_SHARE", 1.0)
    a = world.join("speaker")
    for _ in range(4):
        world.s.tick(), world.speak(a), world.s.tick()
        for _ in range(2):
            world.listen(honest), world.listen(yes, says="yes")
    planted = world.rows("SELECT * FROM seats s JOIN clips c ON c.id=s.clip JOIN rounds r ON r.task_id=c.round "
                         "WHERE r.language<>s.asked AND s.state='answered' AND s.listener=?", world.station.id_of(yes))
    assert len(planted) >= scoring.MIN_PLANTED
    with world.s.db() as con:
        gold = world.s.gold(con, "ego")
    assert scoring.trusted(gold[world.station.id_of(honest)]) and not scoring.trusted(gold[world.station.id_of(yes)])


def test_spotting_eggon_does_not_earn_trust_in_hausa(world, monkeypatch):
    monkeypatch.setattr(sched, "WRONG_LANGUAGE_SHARE", 1.0)
    x = world.join("x", roles=("listen",), languages=("hau",))
    for language, n in (("ego", 13), ("hau", 1)):
        g = world.join(language, languages=(language,))
        world.s.trust_as_gold(world.station.id_of(g))
        for _ in range(n):
            world.s.tick(), world.speak(g)
    for _ in range(13):
        world.s.tick(), world.listen(x)
    with world.s.db() as con:
        assert world.s.gold(con, "hau")[world.station.id_of(x)].right <= 1


def test_trust_in_one_language_is_not_trust_in_another(world):
    x = world.join("x", roles=("listen",), languages=("ego", "hau"))
    world.qualify([x])
    world.s.tick()
    with world.s.db() as con:
        assert scoring.trusted(world.s.gold(con, "ego").get(world.station.id_of(x)))
        assert not scoring.trusted(world.s.gold(con, "hau").get(world.station.id_of(x)))


def test_eggon_and_hausa_run_side_by_side(world):
    """People who know both hear each clip under its own language, and only trusted Hausa ears decide Hausa clips."""
    ears = [world.join(f"l{i}", roles=("listen",), languages=("ego", "hau")) for i in range(6)]
    only_eggon = world.join("e", roles=("listen",))
    for language in ("ego", "hau"):
        g = world.join(language, languages=(language,))
        world.s.trust_as_gold(world.station.id_of(g))
        for _ in range(16):
            world.s.tick(), world.speak(g)
    for language in ("ego", "hau"):
        a = world.join("speaker " + language, languages=(language,))
        world.s.tick()
        assert world.state(a)["speak"]["task"]["language"] == language
        world.speak(a)
    finish(world, [*ears, only_eggon], rounds=60)
    assert {k: v["passed"] for k, v in world.s.summary().items()} == {"ego": 1, "hau": 1}
    votes = world.rows("SELECT s.*, r.language FROM seats s JOIN clips c ON c.id=s.clip JOIN rounds r ON r.task_id=c.round "
                       "WHERE purpose='panel'")
    assert all(v["asked"] == v["language"] for v in votes)
    assert world.station.id_of(only_eggon) not in {v["listener"] for v in votes if v["language"] == "hau"}


def test_panels_are_drawn_from_everyone_not_from_whoever_is_free_first(world, monkeypatch):
    """Friends who never left and answered at once once got half the seats on a cheat's panels, with 30% of the listeners."""
    monkeypatch.setattr(sched, "GOLD_SHARE", 0.0)
    monkeypatch.setattr(sched, "HAND", 2)
    ears = [world.join(f"l{i}", roles=("listen",)) for i in range(5)]
    world.qualify(ears), world.drain(ears)
    a = world.join("speaker")
    for _ in range(3):
        world.s.tick(), world.speak(a)
    world.s.tick()              # nobody has answered anything, so everyone is busy, and still in every draw
    assert [r["n"] for r in world.rows("SELECT count(*) AS n FROM seats WHERE purpose='panel' GROUP BY clip")] == [5, 5, 5]
    for x in ears:              # but a phone never holds more than its hand
        me = world.person(x)
        with world.station.db() as con:
            assert con.execute("SELECT count(*) FROM tasks WHERE person=? AND status='open'", (me,)).fetchone()[0] == 2
    world.t += 600
    world.listen(ears[0]), world.s.tick()
    late = world.rows("SELECT expires_at FROM seats WHERE listener=? AND state='open' ORDER BY rowid DESC", world.person(ears[0]))
    assert late[0]["expires_at"] == world.t + sched.LISTEN_S        # the clock starts when their phone gets it


def test_a_panel_member_who_lets_it_lapse_is_replaced_by_someone_new(world, monkeypatch):
    monkeypatch.setattr(sched, "GOLD_SHARE", 0.0)
    ears = [world.join(f"l{i}", roles=("listen",)) for i in range(6)]
    world.qualify(ears), world.drain(ears)
    a = world.join("speaker")
    world.s.tick(), world.speak(a), world.s.tick()
    spare, = {world.person(x) for x in ears} - {s["listener"] for s in world.rows("SELECT listener FROM seats WHERE purpose='panel'")}
    idle = next(x for x in ears if world.person(x) != spare)
    for x in ears:
        if x != idle:
            world.listen(x)
    world.t += sched.LISTEN_S + sched.GRACE_S + 1
    for x in ears:
        world.state(x)          # everyone's page is still open
    world.s.tick()
    seat, = world.rows("SELECT listener FROM seats WHERE purpose='panel' AND state='open'")
    assert seat["listener"] == spare


def test_audited_clips_get_a_second_panel_of_different_people(world, monkeypatch):
    monkeypatch.setattr(sched, "AUDIT_SHARE", 1.0)
    ears = [world.join(f"l{i}", roles=("listen",)) for i in range(10)]
    world.qualify(ears)
    a = world.join("speaker")
    world.s.tick(), world.speak(a)
    finish(world, ears, pending="status='waiting' OR (status='passed' AND audit_passed IS NULL)")
    c, = world.rows("SELECT * FROM clips WHERE status='passed'")
    by = {p: {s["listener"] for s in world.rows("SELECT * FROM seats WHERE clip=? AND purpose=? AND state='answered'", c["id"], p)}
          for p in ("panel", "audit")}
    assert c["audit_passed"] == 1 and len(by["panel"]) == len(by["audit"]) == 5 and not by["panel"] & by["audit"]


# ------------------------------------------------------------------- leaks

def test_listener_reply_is_identical_in_shape_for_known_answer_and_real_clips(world):
    ears = [world.join(f"l{i}", roles=("listen",)) for i in range(6)]
    world.qualify(ears, gold=30)
    a = world.join("speaker")
    shapes = {}
    for _ in range(12):
        world.s.tick()
        if world.state(a)["speak"]["task"]:
            world.speak(a)
        for x in ears:
            s = world.state(x)
            if task := s["listen"]["task"]:
                t = world.truth(task["task_id"])
                text = json.dumps(s)
                assert not any(str(t[k]) in text for k in ("clip", "speaker", "listener"))
                shapes.setdefault(t["purpose"], set()).add((tuple(task), tuple(s), len(task["pictures"])))
                world.listen(x)
    assert {"gold", "panel"} <= set(shapes) and len(set.union(*shapes.values())) == 1
    assert next(iter(shapes["gold"]))[0] == ("task_id", "language", "pictures")


def test_each_listener_sees_the_pictures_in_their_own_order(world, monkeypatch):
    monkeypatch.setattr(sched, "GOLD_SHARE", 0.0)
    ears = [world.join(f"l{i}", roles=("listen",)) for i in range(6)]
    world.qualify(ears)
    world.drain(ears)
    a = world.join("speaker")
    world.s.tick(), world.speak(a), world.s.tick()
    orders = [s["picture_order"] for s in world.rows("SELECT s.* FROM seats s JOIN clips c ON c.id=s.clip WHERE purpose='panel'")]
    assert len(orders) == 5 == len(set(orders))


def test_wrong_and_right_answers_get_the_same_reply(world):
    ears = [world.join(f"l{i}", roles=("listen",)) for i in range(2)]
    g = world.join("recorder")
    world.s.trust_as_gold(world.station.id_of(g))
    world.s.tick(), world.speak(g), world.s.tick()
    replies = []
    for x, shift in zip(ears, (0, 1)):
        task = world.state(x)["listen"]["task"]
        t = world.truth(task["task_id"])
        pick = (json.loads(t["picture_order"]).index(t["target"]) + shift) % 6
        r = world.call(x, "POST", "answer", json={"task_id": task["task_id"], "pick": pick, "language_ok": "yes", "answer_ms": 1})
        replies.append((r.status_code, r.content))
    assert replies[0] == replies[1]


def test_nobody_can_open_or_answer_someone_elses_task(world):
    a, b = world.join("a"), world.join("b")
    world.s.tick()
    task = world.state(a)["speak"]["task"]["task_id"]
    assert world.call(b, "POST", f"clip/{task}", content=synthetic_tune(1)).status_code == 403
    assert world.call(b, "POST", "skip", json={"task_id": task}).status_code == 403
    assert world.call(b, "GET", f"sound/{task}").status_code == 403
    assert world.call("guess", "GET", "state").status_code == 403


@pytest.mark.parametrize("bad", ["..%2f..%2fstation.sqlite", "x" * 32, "A" * 32, "1" * 31])
def test_odd_ids_are_refused(world, bad):
    a = world.join("a")
    assert world.call(a, "GET", f"sound/{bad}").status_code in (400, 403, 404)


@pytest.mark.parametrize("body", [{"pick": 6}, {"pick": -1}, {"pick": True}, {"language_ok": "maybe"}, {"extra": 1}])
def test_malformed_answers_are_refused(world, body):
    a = world.join("a", roles=("listen",))
    full = {"task_id": "0" * 32, "pick": 1, "language_ok": "yes", "answer_ms": 1, **body}
    assert world.call(a, "POST", "answer", json=full).status_code == 400


# --------------------------------------------------- consent and deleting

def test_no_task_before_consent(world):
    a = world.join("a", agree=False)
    world.s.tick()
    assert world.state(a)["step"] == "consent" and world.rows("SELECT * FROM rounds") == []
    assert world.call(a, "POST", "agree", json={"adult": False, "testing": True}).status_code == 400
    assert world.state(a)["step"] == "consent"


def test_link_key_is_not_stored(world):
    token = world.join("a")
    assert token.encode() not in (world.folder / "station" / "station.sqlite").read_bytes()


def test_deleting_removes_every_copy_of_the_voice(world, monkeypatch):
    monkeypatch.setattr(sched, "GOLD_SHARE", 0.0)
    ears = [world.join(f"l{i}", roles=("listen",)) for i in range(6)]
    world.qualify(ears)
    world.drain(ears)
    a = world.join("speaker")
    who = world.station.id_of(a)
    world.s.tick(), world.speak(a), world.s.tick()
    clip, = world.rows("SELECT * FROM clips WHERE status='waiting'")
    listening = [s["task_id"] for s in world.rows("SELECT * FROM seats WHERE clip=?", clip["id"])]
    copies = [world.station.recorded(clip["id"]), world.s.sound(clip["id"]), *map(world.station.to_hear, listening)]
    assert len(copies) == 7 and all(c.exists() for c in copies)
    assert world.call(a, "POST", "leave").status_code == 200
    world.s.tick()
    assert not any(c.exists() for c in copies)
    after, = world.rows("SELECT * FROM clips WHERE id=?", clip["id"])
    assert after["status"] == "withdrawn" and after["fingerprint"] is None
    assert world.state(a)["step"] == "left" and world.rows("SELECT * FROM rounds WHERE speaker=?", who) == []
    assert world.call(a, "POST", "agree", json={"adult": True, "testing": True}).status_code == 403


def test_a_listener_can_leave_without_changing_finished_results(world):
    ears = [world.join(f"l{i}", roles=("listen",)) for i in range(5)]
    world.qualify(ears)
    a = world.join("speaker")
    world.s.tick(), world.speak(a)
    finish(world, ears)
    who = world.station.id_of(ears[0])
    world.call(ears[0], "POST", "leave")
    world.s.tick()
    assert world.rows("SELECT * FROM seats WHERE listener=?", who) == []
    c, = world.rows("SELECT c.*, r.speaker FROM clips c JOIN rounds r ON r.task_id=c.round WHERE status='passed'")
    with world.s.db() as con:       # recounting from raw votes still gives the same answer
        assert scoring.panel_result(c["speaker"], world.s.votes(con, c["id"], "panel"), world.s.gold(con, "ego")) is True


def test_leaving_between_recording_and_collection_keeps_nothing(world):
    a = world.join("a")
    world.s.tick(), world.speak(a)
    world.call(a, "POST", "leave")
    world.s.tick()
    assert world.rows("SELECT * FROM clips") == [] and not list((world.folder / "validator" / "clips").iterdir())


# ------------------------------------------------- bad networks and restarts

def test_repeated_upload_makes_one_clip(world):
    a = world.join("a")
    world.s.tick()
    task, r = world.speak(a)
    again = world.call(a, "POST", f"clip/{task['task_id']}", content=synthetic_tune(99))
    assert r.status_code == again.status_code == 200
    world.s.tick()
    assert len(world.rows("SELECT * FROM clips")) == 1


def test_bad_recording_can_be_tried_again(world):
    a = world.join("a")
    world.s.tick()
    task, r = world.speak(a, synthetic_tune(1, seconds=2))
    assert r.status_code == 422 and "at least 5" in r.json()["detail"]
    assert world.state(a)["speak"]["task"]["task_id"] == task["task_id"]
    assert world.speak(a)[1].status_code == 200


def test_late_answer_is_ignored_and_the_seat_goes_to_someone_else(world, monkeypatch):
    monkeypatch.setattr(sched, "GOLD_SHARE", 0.0)
    ears = [world.join(f"l{i}", roles=("listen",)) for i in range(6)]
    world.qualify(ears)
    world.drain(ears)
    a = world.join("speaker")
    world.s.tick(), world.speak(a), world.s.tick()
    seat = world.rows("SELECT * FROM seats WHERE purpose='panel' AND state='open'")[0]
    slow = next(x for x in ears if world.station.id_of(x) == seat["listener"])
    world.t += sched.LISTEN_S + 1
    r = world.call(slow, "POST", "answer", json={"task_id": seat["task_id"], "pick": 0, "language_ok": "yes", "answer_ms": 1})
    assert r.status_code == 200
    world.t += sched.GRACE_S
    for x in ears:
        if x != slow:
            world.state(x)
    world.s.tick()
    assert world.rows("SELECT * FROM seats WHERE task_id=?", seat["task_id"])[0]["state"] == "closed"
    assert not world.station.to_hear(seat["task_id"]).exists()
    finish(world, [x for x in ears if x != slow])
    assert world.rows("SELECT status FROM clips WHERE id=?", seat["clip"])[0]["status"] == "passed"


def test_a_whole_panel_timing_out_does_not_strand_the_clip(world, monkeypatch):
    monkeypatch.setattr(sched, "GOLD_SHARE", 0.0)
    ears = [world.join(f"l{i}", roles=("listen",)) for i in range(5)]
    world.qualify(ears), world.drain(ears)
    a = world.join("speaker")
    world.s.tick(), world.speak(a), world.s.tick()
    world.t += sched.LISTEN_S + sched.GRACE_S + 1
    for x in ears:
        world.state(x)
    finish(world, ears)
    assert world.rows("SELECT status FROM clips WHERE status<>'gold'")[0]["status"] == "passed"


def test_restart_between_saving_and_sending_loses_and_doubles_nothing(world, monkeypatch):
    a = world.join("a")
    monkeypatch.setattr(Scheduler, "_send", lambda self: (_ for _ in ()).throw(RuntimeError("power cut")))
    with pytest.raises(RuntimeError):
        world.s.tick()
    monkeypatch.undo()
    assert world.state(a)["speak"]["task"] is None
    world.s = Scheduler(world.folder / "validator", world.station, now=lambda: world.t, rng=random.Random(2))
    world.s.tick()
    assert world.state(a)["speak"]["task"] and len(world.rows("SELECT * FROM rounds")) == sched.AHEAD


def test_a_crash_while_collecting_counts_nothing_twice(world, monkeypatch):
    a = world.join("a")
    world.s.tick(), world.speak(a)
    monkeypatch.setattr(Scheduler, "_decide", lambda *_: (_ for _ in ()).throw(RuntimeError("power cut")))
    with pytest.raises(RuntimeError):
        world.s.tick()
    monkeypatch.undo()
    assert world.rows("SELECT * FROM clips") == []
    world.s.tick()
    assert len(world.rows("SELECT * FROM clips")) == 1


def test_people_who_closed_the_page_are_not_given_seats(world):
    world.join("gone")
    world.t += sched.HERE_S + 1
    world.s.tick()
    assert world.rows("SELECT * FROM rounds") == []


# --------------------------------------------------------------- cheating

@pytest.mark.parametrize("change", [lambda s: synthetic_tune(5), lambda s: synthetic_tune(5, gain=0.1)])
def test_same_recording_sent_twice_is_caught(world, change):
    a, b = world.join("a"), world.join("b")
    world.s.tick()
    world.speak(a, synthetic_tune(5)), world.s.tick()
    world.speak(b, change(None)), world.s.tick()
    assert sorted(c["status"] for c in world.rows("SELECT * FROM clips")) == ["duplicate", "waiting"]


def test_different_recordings_are_not_called_duplicates():
    prints = [fingerprint.fingerprint(synthetic_tune(i, 7)) for i in range(12)]
    assert not any(fingerprint.copied(p, prints[:i]) for i, p in enumerate(prints))
    assert min(fingerprint.distance(a, b) for i, a in enumerate(prints) for b in prints[:i]) > fingerprint.SAME


def test_station_that_swaps_the_audio_is_caught(world):
    a = world.join("a")
    world.s.tick(), world.speak(a)
    f, = (world.folder / "station" / "recorded").iterdir()
    f.write_bytes(synthetic_tune(77))
    world.s.tick()
    assert world.rows("SELECT status FROM clips")[0]["status"] == "wrong hash"


def test_no_picture_set_is_ever_reused(world):
    a = world.join("a")
    for _ in range(30):
        world.s.tick()
        world.call(a, "POST", "skip", json={"task_id": world.state(a)["speak"]["task"]["task_id"]})
    sets = [frozenset(map(lambda p: json.dumps(p, sort_keys=True), json.loads(r["pictures"]))) for r in world.rows("SELECT * FROM rounds")]
    assert len(sets) >= 30 and len(set(sets)) == len(sets)


def test_speakers_wait_when_nobody_is_free_to_listen(world):
    people = [world.join(f"s{i}") for i in range(12)]
    for _ in range(3):
        world.s.tick()
        for p in people:
            if world.state(p)["speak"]["task"]:
                world.speak(p)
    world.s.tick()
    before = len(world.rows("SELECT * FROM rounds"))
    world.s.tick()
    assert len(world.rows("SELECT * FROM rounds")) == before


def test_fast_copy_check_agrees_with_the_plain_one():
    rng = np.random.default_rng(1)
    noise = lambda n: rng.integers(0, 2**32, n, dtype=np.uint64).astype("<u4")  # noqa: E731
    old = [noise(int(rng.integers(5, 150))) for _ in range(60)]
    for i in range(60):
        base = old[int(rng.integers(60))][int(rng.integers(0, 6)):] if i % 2 else noise(int(rng.integers(5, 150)))
        flips = ((rng.random((len(base), 32)) < rng.choice([0.05, 0.2, 0.22, 0.24])) * (1 << np.arange(32, dtype=np.uint64))).sum(1)
        mine = (base ^ flips.astype("<u4")).tobytes()
        assert fingerprint.copied(mine, [o.tobytes() for o in old], at_once=25) == (
            min(fingerprint.distance(o.tobytes(), mine) for o in old) < fingerprint.SAME)


def test_two_copies_arriving_together_are_caught(world):
    a, b = world.join("a"), world.join("b")
    world.s.tick()
    world.speak(a, synthetic_tune(5)), world.speak(b, synthetic_tune(5)), world.s.tick()
    assert sorted(c["status"] for c in world.rows("SELECT * FROM clips")) == ["duplicate", "waiting"]


# ------------------------------------------------ deleting that can't be cut short

def broken_disk(monkeypatch):
    real = Path.unlink
    monkeypatch.setattr(Path, "unlink", lambda self, missing_ok=False: (_ for _ in ()).throw(OSError("disk"))
                        if self.suffix == ".flac" else real(self, missing_ok=missing_ok))


def voices(world):
    return [f for f in world.folder.rglob("*") if f.suffix in (".flac", ".part")]


def test_delete_cut_short_is_finished_later(world, monkeypatch):
    """It used to be marked done first. If the file then stayed, pressing delete again did nothing."""
    a = world.join("a")
    world.s.tick(), world.speak(a), world.s.tick()
    assert len(voices(world)) == 2
    with monkeypatch.context() as m:
        broken_disk(m)
        assert world.call(a, "POST", "leave").status_code == 200
        world.s.tick()
        assert len(voices(world)) == 2
    assert world.call(a, "POST", "leave").status_code == 200        # they press it again
    world.s.tick()
    assert voices(world) == []


def test_restart_finishes_a_delete_and_clears_stray_files(world, monkeypatch):
    a = world.join("a")
    world.s.tick(), world.speak(a), world.s.tick()
    with monkeypatch.context() as m:
        broken_disk(m)
        world.call(a, "POST", "leave"), world.s.tick()
    for stray in ("station/recorded", "station/to_hear", "validator/clips"):
        (world.folder / stray / ("0" * 32 + ".flac")).write_bytes(b"left by a crash")
    again = Station(world.folder / "station", now=lambda: world.t)
    Scheduler(world.folder / "validator", again, now=lambda: world.t).tick()
    assert voices(world) == []


def test_voices_of_someone_whose_station_went_quiet_are_deleted(world):
    """They may have asked for it, and the message never reached us."""
    a = world.join("a")
    world.s.tick(), world.speak(a), world.s.tick()
    clip, = world.rows("SELECT id FROM clips")
    gone, world.station.roster = world.station.roster, lambda: []
    world.t += sched.VOICE_KEEP_S - 10
    world.s.tick()
    world.t += 20
    world.s.tick()
    assert not world.s.sound(clip["id"]).exists() and world.rows("SELECT status FROM clips") == [{"status": "withdrawn"}] and gone


# ------------------------------------------------------- one bad thing stops nothing else

def test_damaged_file_stops_only_its_own_clip(world, monkeypatch):
    """One used to stop every send queued behind it, on every tick."""
    monkeypatch.setattr(sched, "GOLD_SHARE", 0.0)
    ears = [world.join(f"l{i}", roles=("listen",)) for i in range(6)]
    world.qualify(ears), world.drain(ears)
    a, b = world.join("a"), world.join("b")
    world.s.tick(), world.speak(a), world.speak(b)
    monkeypatch.setattr(Scheduler, "_send", lambda self: None)
    world.s.tick()
    monkeypatch.undo()
    monkeypatch.setattr(sched, "GOLD_SHARE", 0.0)
    bad, good = (c["id"] for c in world.rows("SELECT id FROM clips WHERE status='waiting' ORDER BY rowid"))
    world.s.sound(bad).write_bytes(b"rotten")
    finish(world, ears)
    assert {c["id"]: c["status"] for c in world.rows("SELECT * FROM clips WHERE status<>'gold'")} == {bad: "damaged", good: "passed"}


def test_clip_nobody_comes_to_hear_is_let_go_and_its_speaker_can_go_on(world, monkeypatch):
    ears = [world.join(f"l{i}", roles=("listen",)) for i in range(3)]        # five are needed
    world.qualify(ears), world.drain(ears)
    a = world.join("a")
    world.s.tick(), world.speak(a)
    for _ in range(4):
        world.s.tick(), [world.listen(x) for x in ears]
    clip, = world.rows("SELECT * FROM clips WHERE status='waiting'")
    world.t += sched.CLIP_WAIT_S + 1
    world.s.tick()
    assert world.rows("SELECT status FROM clips WHERE id=?", clip["id"]) == [{"status": "unheard"}]
    assert not world.s.sound(clip["id"]).exists()


def test_second_panel_gets_its_day_even_for_an_old_clip(world, monkeypatch):
    """The wait was counted from the recording, so a clip that took a day to be heard skipped its second panel."""
    monkeypatch.setattr(sched, "AUDIT_SHARE", 1.0)
    monkeypatch.setattr(sched, "GOLD_SHARE", 0.0)
    ears = [world.join(f"l{i}", roles=("listen",)) for i in range(10)]
    world.qualify(ears), world.drain(ears)
    a = world.join("speaker")
    world.s.tick(), world.speak(a), world.s.tick()
    world.t += sched.AUDIT_WAIT_S + 3600
    for x in ears:
        world.state(x)
    finish(world, ears)
    world.s.tick()
    assert world.rows("SELECT audit FROM clips WHERE status='passed'") == [{"audit": 1}]


# --------------------------------------------------------------- known answers

def test_clip_two_panels_agreed_on_becomes_a_known_answer(world, monkeypatch):
    """So the checks come in many voices, not only the one recorded beside the owner."""
    monkeypatch.setattr(sched, "AUDIT_SHARE", 1.0)
    ears = [world.join(f"l{i}", roles=("listen",)) for i in range(10)]
    world.qualify(ears)
    a, new = world.join("speaker"), None
    world.s.tick(), world.speak(a)
    finish(world, ears, pending="status='waiting' OR (status='passed' AND audit_passed IS NULL)")
    clip, = world.rows("SELECT id FROM clips WHERE audit_passed=1")
    new = world.person(world.join("new", roles=("listen",)))
    with world.s.db() as con:
        assert clip["id"] in {world.s._gold_clip(con, new, "ego") for _ in range(20)}
        assert clip["id"] not in {world.s._gold_clip(con, world.person(ears[0]), "ego") for _ in range(20)}     # heard it already


def test_trusted_listeners_stop_getting_work_when_nobody_can_check_them(world, monkeypatch):
    monkeypatch.setattr(sched, "GOLD_SHARE", 0.0)
    monkeypatch.setattr(sched, "MAX_UNCHECKED", 3)
    ears = [world.join(f"l{i}", roles=("listen",)) for i in range(5)]
    world.qualify(ears, gold=scoring.MIN_GOLD)          # every known answer there is
    a = world.join("speaker")
    for _ in range(6):
        world.s.tick()
        if world.state(a)["speak"]["task"]:
            world.speak(a)
        world.s.tick(), [world.listen(x) for x in ears], [world.listen(x) for x in ears]
    assert {r["n"] for r in world.rows("SELECT count(*) AS n FROM seats WHERE purpose='panel' GROUP BY listener")} == {3}
    assert world.s.summary()["ego"]["listeners_out_of_known_answers"] == 5
    g = world.join("recorder")
    world.s.trust_as_gold(world.person(g))
    world.s.tick(), world.speak(g), world.s.tick()
    assert all(world.listen(x)["purpose"] == "gold" for x in ears)      # one more known answer, and work goes on
    world.s.tick()
    assert all(world.listen(x)["purpose"] == "panel" for x in ears)


def test_known_answer_never_arrives_as_a_pair_with_a_real_clip(world, monkeypatch):
    monkeypatch.setattr(sched, "GOLD_SHARE", 0.5)
    monkeypatch.setattr(sched, "GOLD_DELAY_S", 300)
    ears = [world.join(f"l{i}", roles=("listen",)) for i in range(6)]
    world.qualify(ears, gold=20), world.drain(ears)
    a = world.join("speaker")
    world.s.tick(), world.speak(a), world.s.tick()
    later = world.rows("SELECT * FROM seats WHERE purpose='gold' AND state='open'")
    assert later and all(s["given_at"] > world.t and not s["sent"] for s in later)
    world.t += 301
    world.s.tick()
    assert all(s["sent"] for s in world.rows("SELECT * FROM seats WHERE purpose='gold' AND state='open'"))


def test_bad_known_answer_clip_can_be_taken_out_with_its_answers(world):
    x = world.join("x", roles=("listen",))
    world.qualify([x], gold=12), world.s.tick()
    done, = world.rows("SELECT clip FROM seats WHERE state='answered' LIMIT 1")
    assert world.s.retire(done["clip"]) == 1
    with world.s.db() as con:
        assert world.s.gold(con, "ego")[world.person(x)].total == scoring.MIN_GOLD - 1
    with pytest.raises(ValueError):
        world.s.retire(done["clip"])


# --------------------------------------------------------- what one phone can do to the server

def flood(app, path, size, headers=()):
    """Send a body in pieces, like a phone, and say how much was taken before the answer."""
    taken, said = 0, []

    async def receive():
        nonlocal taken
        taken += 65536
        return {"type": "http.request", "body": b"x" * 65536, "more_body": taken < size}

    async def send(m): said.append(m)
    scope = {"type": "http", "method": "POST", "path": path, "raw_path": path.encode(), "query_string": b"", "headers": list(headers),
             "http_version": "1.1", "scheme": "http", "server": ("x", 80), "client": ("y", 1), "root_path": ""}
    asyncio.run(app(scope, receive, send))
    return said[0]["status"], taken


@pytest.mark.parametrize("path", ["/api/agree", "/api/answer", "/api/redo", "/api/skip", "/api/leave", "/api/owner/invite", "/api/clip/" + "0" * 32,
                                  "/api/join", "/api/report", "/api/signin", "/api/passkey", "/api/ai/answer", "/test/api/clip/consent", "/test/api/clip/answer",
                                  "/test/api/x/consent", "/test/api/x/answer"])
def test_a_stranger_cannot_fill_the_servers_memory(world, path):
    """200 MB sent without a link used to be held in memory before anything was checked."""
    from station.hosted import hosted
    status, taken = flood(hosted(world.station, world.s, "https://site"), path, 50_000_000)
    assert status in (403, 404, 413) and taken <= 2 * 65536


def test_one_link_sends_one_recording_at_a_time(world):
    from core.limits import PER_HOUR, Busy, Uploads
    t = [0.0]
    u = Uploads(now=lambda: t[0])
    with u.one("a"):
        with pytest.raises(Busy), u.one("a"):
            pass
        with u.one("b"):
            pass
    for _ in range(PER_HOUR):
        with u.one("a"):
            u.at["a"].append(t[0])          # what `read` does once a whole recording has arrived
    with pytest.raises(Busy), u.one("a"):
        pass
    t[0] = 3601
    with u.one("a"):
        pass


# -------------------------------------------------------- telling people the truth

def test_late_work_is_not_called_counted(world):
    a, x = world.join("a"), world.join("x", roles=("listen",))
    world.s.tick()
    task = world.state(a)["speak"]["task"]["task_id"]
    world.t += sched.SPEAK_S + sched.GRACE_S + 1
    r = world.call(a, "POST", f"clip/{task}", content=synthetic_tune(1))
    assert r.json() == {"ok": True, "counted": False} and x
    world.s.tick()
    task, r = world.speak(a)
    again = world.call(a, "POST", f"clip/{task['task_id']}", content=synthetic_tune(1))
    assert r.json()["counted"] and again.json()["counted"]


def test_answer_without_listening_is_refused(world):
    x, g = world.join("x", roles=("listen",)), world.join("g")
    world.s.trust_as_gold(world.person(g))
    world.s.tick(), world.speak(g), world.s.tick()
    task = world.state(x)["listen"]["task"]["task_id"]
    r = world.call(x, "POST", "answer", json={"task_id": task, "pick": 1, "language_ok": "yes", "answer_ms": 1})
    assert r.status_code == 403 and world.rows("SELECT state FROM seats") == [{"state": "open"}]


def test_pictures_are_not_sent_again_when_nothing_changed(world):
    a = world.join("a")
    world.s.tick()
    first = world.state(a)
    same = world.call(a, "GET", "state", params={"seen": first["mark"]})
    assert same.json() == {"same": True, "mark": first["mark"]} and len(same.content) < 100
    world.call(a, "POST", "skip", json={"task_id": first["speak"]["task"]["task_id"]})
    assert "same" not in world.call(a, "GET", "state", params={"seen": first["mark"]}).json()


def test_a_bad_link_never_waits_for_the_database(world):
    with world.station.db():            # somebody is writing
        assert world.call("no-such-link", "GET", "state").status_code == 403


def test_sharing_choices_can_be_changed_and_the_last_answer_counts(world):
    a = world.join("a")
    world.s.tick(), world.speak(a)
    assert world.state(a)["choices"] == {"public_demo": False, "research": False, "learn": False} and world.station.shareable("public_demo") == []
    for yes in (True, False):
        assert world.call(a, "POST", "agree", json={"adult": True, "testing": True, "public_demo": yes}).status_code == 200
        assert world.state(a)["choices"]["public_demo"] is yes and len(world.station.shareable("public_demo")) == yes


def test_nobody_can_shop_for_easy_pictures(world):
    a = world.join("a")
    for _ in range(sched.MAX_SKIPS + 5):
        world.s.tick()
        if task := world.state(a)["speak"]["task"]:
            world.call(a, "POST", "skip", json={"task_id": task["task_id"]})
    assert len(world.rows("SELECT * FROM rounds WHERE state='skipped'")) <= sched.MAX_SKIPS + 1
    world.t += 3601
    world.state(a), world.s.tick()
    assert world.state(a)["speak"]["task"]


def test_half_made_database_is_made_again(tmp_path):
    (tmp_path / "s").mkdir()
    (tmp_path / "s" / "station.new").write_bytes(b"cut short")
    s = Station(tmp_path / "s")
    assert s.invite("x", ["speak"], ["ego"]) and not (tmp_path / "s" / "station.new").exists()


def test_station_rebuilt_from_nothing_is_still_heard(world):
    a = world.join("a")
    world.s.tick(), world.speak(a), world.s.tick()
    import shutil
    shutil.rmtree(world.folder / "station")
    world.t += 60
    world.station = world.s.station = Station(world.folder / "station", now=lambda: world.t)
    world.web = TestClient(make_app(world.station))
    b = world.join("b")
    world.s.tick(), world.speak(b), world.s.tick()
    assert len(world.rows("SELECT * FROM clips")) == 2


def test_nobody_is_invited_to_words_they_cannot_hear(world, monkeypatch, capsys):
    """Many speakers don't read. Without a recording, the owner has to say they'll read it out."""
    owner = "o" * 32
    web = TestClient(make_app(world.station, owner_key=owner, trust_as_gold=world.s.trust_as_gold))
    ask = lambda **k: web.post("/api/owner/invite", headers={"Authorization": "Bearer " + owner},  # noqa: E731
                               json={"label": "a", "speak": True, "languages": ["ego", "hau"], **k}).status_code
    assert ask() == 400 and ask(read_aloud=True) == 200
    from station import __main__ as program
    monkeypatch.setattr(program, "open_all", lambda *_: (world.station, world.s))
    monkeypatch.setattr("sys.argv", ["station", "invite", "a", "--speak", "--languages", "ego"])
    with pytest.raises(SystemExit):
        program.main()
    world.station.spoken("consent", "hau").parent.mkdir(exist_ok=True)
    world.station.spoken("consent", "hau").write_bytes(b"x")
    assert ask() == 200


def test_app_data_cannot_live_in_the_repo():
    from station.store import ROOT
    with pytest.raises(SystemExit, match="outside the repo"):
        Station(ROOT / "private")
