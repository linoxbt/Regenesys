import io
import json
import time
import zipfile

import pytest

from benchmark import gate1

YES = {"adult": True, "testing": True}


def people(role):
    with gate1.db() as con:
        return [dict(p) for p in con.execute("SELECT * FROM people WHERE role=? ORDER BY rowid", (role,))]


def join(c, p, **extra):
    body = {**YES, **({"languages": ["ego", "hau"]} if p["role"] == "listener" else {}), **extra}
    return c.post(f"/api/{p['token']}/consent", json=body)


def record_all(c, clip):
    for p in people("speaker"):
        assert join(c, p).status_code == 200
        while (s := c.get(f"/api/{p['token']}/state").json())["step"] == "speak":
            assert c.post(f"/api/{p['token']}/clip/{s['round_id']}", content=clip).status_code == 200


def listen_all(c, choose=lambda s: 0):
    for p in people("listener"):
        assert join(c, p).status_code == 200
        while (s := c.get(f"/api/{p['token']}/state").json())["step"] == "listen":
            assert c.get(f"/api/{p['token']}/audio/{s['listen_id']}").status_code == 200
            r = c.post(f"/api/{p['token']}/answer", json={"listen_id": s["listen_id"], "pick": choose(s),
                                                          "language_ok": "yes", "answer_ms": 900})
            assert r.status_code == 200


def test_nothing_is_recorded_before_consent(session, synthetic_clip):
    p = people("speaker")[0]
    with gate1.db() as con:
        rid = con.execute("SELECT id FROM rounds WHERE speaker=?", (p["id"],)).fetchone()["id"]
    assert session.post(f"/api/{p['token']}/clip/{rid}", content=synthetic_clip()).status_code == 403
    assert session.get(f"/api/{p['token']}/state").json()["step"] == "consent"


@pytest.mark.parametrize("body", [{"adult": False, "testing": True}, {"adult": True, "testing": False}])
def test_children_and_refusals_cannot_take_part(session, body):
    p = people("speaker")[0]
    assert session.post(f"/api/{p['token']}/consent", json=body).status_code == 400
    assert session.get(f"/api/{p['token']}/state").json()["step"] == "consent"


def test_sharing_defaults_to_no(session):
    p = people("speaker")[0]
    join(session, p)
    assert (people("speaker")[0]["public_demo"], people("speaker")[0]["research"]) == (0, 0)


def test_full_session_gives_every_clip_three_listeners_who_are_not_the_speaker(session, synthetic_clip, tmp_path):
    record_all(session, synthetic_clip())
    listen_all(session)
    m = gate1.export(tmp_path / "out")
    assert m["complete"]
    clips = [json.loads(x) for x in (tmp_path / "out/clips.jsonl").read_text().splitlines()]
    votes = [json.loads(x) for x in (tmp_path / "out/votes.jsonl").read_text().splitlines()]
    assert len(clips) == 5 and len(votes) == 15
    for c in clips:
        mine = [v for v in votes if v["clip_id"] == c["clip_id"]]
        assert len({v["listener"] for v in mine}) == 3 and c["speaker"] not in {v["listener"] for v in mine}
        assert len({tuple(v["order"]) for v in mine}) == 3      # each saw a different order


def test_listener_page_never_hints_at_target_speaker_or_shared_ids(session, synthetic_clip):
    record_all(session, synthetic_clip())
    p = people("listener")[0]
    join(session, p)
    s = session.get(f"/api/{p['token']}/state").json()
    assert set(s) == {"role", "consent_audio", "min_s", "max_s", "step", "listen_id", "language", "pictures", "done"}
    with gate1.db() as con:
        l = con.execute("SELECT * FROM listens WHERE id=?", (s["listen_id"],)).fetchone()
        r = con.execute("SELECT r.* FROM rounds r JOIN clips c ON c.round_id=r.id WHERE c.id=?",
                        (l["clip_id"],)).fetchone()
    text = json.dumps(s)
    assert all(x not in text for x in (l["clip_id"], r["id"], r["speaker"], "target"))
    a = session.get(f"/api/{p['token']}/audio/{s['listen_id']}")
    assert b"secret name" not in a.content and not any("target" in h.lower() for h in a.headers)


def test_right_and_wrong_answers_get_the_same_reply(session, synthetic_clip):
    record_all(session, synthetic_clip())
    p = people("listener")[0]
    join(session, p)
    replies = set()
    for pick in (0, 1, 2, None):
        s = session.get(f"/api/{p['token']}/state").json()
        r = session.post(f"/api/{p['token']}/answer", json={"listen_id": s["listen_id"], "pick": pick,
                                                            "language_ok": "no", "answer_ms": 1})
        replies.add((r.status_code, r.text))
    assert len(replies) == 1


def test_pick_is_stored_as_the_picture_not_the_screen_position(session, synthetic_clip):
    record_all(session, synthetic_clip())
    p = people("listener")[0]
    join(session, p)
    s = session.get(f"/api/{p['token']}/state").json()
    session.post(f"/api/{p['token']}/answer", json={"listen_id": s["listen_id"], "pick": 4, "language_ok": "yes",
                                                    "answer_ms": 1})
    with gate1.db() as con:
        l = con.execute("SELECT * FROM listens WHERE id=?", (s["listen_id"],)).fetchone()
    assert l["pick"] == json.loads(l["picture_order"])[4]


def test_one_person_cannot_use_anothers_task(session, synthetic_clip):
    record_all(session, synthetic_clip())
    a, b = people("listener")[:2]
    join(session, a), join(session, b)
    s = session.get(f"/api/{a['token']}/state").json()
    assert session.get(f"/api/{b['token']}/audio/{s['listen_id']}").status_code == 404
    assert session.post(f"/api/{b['token']}/answer", json={"listen_id": s["listen_id"], "pick": 0,
                                                           "language_ok": "yes", "answer_ms": 1}).status_code == 404


def test_phone_retry_does_not_save_twice(session, synthetic_clip):
    p = people("speaker")[0]
    join(session, p)
    s = session.get(f"/api/{p['token']}/state").json()
    first, second = synthetic_clip(), synthetic_clip(8)
    for clip in (first, second):
        assert session.post(f"/api/{p['token']}/clip/{s['round_id']}", content=clip).json() == {"ok": True}
    with gate1.db() as con:
        rows = con.execute("SELECT duration_ms FROM clips").fetchall()
    assert len(rows) == 1 and abs(rows[0]["duration_ms"] - 7000) < 100


@pytest.mark.parametrize("make,why", [
    (lambda f: f(3), "at least 5"), (lambda f: f(18), "under 15"),
    (lambda f: f(7, source="anullsrc=r=16000"), "couldn't hear"), (lambda f: b"not audio", "couldn't read"),
    (lambda f: b"", "empty")])
def test_unusable_recordings_are_refused_with_plain_words_and_logged(session, synthetic_clip, make, why):
    p = people("speaker")[0]
    join(session, p)
    s = session.get(f"/api/{p['token']}/state").json()
    r = session.post(f"/api/{p['token']}/clip/{s['round_id']}", content=make(synthetic_clip))
    assert r.status_code == 422 and why in r.json()["detail"]
    with gate1.db() as con:
        assert con.execute("SELECT count(*) FROM faults").fetchone()[0] == 1


def test_oversized_upload_is_refused(session):
    p = people("speaker")[0]
    join(session, p)
    assert session.post(f"/api/{p['token']}/clip/x", content=b"0" * (5 * 1024 * 1024 + 1)).status_code == 413


def test_iphone_recording_is_accepted(session, synthetic_clip):
    p = people("speaker")[0]
    join(session, p)
    s = session.get(f"/api/{p['token']}/state").json()
    r = session.post(f"/api/{p['token']}/clip/{s['round_id']}", content=synthetic_clip(7, "mp4"))
    assert r.status_code == 200


def test_delete_removes_the_voice_and_drops_the_clip(session, synthetic_clip, tmp_path):
    record_all(session, synthetic_clip())
    p = people("speaker")[0]
    assert len(list((gate1.data_dir() / "clips").glob("*.flac"))) == 5
    assert session.post(f"/api/{p['token']}/withdraw").status_code == 200
    assert len(list((gate1.data_dir() / "clips").glob("*.flac"))) == 4
    assert session.get(f"/api/{p['token']}/state").json()["step"] == "withdrawn"
    listen_all(session)
    gate1.export(tmp_path / "out")
    dropped = [c for c in map(json.loads, (tmp_path / "out/clips.jsonl").read_text().splitlines()) if c["dropped"]]
    assert [c["dropped"] for c in dropped] == ["withdrawn by the speaker"]


def test_listener_can_delete_answers_and_someone_else_fills_the_place(session, synthetic_clip):
    record_all(session, synthetic_clip())
    p = people("listener")[0]
    join(session, p)
    s = session.get(f"/api/{p['token']}/state").json()
    session.post(f"/api/{p['token']}/answer", json={"listen_id": s["listen_id"], "pick": 0, "language_ok": "yes",
                                                    "answer_ms": 1})
    session.post(f"/api/{p['token']}/withdraw")
    with gate1.db() as con:
        assert con.execute("SELECT count(*) FROM listens").fetchone()[0] == 0


def test_export_waits_until_every_clip_has_every_listener(session, synthetic_clip, tmp_path):
    record_all(session, synthetic_clip())
    with pytest.raises(SystemExit, match="Not finished"):
        gate1.export(tmp_path / "out")


def test_export_holds_no_links_labels_or_voices(session, synthetic_clip, tmp_path):
    record_all(session, synthetic_clip())
    listen_all(session)
    gate1.export(tmp_path / "out")
    text = "".join(f.read_text() for f in (tmp_path / "out").iterdir())
    everyone = people("speaker") + people("listener")
    assert all(p["token"] not in text and p["label"] not in text for p in everyone)
    assert {f.suffix for f in (tmp_path / "out").iterdir()} == {".json", ".jsonl"}


def test_abandoned_listen_goes_to_someone_else(session, synthetic_clip, monkeypatch):
    monkeypatch.setattr(gate1, "LISTENERS_PER_CLIP", 1)
    p = people("speaker")[0]
    join(session, p)
    s = session.get(f"/api/{p['token']}/state").json()
    session.post(f"/api/{p['token']}/clip/{s['round_id']}", content=synthetic_clip())
    a, b = people("listener")[:2]
    join(session, a), join(session, b)
    late = session.get(f"/api/{a['token']}/state").json()
    assert session.get(f"/api/{b['token']}/state").json()["step"] == "wait"
    now = time.time()
    monkeypatch.setattr(gate1.time, "time", lambda: now + gate1.HOLD_S + 1)
    taken = session.get(f"/api/{b['token']}/state").json()
    assert taken["step"] == "listen"
    for who, l in ((b, taken), (a, late)):
        session.post(f"/api/{who['token']}/answer", json={"listen_id": l["listen_id"], "pick": 0,
                                                          "language_ok": "yes", "answer_ms": 1})
    with gate1.db() as con:
        assert con.execute("SELECT count(*) FROM listens WHERE answered_at IS NOT NULL").fetchone()[0] == 1


def test_missing_speaker_can_be_replaced(session):
    assert gate1.reassign("Eggon speaker 3", "Eggon speaker 1") == 1
    with pytest.raises(SystemExit):
        gate1.reassign("Eggon speaker 1", "Hausa speaker 1")


def test_operator_page_shows_counts_but_never_accuracy(session):
    with gate1.db() as con:
        op = con.execute("SELECT value FROM settings WHERE key='operator'").fetchone()["value"]
    page = session.get(f"/op/{op}")
    assert page.status_code == 200 and "right" not in page.text.lower() and session.get("/op/guess").status_code == 404


def test_voices_cannot_be_kept_inside_the_repo(monkeypatch):
    monkeypatch.setenv("REGENESYS_DATA", str(gate1.ROOT / "private"))
    with pytest.raises(SystemExit, match="outside the repo"):
        gate1.setup(4, 1, 3)


def operator_key():
    with gate1.db() as con:
        return con.execute("SELECT value FROM settings WHERE key='operator'").fetchone()["value"]


def test_session_download_waits_for_every_listen_and_needs_the_key(session, synthetic_clip):
    url = f"/op/{operator_key()}/session.zip"
    assert session.get(url).status_code == 409
    record_all(session, synthetic_clip())
    assert session.get(url).status_code == 409
    listen_all(session)
    assert session.get("/op/guess/session.zip").status_code == 404
    z = zipfile.ZipFile(io.BytesIO(session.get(url).content))
    assert z.testzip() is None
    assert sum(n.startswith("clips/") for n in z.namelist()) == 5 and "export/votes.jsonl" in z.namelist()


def test_withdrawn_voice_is_not_in_the_download(session, synthetic_clip):
    record_all(session, synthetic_clip())
    listen_all(session)
    assert session.post(f"/api/{people('speaker')[0]['token']}/withdraw").status_code == 200
    r = session.get(f"/op/{operator_key()}/session.zip")
    clips = [json.loads(x) for x in zipfile.ZipFile(io.BytesIO(r.content)).read("export/clips.jsonl").splitlines()]
    gone = {c["clip_id"] for c in clips if c["dropped"]}
    assert gone and not any(g in n for g in gone for n in zipfile.ZipFile(io.BytesIO(r.content)).namelist())


def test_hosted_copy_uses_the_secret_operator_key(tmp_path, monkeypatch):
    monkeypatch.setenv("REGENESYS_DATA", str(tmp_path / "hosted"))
    monkeypatch.setenv("GATE1_OPERATOR_KEY", "short")
    with pytest.raises(SystemExit, match="at least 20"):
        gate1.setup(4, 1, 3)
    monkeypatch.setenv("GATE1_OPERATOR_KEY", "k" * 24)
    gate1.setup(4, 1, 3)
    assert operator_key() == "k" * 24


def test_big_body_without_a_link_is_refused_before_it_is_held(session):
    assert session.post("/api/no-such-link/clip/1", content=b"x" * 100_000).status_code == 404
    assert session.post("/api/no-such-link/answer", content=b"x" * 100_000).status_code == 413


def test_dropped_or_withdrawn_voice_goes_even_if_the_server_stopped_halfway(session, synthetic_clip, monkeypatch):
    for p in people("speaker")[:2]:
        join(session, p)
        r = session.get(f"/api/{p['token']}/state").json()["round_id"]
        assert session.post(f"/api/{p['token']}/clip/{r}", content=synthetic_clip()).status_code == 200
    first, second = sorted((gate1.data_dir() / "clips").iterdir())
    gate1.drop(first.stem, "phone rang")
    assert not first.exists() and second.exists()
    with monkeypatch.context() as m, pytest.raises(RuntimeError):
        m.setattr(gate1, "sweep", lambda: (_ for _ in ()).throw(RuntimeError("power cut")))
        gate1.drop(second.stem, "phone rang")
    assert second.exists()
    gate1.sweep()                   # what the server does when it starts
    assert not second.exists()


def test_setup_cut_short_can_be_run_again(tmp_path, monkeypatch):
    monkeypatch.setenv("REGENESYS_DATA", str(tmp_path / "s"))
    real = gate1.scenes.make_rounds
    monkeypatch.setattr(gate1.scenes, "make_rounds", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("power cut")))
    with pytest.raises(RuntimeError):
        gate1.setup(5, 2, 8)
    monkeypatch.setattr(gate1.scenes, "make_rounds", real)
    gate1.setup(5, 2, 8)
    with gate1.db() as con:
        assert con.execute("SELECT count(*) FROM people").fetchone()[0] == 15
