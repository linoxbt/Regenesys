"""The app anyone can join. Everyone here is simulated and every sound is a synthetic tone."""
import pytest
from fastapi.testclient import TestClient
from test_app import World, synthetic_tune

from core import limits
from station.web import make_app
from validator import scheduler as sched
from validator.scheduler import Scheduler

KEY = "k" * 32


class Open(World):
    def __init__(self, folder):
        super().__init__(folder)
        self.s = Scheduler(folder / "validator", self.station, now=lambda: self.t, open_doors=True)
        self.web = TestClient(make_app(self.station, scheduler=self.s, open_doors=True, owner_key=KEY))

    def start(self, *languages):
        r = self.web.post("/api/join", json={"languages": list(languages or ["yor"])})
        assert r.status_code == 200, r.text
        token = r.json()["key"]
        assert self.call(token, "POST", "agree", json={"adult": True, "testing": True}).status_code == 200
        return token

    def mine(self, token): return self.call(token, "GET", "mine").json()["clips"]


@pytest.fixture
def w(tmp_path):
    return Open(tmp_path)


def test_anyone_can_start_and_speak_with_nobody_there_to_listen(w):
    assert w.web.get("/api/open").json()["open"] is True
    a = w.start("yor")
    for _ in range(3):
        w.s.tick()
        task, r = w.speak(a)
        assert r.json() == {"ok": True, "counted": True} and task["language"] == "yor"
    w.s.tick()
    assert [(c["status"], c["heard"]) for c in w.mine(a)] == [("waiting", 0)] * 3


def test_nobody_records_before_agreeing_however_they_came(w):
    token = w.web.post("/api/join", json={"languages": ["yor"]}).json()["key"]
    w.s.tick()
    assert w.state(token)["step"] == "consent" and "speak" not in w.state(token)
    assert w.call(token, "GET", "mine").status_code == 403
    assert w.call(token, "POST", "languages", json={"languages": ["hau"]}).status_code == 403


def test_a_stranger_hears_a_clip_before_anyone_can_be_checked_and_it_never_counts(w):
    a, ears = w.start("yor"), [w.start("yor") for _ in range(7)]
    w.s.tick(), w.speak(a)
    for _ in range(4):
        w.s.tick()
        for n, x in enumerate(ears):
            w.listen(x, honest=n != 0)
    c = w.mine(a)[0]
    assert c["heard"] == 5 and c["found"] in (4, 5) and c["status"] == "waiting"      # five at most, and nothing is decided
    assert {r["purpose"] for r in w.rows("SELECT purpose FROM seats")} == {"early"}
    assert not w.rows("SELECT 1 FROM clips WHERE status IN ('passed','failed')")


def test_nobody_is_given_their_own_recording_or_one_in_a_language_they_dont_speak(w):
    a, other = w.start("yor"), w.start("ibo")
    w.s.tick(), w.speak(a), w.s.tick(), w.s.tick()
    assert w.state(a)["listen"]["task"] is None and w.state(other)["listen"]["task"] is None


def test_an_invited_subnet_scheduler_never_gives_out_early_clips(tmp_path):
    w = World(tmp_path)
    a, b = w.join(roles=("speak",)), w.join(roles=("listen",))
    w.s.tick(), w.speak(a), w.s.tick(), w.s.tick()
    assert w.state(b)["listen"]["task"] is None


def test_one_person_or_a_crowd_cannot_fill_the_disk(w, monkeypatch):
    monkeypatch.setattr(sched, "OWN_WAITING", 3)
    a = w.start("yor")
    for _ in range(12):
        w.s.tick()
        if w.state(a)["speak"]["task"]:
            w.speak(a)
    assert 3 <= len(w.mine(a)) <= 3 + sched.AHEAD and w.state(a)["speak"]["task"] is None
    monkeypatch.setattr(sched, "ALL_WAITING", 3)
    b = w.start("hau")
    w.s.tick()
    assert w.state(b)["speak"]["task"] is None
    monkeypatch.setattr(sched, "ALL_WAITING", 1000)
    w.s.tick()
    assert w.state(b)["speak"]["task"]
    monkeypatch.setattr(sched, "FREE_JOINED", (1.1, 1 << 62))
    c, invited = w.start("fra"), w.join("invited", languages=("fra",))
    w.s.tick()
    assert w.state(c)["speak"]["task"] is None and w.state(invited)["speak"]["task"]


def test_a_crowd_of_fake_accounts_does_not_stop_everyone_else(w, monkeypatch):
    monkeypatch.setattr(sched, "CROWDED", 3), monkeypatch.setattr(sched, "ALL_WAITING", 4)
    a = w.start("yor")
    for _ in range(2):
        w.s.tick(), w.speak(a)
    b = w.start("yor")
    w.s.tick(), w.speak(b), w.s.tick()
    assert w.state(b)["speak"]["task"]              # crowded, and somebody new can still speak
    w.speak(b), w.s.tick()
    late, invited = w.start("yor"), w.join("invited", languages=("yor",))
    w.s.tick()
    assert w.state(late)["speak"]["task"] is None and w.state(invited)["speak"]["task"]


def test_a_speaker_can_go_on_once_strangers_have_heard_them(w, monkeypatch):
    """Early listens never decide a clip, so ten recordings used to be the end of it for 30 days."""
    monkeypatch.setattr(sched, "OWN_WAITING", 2)
    a = w.start("yor")
    for _ in range(6):
        w.s.tick()
        if w.state(a)["speak"]["task"]:
            w.speak(a)
    w.s.tick()
    assert w.state(a)["speak"]["task"] is None
    ears = [w.start("yor") for _ in range(5)]
    for _ in range(14):
        w.s.tick()
        for x in ears:
            w.listen(x)
    assert all(c["heard"] == 5 for c in w.mine(a)) and w.state(a)["speak"]["task"]


def test_sending_the_same_sound_again_and_again_stops(w):
    a, sent = w.start("yor"), 0
    for _ in range(20):
        w.s.tick()
        if task := w.state(a)["speak"]["task"]:
            assert w.call(a, "POST", "clip/" + task["task_id"], content=synthetic_tune(3)).status_code == 200
            sent += 1
    assert sent <= 1 + sched.COPIES + sched.AHEAD


def test_a_report_outlives_the_person_who_made_it(w):
    a, b = w.start("yor"), w.start("yor")
    w.s.tick(), w.speak(a), w.s.tick()
    assert w.call(b, "POST", "report", json={"task_id": w.state(b)["listen"]["task"]["task_id"]}).json()["hidden"] is True
    w.call(b, "POST", "leave"), w.s.tick()
    assert len(w.web.get("/api/owner/reports", headers={"Authorization": "Bearer " + KEY}).json()["reports"]) == 1


def test_saying_the_same_again_writes_nothing_down(w):
    a = w.start("yor")
    for _ in range(5):
        w.call(a, "POST", "choices", json={"public_demo": False, "research": True})
        w.call(a, "POST", "agree", json={"adult": True, "testing": True, "research": True})
    with w.station.look() as con:
        assert con.execute("SELECT count(*) FROM consents").fetchone()[0] == 2
        assert "consents_of" in str([tuple(r) for r in con.execute("EXPLAIN QUERY PLAN SELECT 1 FROM consents WHERE person='x'")])


def test_changing_language_does_not_strand_a_listener(w):
    a, b = w.start("yor"), w.start("yor", "fra")
    w.s.tick(), w.speak(a), w.s.tick()
    held = w.state(b)["listen"]["task"]
    w.call(b, "POST", "languages", json={"languages": ["fra"]})
    assert w.state(b)["listen"]["task"] == held


class Dripping:
    """Sends some of a recording and then stops."""
    def __init__(self, size):
        self.size = size

    async def stream(self):
        import asyncio
        yield b"x" * self.size
        await asyncio.sleep(9)


def test_many_half_sent_recordings_cannot_fill_the_memory(monkeypatch):
    import asyncio
    monkeypatch.setattr(limits, "QUIET_S", 0.3)
    up, most = limits.Uploads(), []

    async def one(n):
        with up.one(str(n)):
            try:
                await up.read(str(n), Dripping(900_000), 1 << 20)
            except limits.Busy:
                return "busy"

    async def look():
        for _ in range(10):
            most.append(up.held)
            await asyncio.sleep(0.02)

    async def everyone():
        await asyncio.gather(look(), *(one(n) for n in range(100)))
    asyncio.run(everyone())
    assert 0 < max(most) <= limits.ROOM and up.held == 0


def test_no_upload_is_read_before_someone_agrees(w):
    a, b = w.web.post("/api/join", json={"languages": ["yor"]}).json()["key"], w.start("yor")
    w.s.tick()
    task = w.state(b)["speak"]["task"]["task_id"]
    read = []
    real = limits.Uploads.read

    async def seen(self, who, *rest):
        read.append(who)
        return await real(self, who, *rest)
    limits.Uploads.read = seen
    try:
        assert w.call(a, "POST", "clip/" + task, content=b"x" * 1000).status_code == 403
    finally:
        limits.Uploads.read = real
    assert not read


def test_a_queue_for_the_decoder_holds_up_nobody_else(monkeypatch):
    """Waiting used to hold one of the threads every request needs."""
    import asyncio
    import time
    from starlette.concurrency import run_in_threadpool
    up = limits.Uploads()

    async def one(n):
        async with up.turn(str(n)):
            await run_in_threadpool(time.sleep, 0.1)

    async def other():
        await asyncio.sleep(0.05)
        began = time.monotonic()
        await run_in_threadpool(lambda: None)
        return time.monotonic() - began

    async def everyone():
        return (await asyncio.gather(other(), *(one(n) for n in range(12))))[0]
    assert asyncio.run(everyone()) < 0.1
    up.work["a"] = [(up.now(), limits.WORK_S + 1)]
    with pytest.raises(limits.Busy), up.one("a"):
        pass


def test_joining_is_limited_and_no_address_is_written_down(w, tmp_path):
    head = {"X-Forwarded-For": "203.0.113.9, 10.0.0.1"}
    codes = [w.web.post("/api/join", json={"languages": ["yor"]}, headers=head).status_code for _ in range(41)]
    assert codes == [200] * 40 + [429]
    assert w.web.post("/api/join", json={"languages": ["yor"]}, headers={"X-Forwarded-For": "203.0.113.10"}).status_code == 200
    assert not [f for f in tmp_path.rglob("*") if f.is_file() and b"203.0.113" in f.read_bytes()]
    crowd = limits.Arrivals(everyone=3)
    for n in range(3):
        crowd.one(str(n))
    with pytest.raises(limits.Busy):
        crowd.one("another")


def test_someone_who_opened_the_app_and_never_agreed_is_forgotten(w):
    w.web.post("/api/join", json={"languages": ["yor"]})
    kept = w.start("yor")
    w.t += 25 * 3600
    w.station.tidy()
    with w.station.look() as con:
        assert con.execute("SELECT count(*) FROM people").fetchone()[0] == 1
    assert w.state(kept)["step"] == "work"


def test_joining_is_off_unless_the_owner_opens_it(tmp_path):
    w = World(tmp_path)
    assert w.web.get("/api/open").json()["open"] is False
    assert w.web.post("/api/join", json={"languages": ["yor"]}).status_code == 403


def test_changing_language_changes_the_next_picture_not_the_old_ones(w):
    a = w.start("yor")
    w.s.tick(), w.speak(a), w.s.tick()
    assert w.call(a, "POST", "languages", json={"languages": ["fra"]}).status_code == 200
    assert w.state(a)["speak"]["task"] is None
    w.s.tick(), w.s.tick()
    assert w.state(a)["speak"]["task"]["language"] == "fra" and w.mine(a)[0]["language"] == "yor"
    for wrong in ([], ["xxx"]):
        assert w.call(a, "POST", "languages", json={"languages": wrong}).status_code == 400


def test_my_recordings_are_mine_alone(w):
    a, b = w.start("yor"), w.start("yor")
    w.s.tick(), w.speak(a), w.s.tick()
    c = w.mine(a)[0]
    assert c["picture"].startswith("<svg") and not {"task", "pictures", "sha256"} & set(c)
    assert w.call(a, "GET", "mine/" + c["clip"]).content[:4] == b"fLaC"
    assert w.mine(b) == [] and w.call(b, "GET", "mine/" + c["clip"]).status_code == 403


def test_a_reported_recording_reaches_nobody_until_the_owner_has_heard_it(w, tmp_path):
    a, ears = w.start("yor"), [w.start("yor") for _ in range(3)]
    w.s.tick(), w.speak(a), w.s.tick()
    first = next(x for x in ears if w.state(x)["listen"]["task"])
    task = w.state(first)["listen"]["task"]["task_id"]
    assert w.call(a, "POST", "report", json={"task_id": task}).status_code == 403          # not theirs to report
    assert w.call(first, "POST", "report", json={"task_id": task}).status_code == 200
    w.s.tick(), w.s.tick()
    assert all(w.state(x)["listen"]["task"] is None for x in ears)
    owner = {"Authorization": "Bearer " + KEY}
    clip = w.web.get("/api/owner/reports", headers=owner).json()["reports"][0]["clip"]
    assert w.web.get("/api/owner/sound/" + clip, headers=owner).content[:4] == b"fLaC"
    for bad in ("", "Bearer x", "Bearer " + a):
        assert w.web.get("/api/owner/reports", headers={"Authorization": bad}).status_code == 404
        assert w.web.get("/api/owner/sound/" + clip, headers={"Authorization": bad}).status_code == 404
    assert w.web.post("/api/owner/review", headers=owner, json={"clip": clip, "keep": True}).status_code == 200
    w.s.tick()
    assert w.state(first)["listen"]["task"] is None and any(w.state(x)["listen"]["task"] for x in ears)


def test_removing_a_reported_recording_removes_every_copy(w, tmp_path):
    a, b = w.start("yor"), w.start("yor")
    w.s.tick(), w.speak(a), w.s.tick()
    w.call(b, "POST", "report", json={"task_id": w.state(b)["listen"]["task"]["task_id"]})
    owner = {"Authorization": "Bearer " + KEY}
    clip = w.web.get("/api/owner/reports", headers=owner).json()["reports"][0]["clip"]
    assert w.web.post("/api/owner/review", headers=owner, json={"clip": clip, "keep": False}).status_code == 200
    w.s.tick()
    assert not list(tmp_path.rglob("*.flac")) and w.mine(a) == []


def test_one_person_cannot_hide_everybodys_recordings(w, monkeypatch):
    monkeypatch.setattr(sched, "MAX_REPORTS", 1)
    a, b, c = w.start("yor"), w.start("yor"), w.start("yor")
    for _ in range(3):
        w.s.tick(), w.speak(a)
    for _ in range(6):
        w.s.tick()
        if task := w.state(b)["listen"]["task"]:
            w.call(b, "POST", "report", json={"task_id": task["task_id"]})
    assert w.rows("SELECT count(*) AS n FROM clips WHERE held=1")[0]["n"] == 1
    w.s.tick()
    assert w.state(c)["listen"]["task"]


def test_a_bad_signal_does_not_use_up_somebodys_uploads(w, monkeypatch):
    """Only a recording that arrived counts, and one that stalls lets go."""
    import asyncio

    monkeypatch.setattr(limits, "QUIET_S", 0.05)
    up = limits.Uploads()

    class Stalled:
        async def stream(self):
            yield b"half"
            await asyncio.sleep(5)

    for _ in range(limits.PER_HOUR + 5):
        with pytest.raises(limits.Busy), up.one("a"):
            asyncio.run(up.read("a", Stalled(), 1000))
    with up.one("a"):
        pass


def test_a_stopped_decoder_never_costs_a_recording(w, monkeypatch):
    from core import audio
    a = w.start("yor")
    w.s.tick()
    real, task = audio.ffmpeg, w.state(a)["speak"]["task"]

    def killed(*_):
        raise audio.Unwell
    monkeypatch.setattr(audio, "ffmpeg", killed)
    r = w.call(a, "POST", "clip/" + task["task_id"], content=synthetic_tune(5))
    assert r.status_code == 429 and "record_again" not in r.json()
    monkeypatch.setattr(audio, "ffmpeg", real)
    assert w.call(a, "POST", "clip/" + task["task_id"], content=synthetic_tune(5)).status_code == 200
    monkeypatch.setattr(audio, "ffmpeg", killed)
    w.s.tick()
    monkeypatch.setattr(audio, "ffmpeg", real)
    w.s.tick()
    assert [c["status"] for c in w.rows("SELECT status FROM clips")] == ["waiting"]


def test_consent_is_recorded_only_for_the_words_that_were_shown(w):
    token = w.web.post("/api/join", json={"languages": ["yor"]}).json()["key"]
    v = w.state(token)["version"]
    said = {"adult": True, "testing": True}
    assert w.call(token, "POST", "agree", json=said | {"version": "0.1"}).status_code == 409
    assert w.call(token, "POST", "agree", json=said | {"version": v}).status_code == 200
    with w.station.db() as con:
        con.execute("UPDATE consents SET version='9.9'")
        con.execute("UPDATE people SET last_seen=0")
    assert w.call(token, "POST", "choices", json={"public_demo": True, "research": False}).status_code == 403


def test_changing_a_choice_keeps_the_version_they_agreed_to(w):
    a = w.start("yor")
    assert w.call(a, "POST", "choices", json={"public_demo": True, "research": False}).status_code == 200
    assert w.state(a)["choices"] == {"public_demo": True, "research": False, "learn": False}
    with w.station.look() as con:
        assert len({r["version"] for r in con.execute("SELECT version FROM consents")}) == 1


def test_no_name_is_kept_beside_a_voice(w, tmp_path):
    w.station.invite("Somebody Real", ["speak"], ["ego"])
    assert not [f for f in tmp_path.rglob("*") if f.is_file() and b"Somebody" in f.read_bytes()]


def test_a_voice_nobody_came_back_to_hear_is_not_kept(w, tmp_path):
    a, b = w.start("yor"), w.start("yor")
    w.s.tick(), w.speak(a), w.s.tick()
    assert list((tmp_path / "station/to_hear").glob("*.flac"))
    w.t += 3600
    w.station.tidy()
    assert not list((tmp_path / "station/to_hear").glob("*.flac"))


def test_a_listener_picks_from_a_list_that_says_only_the_language_and_the_length(w):
    a, b, ear = w.start("yor"), w.start("yor"), w.start("yor", "hau")
    for x in (a, b):
        w.s.tick(), w.speak(x, synthetic_tune(101, seconds=7.0) if x == b else None)
    w.s.tick()
    listen = w.state(ear)["listen"]
    assert listen["waiting"] == 0 and not listen["chosen"] and len(listen["list"]) == 2      # both are on their list already
    assert all(set(x) == {"task_id", "language", "seconds"} for x in listen["list"])
    assert sorted(x["seconds"] for x in listen["list"]) == [6, 7] and {x["language"] for x in listen["list"]} == {"yor"}
    second = listen["list"][1]["task_id"]
    assert w.call(ear, "POST", "pick", json={"task_id": second}).status_code == 200
    now = w.state(ear)["listen"]
    assert now["chosen"] and now["task"]["task_id"] == second


def test_whoever_starts_a_recording_has_to_finish_it_before_another(w):
    """Leaving the hard ones would make somebody look like a better listener than they are."""
    a, ear = w.start("yor"), w.start("yor")
    for _ in range(2):
        w.s.tick(), w.speak(a)
    w.s.tick()
    first, second = (x["task_id"] for x in w.state(ear)["listen"]["list"])
    assert w.call(ear, "GET", f"sound/{first}").status_code == 200
    for how in (("POST", "pick", {"json": {"task_id": second}}), ("GET", f"sound/{second}", {})):
        r = w.call(ear, how[0], how[1], **how[2])
        assert r.status_code == 403 and "Finish the one" in r.json()["detail"]
    assert w.call(ear, "POST", "answer", json={"task_id": second, "pick": 1, "language_ok": "yes", "answer_ms": 9}).status_code == 403
    assert w.call(ear, "POST", "answer", json={"task_id": first, "pick": None, "language_ok": "yes", "answer_ms": 9}).json()["counted"]
    assert w.call(ear, "POST", "pick", json={"task_id": second}).status_code == 200
    assert w.call(a, "POST", "pick", json={"task_id": second}).status_code == 403       # and never one that was dealt to somebody else


def test_people_are_told_how_many_recordings_need_them(w):
    a, ear = w.start("yor"), w.start("yor")
    w.s.tick(), w.speak(a)
    w.t += 600
    w.s.tick()                  # the listener's page has been closed for a while, so nothing was dealt to them
    assert w.state(ear)["listen"]["waiting"] == 1 and w.state(a)["listen"]["waiting"] == 0     # never their own
    w.s.tick()
    assert (w.state(ear)["listen"]["waiting"], len(w.state(ear)["listen"]["list"])) == (0, 1)
    w.listen(ear), w.s.tick()
    assert (w.state(ear)["listen"]["waiting"], w.state(ear)["listen"]["list"]) == (0, [])
