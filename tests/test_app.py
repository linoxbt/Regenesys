"""The app from invite to decided clip. Everyone here is simulated and every sound is a synthetic tone."""
import io
import json
import random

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
    ears = [world.join(f"l{i}", roles=("listen",)) for i in range(5)]
    world.qualify(ears), world.drain(ears)
    a = world.join("speaker")
    for _ in range(3):
        world.s.tick(), world.speak(a)
    world.s.tick()              # nobody has answered anything, so everyone is busy, and still in every draw
    assert [r["n"] for r in world.rows("SELECT count(*) AS n FROM seats WHERE purpose='panel' GROUP BY clip")] == [5, 5, 5]
    for x in ears:              # but a phone never holds more than two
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


def test_app_data_cannot_live_in_the_repo():
    from station.store import ROOT
    with pytest.raises(SystemExit, match="outside the repo"):
        Station(ROOT / "private")
