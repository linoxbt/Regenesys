"""The validator and the station talking over signed requests. The chain is faked here; scripts/local_round.py uses a real one.

Everyone is simulated and every sound is a synthetic tone.
"""
import gzip
import json
import random
import subprocess
import sys
import time
from dataclasses import replace
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

pytest.importorskip("bittensor")
from bittensor.keyfiles import Keypair  # noqa: E402

from chain import auth, connect, metagraph, seal, weights as chain_weights  # noqa: E402
from chain.metagraph import Graph, Member, Watcher, earned_by  # noqa: E402
from core import evidence  # noqa: E402
from core.protocol import MAX_REQUEST, Health, ListenResult, ListenTask, Picture, SpeakResult  # noqa: E402
from scripts import verify  # noqa: E402
from station.miner_api import make_miner_app  # noqa: E402
from station.web import make_app  # noqa: E402
from test_app import World, finish, known_answers_come_at_once, synthetic_tune  # noqa: E402, F401
from validator import run as running, scheduler as sched  # noqa: E402
from validator.epochs import Epochs  # noqa: E402
from validator.miners import Miners  # noqa: E402
from validator.run import Validator  # noqa: E402
from validator.scheduler import Scheduler, Unreachable  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
GAP = {"ego": {"native_right": 190, "native_n": 200, "ai_right": 40, "ai_n": 200}}     # a made-up measurement


class Key:
    def __init__(self, name):
        self.coldkey = self.coldkeypub = self.hotkey = Keypair.create_from_uri("//test//" + name)
        self.name = self.hotkey.ss58_address


VALI, RIVAL, OWNER, STRANGER = (Key(x) for x in ("validator", "rival", "owner", "stranger"))


class Subnet(World):
    """The same world, with a signed link in the middle and people known by hotkey."""
    def __init__(self, folder, seed=1):
        super().__init__(folder, seed)
        self.keys, self.members, self.down, self.sent_bytes, self.raw, self.last_step = {}, {}, False, [], [], 99
        for n, k in enumerate((OWNER, VALI, RIVAL)):
            self.members[k.name] = Member(n, k.name, "cold-" + k.name, k is not OWNER, None)
        self.watch = Watcher(self.graph, every=0)
        self.key = seal.StationKey(folder / "station.key")
        self.nonces = auth.Nonces(folder / "nonces.sqlite")
        self.http = TestClient(make_miner_app(self.station, self.watch, self.nonces, {VALI.name, RIVAL.name}, self.key), raise_server_exceptions=False)
        real = self.http.stream

        def stream(method, url, **k):
            if self.down:
                raise httpx.ConnectError("down")
            path, _, half = url.rpartition("key=")      # what only the station can read
            self.raw.append(k["content"])
            self.sent_bytes.append((method, path[:-1], self.key.box(half).open_request(k["content"]) if k["content"] else b""))
            return real(method, url, **k)
        self.http.stream = stream
        self.restart(seed)

    def restart(self, seed=2):
        """The validator starts again with nothing but its folder."""
        self.miners = Miners(VALI, self.watch, public=False, now=lambda: self.t, http=self.http)
        self.s = Scheduler(self.folder / "validator", self.miners, now=lambda: self.t, rng=random.Random(seed))

    def graph(self):
        """Like the real chain, it pays on whatever weights it was last sent."""
        pay = self.chain.sent[-1] if getattr(self, "chain", None) and self.chain.sent else {}
        return Graph(1, OWNER.name, {k: replace(m, share=pay.get(m.uid, 0.0)) for k, m in self.members.items()}, self.last_step)

    def person(self, token): return self.keys[token].name

    def join(self, label="x", roles=("speak",), languages=("ego",), agree=True, cold=None):
        key = Key(f"{label}{len(self.keys)}")
        token = self.station.invite(label, list(roles), list(languages), key.name)
        self.keys[token] = key
        self.members[key.name] = Member(len(self.members), key.name, cold or "cold-" + key.name, False, "10.0.0.5:8091", key=self.key.public)
        if agree:
            assert self.call(token, "POST", "agree", json={"adult": True, "testing": True}).status_code == 200
        return token

    def sealed(self, path="/v1/health", body=b""):
        box, half = seal.ask(self.key.public)
        return box, path + ("&" if "?" in path else "?") + "key=" + half, box.seal_request(body) if body else b""

    def opened(self, box, r):
        """What the validator would read. A refusal from before anything was opened stays as it is."""
        try:
            return httpx.Response(r.status_code, content=box.open_reply(r.status_code, r.content))
        except seal.NotSealed:
            return r

    def ask(self, sender, receiver, method="GET", path="/v1/health", body=b"", url=None):
        box, sent, raw = self.sealed(path, body)
        r = self.http.request(method, sent.replace(path, url) if url else sent, content=raw, headers=auth.sign(sender, method, sent, raw, receiver))
        return self.opened(box, r)


@pytest.fixture
def net(tmp_path, monkeypatch):
    monkeypatch.setattr(sched, "GOLD_SHARE", 0.0)
    monkeypatch.setattr(sched, "AUDIT_SHARE", 0.0)
    return Subnet(tmp_path)


def decided(net, ears, speaker, dishonest=(), n=1):
    for _ in range(n):
        net.s.tick()
        net.speak(speaker)
    finish(net, ears, dishonest)


# ------------------------------------------------------------ who may ask

def test_signed_validator_gets_an_answer(net):
    a = net.join()
    r = net.ask(VALI, net.person(a))
    assert r.status_code == 200 and r.json()["here"] is True and r.json()["roles"] == ["speak"]


def test_unsigned_or_badly_signed_request_gets_nothing(net):
    a = net.person(net.join())
    assert net.http.get("/v1/health").status_code in (401, 403)
    good = auth.sign(VALI, "GET", "/v1/health", b"", a)
    forged = good | {"X-Bittensor-Signature": auth.sign(STRANGER, "GET", "/v1/health", b"", a)["X-Bittensor-Signature"]}
    assert net.http.get("/v1/health", headers=forged).status_code == 401


def test_request_without_a_validator_permit_is_refused(net):
    a, b = net.join(), net.join()
    for who in (STRANGER, OWNER, net.keys[b]):
        assert net.ask(who, net.person(a)).status_code == 403


def test_earning_a_permit_does_not_open_other_peoples_phones(net):
    """On a small subnet anyone who earns gets a validator permit. It must not let them ask strangers for recordings."""
    a, b = net.join("a"), net.join("b")
    net.members[net.person(b)] = replace(net.members[net.person(b)], validator=True)
    assert net.ask(net.keys[b], net.person(a)).status_code == 403


def test_a_station_must_name_the_validators_it_trusts():
    r = subprocess.run([sys.executable, "-m", "station", "serve", "--netuid", "2"], cwd=ROOT, capture_output=True, text=True)
    assert r.returncode == 2 and "--validator" in r.stderr


def test_lost_permit_stops_working_at_once(net):
    a = net.person(net.join())
    assert net.ask(VALI, a).status_code == 200
    net.members[VALI.name] = Member(1, VALI.name, "c", False, None)
    assert net.ask(VALI, a).status_code == 403


def test_request_signed_for_someone_else_is_refused(net):
    a = net.person(net.join())
    assert net.ask(VALI, STRANGER.name).status_code == 401
    moved = auth.sign(VALI, "GET", "/v1/health", b"", STRANGER.name) | {"X-Bittensor-Receiver": a}
    assert net.http.get("/v1/health", headers=moved).status_code == 401


def test_replayed_request_is_refused_even_after_a_restart(net):
    a = net.person(net.join())
    path = net.sealed()[1]
    head = auth.sign(VALI, "GET", path, b"", a)
    assert net.http.get(path, headers=head).status_code == 200
    assert net.http.get(path, headers=head).status_code == 401
    again = TestClient(make_miner_app(net.station, net.watch, auth.Nonces(net.folder / "nonces.sqlite"), {VALI.name}, net.key))
    assert again.get(path, headers=head).json()["detail"] == "ReplayedRequest"


@pytest.mark.parametrize("off,status", [(-15, 401), (-5, 200), (1, 200), (5, 401)])
def test_old_or_future_requests_are_refused(net, off, status):
    a = net.person(net.join())
    path = net.sealed()[1]
    head = auth.http_auth.sign(VALI, method="GET", path=path, receiver_ss58=a, nonce_ns=time.time_ns() + int(off * 1e9))
    assert net.http.get(path, headers=head).status_code == status


def test_signature_covers_the_path_the_query_and_the_body(net):
    a = net.person(net.join())
    assert net.ask(VALI, a, path="/v1/results?after=0").status_code == 200
    assert net.ask(VALI, a, path="/v1/results?after=0", url="/v1/results?after=1").status_code == 401
    assert net.ask(VALI, a, path="/v1/health", url="/v1/%68ealth").status_code == 401
    _, path, body = net.sealed("/v1/withdraw", json.dumps({"task_ids": ["0" * 32]}).encode())
    head = auth.sign(VALI, "POST", path, body, a)
    assert net.http.post(path, content=bytes([body[0] ^ 1]) + body[1:], headers=head).status_code == 401
    assert net.http.post(path, content=body, headers=head).status_code == 200


def test_oversized_request_is_refused_before_the_signature_is_checked(net):
    a = net.person(net.join())
    assert net.ask(VALI, a, "POST", "/v1/tasks", b"x" * (MAX_REQUEST + 1)).status_code == 413


def test_no_chain_means_no_answers_rather_than_open_doors(net):
    a = net.person(net.join())
    blind = TestClient(make_miner_app(net.station, Watcher(lambda: 1 / 0), net.nonces, {VALI.name}, net.key))
    assert blind.get("/v1/health", headers=auth.sign(VALI, "GET", "/v1/health", b"", a)).status_code == 503


@pytest.mark.parametrize("clip", ["../station.sqlite", "..%2f..%2fstation.sqlite", "x" * 32, "A" * 32, "0" * 31])
def test_path_tricks_in_a_clip_name_find_nothing(net, clip):
    a = net.person(net.join())
    assert net.ask(VALI, a, path=f"/v1/clips/{clip}").status_code in (400, 401, 404, 422)


def test_garbage_and_extra_fields_are_refused(net):
    a = net.person(net.join())
    for body in (b"", b"[]", b"{", b'{"task_ids":[]}', b'{"task_ids":["' + b"0" * 32 + b'"],"extra":1}'):
        assert net.ask(VALI, a, "POST", "/v1/withdraw", body).status_code == 400


def test_task_for_somebody_else_is_refused(net):
    a, b = net.join(), net.join()
    net.s.tick()
    body = next(c for m, u, c in net.sent_bytes if u.endswith("/v1/tasks"))
    who = json.loads(body)["task"]["person"]
    other = next(k for k in (net.person(a), net.person(b)) if k != who)
    assert net.ask(VALI, other, "POST", "/v1/tasks", body).status_code == 400


# ---------------------------------------------------------- sealed on the way

def test_nobody_on_the_way_can_hear_a_voice_or_read_an_answer(net):
    ears = [net.join("ear", roles=("listen",)) for _ in range(6)]
    net.qualify(ears), net.drain(ears)
    a = net.join("speaker")
    net.raw.clear()
    net.s.tick(), net.speak(a), net.s.tick()
    assert len(net.raw) > 10 and not any(b"task" in x or b"fLaC" in x or b"ZkxhQ" in x for x in net.raw)      # ZkxhQ is fLaC in base64
    _, path, _ = net.sealed("/v1/results?after=0")
    r = net.http.get(path, headers=auth.sign(VALI, "GET", path, b"", net.person(a)))
    assert r.status_code == 200 and b"clip" not in r.content


def test_reply_that_did_not_come_from_the_named_station_is_ignored(net):
    a = net.person(net.join())
    impostor = seal.StationKey(net.folder / "impostor.key")
    net.members[a] = replace(net.members[a], key=impostor.public)
    with pytest.raises(Unreachable):
        net.miners.results(a)
    http = httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(404, stream=httpx.ByteStream(b"{}"))))
    with pytest.raises(Unreachable):            # not "that clip is gone", which would throw the round away
        Miners(VALI, net.watch, public=False, http=http).clip(a, "0" * 32)


def test_nothing_is_sent_to_someone_who_published_no_key(net):
    a = net.person(net.join())
    net.members[a] = replace(net.members[a], key=None)
    with pytest.raises(Unreachable):
        net.miners.results(a)
    assert not net.sent_bytes


def test_changed_status_or_body_is_noticed(tmp_path):
    key = seal.StationKey(tmp_path / "k")
    assert seal.StationKey(tmp_path / "k").public == key.public and (tmp_path / "k").stat().st_mode & 0o077 == 0
    box, half = seal.ask(key.public)
    theirs = key.box(half)
    assert theirs.open_request(box.seal_request(b"hello")) == b"hello"
    sent = theirs.seal_reply(404, b"gone")
    assert box.open_reply(404, sent) == b"gone"
    for status, data in ((200, sent), (404, sent[:-1] + bytes([sent[-1] ^ 1])), (404, b"")):
        with pytest.raises(seal.NotSealed):
            box.open_reply(status, data)
    for bad in ("", "zz", "00" * 31, "00" * 32):
        with pytest.raises(seal.NotSealed):
            key.box(bad)


# ------------------------------------------------------ whose work is whose

def test_one_validator_never_sees_anothers_results_or_clips(net):
    a = net.join()
    net.s.tick()
    net.speak(a)
    me = net.person(a)
    mine = net.ask(VALI, me, path="/v1/results?after=0").json()["results"]
    clip = mine[0]["result"]["clip_id"]
    assert net.ask(RIVAL, me, path="/v1/results?after=0").json()["results"] == []
    assert net.ask(RIVAL, me, path=f"/v1/clips/{clip}").status_code == 404
    assert net.ask(VALI, me, path=f"/v1/clips/{clip}").status_code == 200


def test_one_person_cannot_be_asked_for_anothers_results(net):
    a, b = net.join(), net.join()
    net.s.tick()
    net.speak(a)
    clip = net.ask(VALI, net.person(a), path="/v1/results?after=0").json()["results"][0]["result"]["clip_id"]
    assert net.ask(VALI, net.person(b), path="/v1/results?after=0").json()["results"] == []
    assert net.ask(VALI, net.person(b), path=f"/v1/clips/{clip}").status_code == 404


def test_rival_cannot_withdraw_our_task(net):
    a = net.join()
    net.s.tick()
    task = net.state(a)["speak"]["task"]["task_id"]
    body = json.dumps({"task_ids": [task]}).encode()
    assert net.ask(RIVAL, net.person(a), "POST", "/v1/withdraw", body).status_code == 200
    assert net.state(a)["speak"]["task"]["task_id"] == task


def test_someone_who_deleted_everything_can_come_back_with_the_same_hotkey(net):
    a = net.join("a")
    who = net.person(a)
    net.s.tick(), net.speak(a), net.s.tick()
    net.call(a, "POST", "leave")
    b = net.station.invite("back", ["speak"], ["ego"], who)
    net.keys[b] = net.keys[a]
    assert net.state(b)["step"] == "consent"            # and is asked again
    net.call(b, "POST", "agree", json={"adult": True, "testing": True})
    net.s.tick(), net.s.tick()
    assert net.rows("SELECT status FROM clips") == [{"status": "withdrawn"}]
    net.speak(b), net.s.tick()
    assert sorted(c["status"] for c in net.rows("SELECT status FROM clips")) == ["waiting", "withdrawn"]


def test_two_people_cannot_share_a_hotkey(net):
    a = net.join()
    with pytest.raises(ValueError):
        net.station.invite("copy", ["speak"], ["ego"], net.person(a))
    with pytest.raises(ValueError):
        net.station.invite("typo", ["speak"], ["ego"], "not-a-hotkey")


# ----------------------------------------------------------- whole rounds

def test_whole_round_over_signed_requests(net):
    ears = [net.join("ear", roles=("listen",)) for _ in range(6)]
    net.qualify(ears), net.drain(ears)
    a = net.join("speaker")
    decided(net, ears, a)
    decided(net, ears, a, dishonest=ears[:3])
    assert sorted(c["status"] for c in net.rows("SELECT * FROM clips WHERE status<>'gold'")) == ["failed", "passed"]


def test_listen_task_never_says_who_spoke_or_which_picture_is_right(net):
    ears = [net.join("ear", roles=("listen",)) for _ in range(6)]
    net.qualify(ears), net.drain(ears)
    a = net.join("speaker")
    net.s.tick()
    net.speak(a)
    net.sent_bytes.clear()
    net.s.tick()
    tasks = [json.loads(c) for m, u, c in net.sent_bytes if u.endswith("/v1/tasks") and b'"listen"' in c]
    assert len(tasks) >= 5
    clip = net.rows("SELECT id, round FROM clips WHERE status='waiting'")[0]
    for t in tasks:
        assert set(t["task"]) == set(ListenTask.model_fields) and set(t["task"]["pictures"][0]) == set(Picture.model_fields)
        text = json.dumps(t)
        for secret in (net.person(a), clip["id"], clip["round"], "target", "purpose", "gold", "panel"):
            assert secret not in text


def test_two_hotkeys_of_one_coldkey_never_judge_together(net):
    ears = [net.join("ear", roles=("listen",)) for _ in range(5)] + [
        net.join("twin", roles=("listen",), cold="twins") for _ in range(2)] + [net.join("friend", roles=("listen",), cold="speaker's")]
    net.qualify(ears), net.drain(ears)
    a = net.join("speaker", cold="speaker's")
    decided(net, ears, a, n=3)
    seats = net.rows("SELECT s.clip, s.listener FROM seats s WHERE purpose='panel' AND state<>'closed'")
    twins, friend = {net.person(x) for x in ears[5:7]}, net.person(ears[7])
    assert seats and friend not in {s["listener"] for s in seats}
    for c in {s["clip"] for s in seats}:
        assert len([s for s in seats if s["clip"] == c and s["listener"] in twins]) <= 1


def test_same_recording_from_two_people_pays_only_the_first(net):
    a, b = net.join(), net.join()
    net.s.tick()
    same = synthetic_tune(7)
    net.speak(a, same)
    net.s.tick()
    net.speak(b, same)
    net.s.tick()
    assert sorted(c["status"] for c in net.rows("SELECT * FROM clips")) == ["duplicate", "waiting"]


def test_station_going_dark_loses_nothing(net):
    ears = [net.join("ear", roles=("listen",)) for _ in range(6)]
    net.qualify(ears), net.drain(ears)
    a = net.join("speaker")
    net.s.tick()
    net.speak(a)
    net.down = True
    for _ in range(3):
        net.s.tick()                    # no answer, no crash, nothing decided
    assert not net.rows("SELECT 1 FROM clips WHERE status='waiting'")
    net.down = False
    net.t += 16                         # the pause after a failure
    finish(net, ears)
    net.s.tick()
    assert [c["status"] for c in net.rows("SELECT * FROM clips WHERE status<>'gold'")] == ["passed"]


def test_validator_restart_mid_panel_neither_loses_nor_doubles_votes(net):
    ears = [net.join("ear", roles=("listen",)) for _ in range(6)]
    net.qualify(ears), net.drain(ears)
    a = net.join("speaker")
    net.s.tick()
    net.speak(a)
    net.s.tick()
    for x in ears[:3]:
        net.listen(x)
    net.restart()
    finish(net, ears)
    clip = net.rows("SELECT * FROM clips WHERE status<>'gold'")
    assert [c["status"] for c in clip] == ["passed"]
    voters = [s["listener"] for s in net.rows("SELECT * FROM seats WHERE clip=? AND state='answered'", clip[0]["id"])]
    assert len(voters) == len(set(voters)) == 5


def test_leaving_mid_panel_pulls_the_voice_from_every_listener(net):
    ears = [net.join("ear", roles=("listen",)) for _ in range(6)]
    net.qualify(ears), net.drain(ears)
    a = net.join("speaker")
    net.s.tick()
    net.speak(a)
    net.s.tick()
    waiting = [x for x in ears if net.state(x)["listen"]["task"]]
    assert len(waiting) == 5
    assert net.call(a, "POST", "leave").status_code == 200
    net.down = True
    net.s.tick()                        # the news can't get through yet
    net.down = False
    net.t += 16
    net.s.tick(), net.s.tick()
    assert not any(net.state(x)["listen"]["task"] for x in ears)
    assert not list((net.folder / "station" / "to_hear").iterdir())
    assert net.person(a) not in json.dumps(net.rows("SELECT speaker FROM rounds"))


# ---------------------------------------------------- a dishonest station

class Lying:
    """Stands in for one hostile station. It says whatever it's told to."""
    def __init__(self, net, victim, liar, result):
        self.net, self.victim, self.liar, self.result = net, victim, liar, result

    def sources(self): return [self.victim, self.liar]
    def roster(self): return []
    def results(self, source, after=0): return [(after + 1, self.result)] if source == self.liar else []
    def clip(self, source, clip_id): return None
    def give(self, *a): return True
    def cancel(self, *a): pass


def test_station_cannot_answer_for_somebody_elses_listener_or_speaker(net):
    ears = [net.join("ear", roles=("listen",)) for _ in range(6)]
    net.qualify(ears), net.drain(ears)
    a = net.join("speaker")
    net.s.tick()
    round_ = net.rows("SELECT task_id FROM rounds WHERE state='open' AND speaker=?", net.person(a))[0]["task_id"]
    net.s.station = Lying(net, net.person(a), STRANGER.name, SpeakResult(task_id=round_, status="skipped"))
    net.s.tick()
    assert net.rows("SELECT state FROM rounds WHERE task_id=?", round_) == [{"state": "open"}]
    net.s.station = net.miners
    net.speak(a)
    net.s.tick()
    seat = net.rows("SELECT * FROM seats WHERE state='open' AND purpose='panel'")[0]
    net.s.station = Lying(net, seat["listener"], STRANGER.name, ListenResult(task_id=seat["task_id"], pick=0, language_ok="yes", answer_ms=1))
    net.s.tick()
    assert net.rows("SELECT state FROM seats WHERE task_id=?", seat["task_id"]) == [{"state": "open"}]


@pytest.mark.parametrize("key", [bytes(32), bytes([1]) + bytes(31)])
def test_a_useless_key_stops_nobody_else(net, key):
    """One hotkey publishing a key nobody can use used to stop every round, and then all pay."""
    evil, good = net.person(net.join("evil")), net.join("good")
    net.members[evil] = replace(net.members[evil], key=key)
    net.s.tick()
    assert net.state(good)["speak"]["task"] and not net.rows("SELECT 1 FROM rounds WHERE speaker=?", evil)
    assert seal.from_chain({"algorithm": seal.ALGORITHM, "public_key": "0x" + key.hex()}) is None


def test_a_station_that_names_no_language_stops_nobody_else(net, monkeypatch):
    evil, good = net.person(net.join("evil")), net.join("good")
    real = net.miners._read
    monkeypatch.setattr(net.miners, "_read", lambda who, path, kind: Health(here=True, roles=["speak"], seen_s_ago=0)
                        if (who, path) == (evil, "/v1/health") else real(who, path, kind))
    net.s.tick()
    assert net.state(good)["speak"]["task"]


def test_one_persons_trouble_stops_nobody_else(net, monkeypatch):
    evil, good = net.person(net.join("evil")), net.join("good")
    real = net.s._new_rounds

    def broken(con, p, here):
        real(con, p, here)
        if p["person"] == evil:
            raise ValueError("anything at all")
    monkeypatch.setattr(net.s, "_new_rounds", broken)
    net.s.tick()
    assert net.state(good)["speak"]["task"] and not net.rows("SELECT 1 FROM rounds WHERE speaker=?", evil)


def test_trouble_with_rounds_does_not_hold_up_pay(payer, monkeypatch):
    ears, a = crowd(payer), payer.join("speaker")
    v = payer.make()
    decided(payer, ears, a)
    payer.t += 101

    def broken():
        raise RuntimeError("anything at all")
    monkeypatch.setattr(v.scheduler, "tick", broken)
    with pytest.raises(RuntimeError):
        v.step()
    assert payer.chain.sent


def test_leaving_and_coming_back_does_not_give_a_second_vote(net):
    """Someone with their own station can delete everything and return with the same coldkey. Their first answer still counts, so the next can't."""
    ears = [net.join("ear", roles=("listen",)) for _ in range(5)]
    net.qualify(ears), net.drain(ears)
    a = net.join("speaker")
    net.s.tick()
    net.speak(a)
    net.s.tick()
    clip = net.rows("SELECT id FROM clips WHERE status='waiting'")[0]["id"]
    evil = ears[0]
    cold = net.members[net.person(evil)].coldkey
    while not net.rows("SELECT 1 FROM seats WHERE clip=? AND listener=? AND state='answered'", clip, net.person(evil)):
        assert net.listen(evil)
        net.s.tick()
    net.station.leave(evil)
    net.s.tick()
    assert net.rows("SELECT owner FROM heard_by WHERE clip=?", clip) == [{"owner": cold}]
    back = net.join("ear", roles=("listen",), cold=cold)
    net.qualify([back])
    net.t += sched.LISTEN_S + sched.GRACE_S + 5
    for _ in range(5):
        net.state(back)
        net.s.tick()
    assert not net.rows("SELECT 1 FROM seats WHERE clip=? AND listener=?", clip, net.person(back))


def test_a_slow_or_broken_station_is_asked_less_and_less(net):
    a = net.person(net.join())
    calls = []

    def fail(request):
        calls.append(1)
        raise httpx.ConnectError("down")
    m = Miners(VALI, net.watch, public=False, now=lambda: net.t, http=httpx.Client(transport=httpx.MockTransport(fail)))
    for _ in range(600):
        with pytest.raises(Unreachable):
            m.results(a)
        net.t += 1
    assert len(calls) <= 6


def test_strangers_cannot_fill_the_miner_ports_memory(net, monkeypatch):
    """Anyone can name a trusted validator in a header, so only a few unproven bodies are held at once."""
    import asyncio
    from station import miner_api
    monkeypatch.setattr(miner_api, "BODY_S", 1)
    a = net.person(net.join())
    app = make_miner_app(net.station, net.watch, net.nonces, {VALI.name}, net.key)
    head = [(k.lower().encode(), v.encode()) for k, v in auth.sign(VALI, "POST", "/v1/tasks", b"", a).items()]
    taken = []

    async def one():
        said, started = [], [False]

        async def receive():
            if started[0]:
                await asyncio.sleep(5)
            started[0] = True
            taken.append(1)
            return {"type": "http.request", "body": b"x" * 1000, "more_body": True}

        async def send(m):
            said.append(m)
        await app({"type": "http", "method": "POST", "path": "/v1/tasks", "raw_path": b"/v1/tasks", "query_string": b"", "headers": head,
                   "http_version": "1.1", "scheme": "http", "server": ("x", 1), "client": ("y", 1), "asgi": {"version": "3.0"}}, receive, send)
        return said[0]["status"]

    async def everyone():
        crowd = asyncio.gather(*(one() for _ in range(40)))
        await asyncio.sleep(0.3)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://x") as c:     # the real one still gets through
            _, sent, _ = net.sealed("/v1/health")
            assert (await c.get(sent, headers=auth.sign(VALI, "GET", sent, b"", a))).status_code == 200
        return await crowd
    said = asyncio.run(everyone())
    assert len(taken) <= miner_api.EACH and set(said) == {408, 503}


@pytest.mark.parametrize("reply", [b"", b"nonsense", b'{"results":[{"n":-1}]}', b"x" * 300_000, b'{"results":[],"extra":1}'])
def test_nonsense_from_a_station_is_ignored(net, reply):
    a = net.person(net.join())
    http = httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(200, stream=httpx.ByteStream(reply))))
    with pytest.raises(Unreachable):
        Miners(VALI, net.watch, public=False, http=http).results(a)


def test_packed_reply_is_never_unpacked(net):
    a = net.person(net.join())
    bomb = gzip.compress(b" " * 50_000_000)
    http = httpx.Client(transport=httpx.MockTransport(
        lambda _: httpx.Response(200, headers={"Content-Encoding": "gzip"}, stream=httpx.ByteStream(bomb))))
    with pytest.raises(Unreachable):
        Miners(VALI, net.watch, public=False, http=http).results(a)


def test_station_cannot_send_us_somewhere_else(net):
    a, seen = net.person(net.join()), []

    def answer(request):
        seen.append(request.url.host)
        return httpx.Response(307, headers={"Location": "http://169.254.169.254/secret"}, stream=httpx.ByteStream(b""))
    http = httpx.Client(transport=httpx.MockTransport(answer), follow_redirects=False)
    with pytest.raises(Unreachable):
        Miners(VALI, net.watch, public=False, http=http).results(a)
    assert seen == ["10.0.0.5"]


@pytest.mark.parametrize("address", ["10.0.0.5:80", "127.0.0.1:80", "169.254.169.254:80", "192.168.1.1:80", "[::1]:80"])
def test_private_addresses_are_never_called_on_a_public_network(net, address):
    a = net.person(net.join())
    net.members[a] = Member(9, a, "c", False, address)
    with pytest.raises(Unreachable):
        Miners(VALI, net.watch, public=True, http=net.http).results(a)
    assert not net.sent_bytes


# --------------------------------------------------------- pay to the chain

class FakeChain:
    def __init__(self):
        self.sent, self.down, self.block = [], False, 7

    def execute(self, step, wallet):
        if self.down:
            raise RuntimeError("no chain")
        self.sent.append(dict(zip(step.uids, step.weights)))
        return type("R", (), dict(success=True, message="", extrinsic_id="7-1", block_hash="0x1", data={}))()

    def read(self, what, netuid):
        return {1: self.sent[-1]} if self.sent else {}


@pytest.fixture
def payer(net, monkeypatch):
    monkeypatch.setattr(running, "RETRY_S", 0)
    net.chain = FakeChain()

    def make():
        e = Epochs(net.s, GAP, capacity=2)
        run = evidence.Run(net.folder / "run")
        if not run.n:
            run.add("start", **running.setup("local", 2, VALI.name, e, 100, "0" * 40, True))
        return Validator(net.s, e, net.chain, VALI, 2, net.watch, run, 100, now=lambda: net.t)
    net.make = make
    return net


def crowd(net):
    ears = [net.join("ear", roles=("listen",)) for _ in range(6)]
    net.qualify(ears), net.drain(ears)
    return ears


def kinds(net):
    return [e["kind"] for e in evidence.read(net.folder / "run")]


def test_votes_become_weights_and_the_record_checks_out(payer):
    ears, a, cheat = crowd(payer), payer.join("speaker"), payer.join("cheat")
    v = payer.make()
    decided(payer, ears, a)
    payer.speak(cheat)
    finish(payer, ears, dishonest=ears)
    payer.t += 101
    v.step()
    payer.t += 30
    v.step()
    assert kinds(payer) == ["start", "epoch", "sent", "seen", "paid"]
    paid = {payer.graph().members[k].uid for k in (payer.person(a), payer.person(cheat))}
    uid = {k: m.uid for k, m in payer.members.items()}
    got = payer.chain.sent[0]
    assert got[uid[payer.person(a)]] > 0 and uid[payer.person(cheat)] not in got and paid
    assert sum(got.values()) == pytest.approx(1)
    said = {}
    verify.check_run(payer.folder / "run", lambda c, ok, detail="": said.__setitem__(c, ok))
    # `net` turns two rules off, and that has to be noticed. Everything else holds
    assert [c for c, ok in said.items() if not ok] == ["The rules are the ones in this code, and all of them are written down"]


def test_a_paid_clip_becomes_a_lesson_only_if_its_speaker_said_yes(payer, monkeypatch):
    """From the same recording: pay for the speaker, set by votes, and a lesson for an AI team, with the speaker's say."""
    from station.learn import Learning
    from station.school import school_app
    monkeypatch.setattr(sched, "EXAM_SHARE", 0)
    payer.s.school = True
    ears, yes, no = crowd(payer), payer.join("yes"), payer.join("no")
    choose = lambda token, learn: payer.call(token, "POST", "choices", json={"public_demo": False, "research": False, "learn": learn})  # noqa: E731
    choose(yes, True)
    v = payer.make()
    decided(payer, ears, yes), decided(payer, ears, no)
    payer.t += 101
    v.step()
    pay = payer.chain.sent[0]
    assert all(pay[payer.members[payer.person(x)].uid] > 0 for x in (yes, no))      # saying no costs nothing
    owner, web = {"Authorization": "Bearer " + "k" * 32}, TestClient(school_app(Learning(payer.s, payer.s, lambda: payer.t), "k" * 32))
    key = web.post("/api/owner/team", json={"name": "Lab", "languages": ["ego"]}, headers=owner).json()["key"]
    ask = lambda path: web.get("/api/ai/" + path, headers={"Authorization": "Bearer " + key})  # noqa: E731
    page = ask("lessons?language=ego").json()
    paid = {c["id"]: c["speaker"] for c in payer.rows("SELECT c.id, r.speaker FROM clips c JOIN rounds r ON r.task_id=c.round WHERE c.status='passed'")}
    assert [paid[x["id"]] for x in page["lessons"]] == [payer.person(yes)] and len(paid) == 2
    lesson = page["lessons"][0]["id"]
    assert ask("sound/" + lesson).content[:4] == b"fLaC"
    assert payer.person(yes) not in json.dumps(page) and "learn" not in (payer.folder / "run" / "00001-epoch.json").read_text()
    choose(yes, False)                                                              # a change of mind reaches the school
    payer.s.tick()
    assert ask("sound/" + lesson).status_code == 403 and ask("lessons?language=ego").json()["delete"] == [lesson]
    choose(yes, True)
    payer.s.tick()
    assert ask("sound/" + lesson).status_code == 200
    payer.t += sched.YES_LASTS_S + 1                                                # and a yes nobody repeats runs out
    assert ask("sound/" + lesson).status_code == 403


def test_the_subnet_draws_no_lessons_unless_there_is_a_school(payer):
    ears, a = crowd(payer), payer.join("speaker")
    decided(payer, ears, a)
    assert {c["exam"] for c in payer.rows("SELECT exam FROM clips")} == {None}


def test_unreachable_chain_delays_pay_but_never_loses_or_doubles_it(payer):
    ears, a = crowd(payer), payer.join("speaker")
    v = payer.make()
    decided(payer, ears, a)
    payer.chain.down = True
    payer.t += 101
    for _ in range(3):
        v.step()
        payer.t += 101
    assert kinds(payer) == ["start", "epoch"]        # closed once, waiting, and nothing else closes behind it
    v = payer.make()                                 # and the validator is restarted meanwhile
    payer.chain.down = False
    v.step()
    assert payer.chain.sent[0][payer.members[payer.person(a)].uid] > 0
    payer.t += 101
    v.step()
    assert payer.members[payer.person(a)].uid not in payer.chain.sent[1]     # the clip was paid once


def test_crash_right_after_sending_is_still_written_down(payer):
    v = payer.make()
    payer.t += 101
    real, v.run.add = v.run.add, lambda kind, **b: (_ for _ in ()).throw(OSError("power cut")) if kind == "sent" else real(kind, **b)
    with pytest.raises(OSError):
        v.step()
    payer.make().step()
    assert kinds(payer) == ["start", "epoch", "sent", "seen", "paid"] and len(payer.chain.sent) == 1


def test_next_epoch_waits_until_the_chain_has_paid_on_the_last_one(payer):
    """New weights replace old ones. Sent too early, they'd take the pay from everyone in the epoch before."""
    ears, a = crowd(payer), payer.join("speaker")
    v = payer.make()
    decided(payer, ears, a)
    payer.last_step = 7                 # the chain last worked out pay before it had these weights
    payer.t += 101
    v.step()
    for _ in range(3):
        payer.t += 101
        v.step()
    assert kinds(payer) == ["start", "epoch", "sent", "seen"] and len(payer.chain.sent) == 1
    v = payer.make()                    # still true after a restart
    payer.t += 101
    v.step()
    assert len(payer.chain.sent) == 1
    payer.last_step = 8
    v.step()
    assert kinds(payer)[4:6] == ["paid", "epoch"] and len(payer.chain.sent) == 2


def test_weights_that_never_show_up_do_not_stop_pay_for_good(payer):
    v = payer.make()
    payer.last_step = 0
    payer.t += 101
    v.step()
    payer.t += running.PATIENCE * 100 - 1
    v.step()
    assert len(payer.chain.sent) == 1
    payer.t += 2
    v.step()
    assert len(payer.chain.sent) == 2


def test_quiet_epoch_burns_everything(payer):
    v = payer.make()
    payer.t += 101
    v.step()
    assert payer.chain.sent == [{0: 1.0}]


def test_clip_short_of_votes_after_a_judge_is_caught_goes_back_and_is_paid_later(payer):
    ears, a = crowd(payer), payer.join("speaker")
    v = payer.make()
    decided(payer, ears, a)
    judge = payer.rows("SELECT listener FROM seats WHERE purpose='panel'")[0]["listener"]
    with payer.s.db() as con:           # every known answer they gave turns out wrong
        con.execute("UPDATE seats SET pick=(pick+1)%6 WHERE purpose='gold' AND listener=?", (judge,))
    payer.t += 101
    v.step()
    assert payer.members[payer.person(a)].uid not in payer.chain.sent[0]
    finish(payer, ears)
    payer.t += 101
    v.step()
    assert payer.chain.sent[1][payer.members[payer.person(a)].uid] > 0


def test_second_panel_short_of_votes_is_refilled_not_stuck(payer, monkeypatch):
    monkeypatch.setattr(sched, "AUDIT_SHARE", 1.0)
    ears = [payer.join("ear", roles=("listen",)) for _ in range(12)]
    payer.qualify(ears), payer.drain(ears)
    a, v = payer.join("speaker"), payer.make()
    decided(payer, ears, a)
    finish(payer, ears, pending="status='passed' AND audit_passed IS NULL")
    judge = payer.rows("SELECT listener FROM seats WHERE purpose='audit'")[0]["listener"]
    with payer.s.db() as con:
        con.execute("UPDATE seats SET pick=(pick+1)%6 WHERE purpose='gold' AND listener=?", (judge,))
    monkeypatch.setattr(sched, "AUDIT_SHARE", 0.0)
    payer.t += 101
    v.step()
    finish(payer, ears, pending="status='passed' AND audit=1 AND audit_passed IS NULL")
    payer.t += 101
    v.step()
    assert payer.chain.sent[1][payer.members[payer.person(a)].uid] > 0


def test_second_panel_is_only_drawn_when_it_can_be_filled(payer, monkeypatch):
    """Eight listeners can't make two panels of five. Before this rule, one in seven clips was never paid."""
    monkeypatch.setattr(sched, "AUDIT_SHARE", 1.0)
    ears, a, v = crowd(payer), payer.join("speaker"), payer.make()
    decided(payer, ears, a)
    assert payer.rows("SELECT audit FROM clips WHERE status='passed'") == [{"audit": 0}]
    payer.t += 101
    v.step()
    assert payer.chain.sent[0][payer.members[payer.person(a)].uid] > 0


def test_second_panel_that_never_comes_stops_blocking_pay_after_a_day(payer, monkeypatch):
    monkeypatch.setattr(sched, "AUDIT_SHARE", 1.0)
    ears = [payer.join("ear", roles=("listen",)) for _ in range(10)]
    payer.qualify(ears), payer.drain(ears)
    a, v = payer.join("speaker"), payer.make()
    decided(payer, ears, a)
    first = {s["listener"] for s in payer.rows("SELECT listener FROM seats WHERE purpose='panel'")}
    one = next(x for x in ears if payer.person(x) not in first)
    payer.s.tick()
    payer.listen(one)                   # one of five turns up, then nobody
    payer.t += 101
    v.step()
    assert payer.members[payer.person(a)].uid not in payer.chain.sent[0]
    payer.t += 24 * 3600
    v.step(), v.step()
    paid = payer.chain.sent[-1]
    assert paid[payer.members[payer.person(a)].uid] > 0 and paid[payer.members[payer.person(one)].uid] > 0


def test_uid_that_changed_hands_never_gets_the_old_owners_pay():
    m = {k: Member(n, k, k, False, None) for n, k in enumerate(("burn", "new"))}
    assert chain_weights.by_uid({"old": 0.5, "burn": 0.5}, Graph(1, "burn", m), "burn") == {0: 1.0}


def test_mainnet_is_never_open():
    for name in ("finney", "main", "wss://entrypoint-finney.opentensor.ai:443"):
        with pytest.raises(SystemExit):
            connect(name)


def test_made_up_rates_are_refused_off_the_local_chain(tmp_path):
    from validator.__main__ import load_benchmark
    p = tmp_path / "rates.json"
    p.write_text(json.dumps({"simulated": True, "languages": GAP}))
    assert load_benchmark(p, "local") == (GAP, True) and load_benchmark(None, "local") == ({}, False)
    with pytest.raises(SystemExit):
        load_benchmark(p, "test")


def test_older_database_is_upgraded_without_losing_anyone(tmp_path):
    import sqlite3
    from station import store
    folder = tmp_path / "s"
    folder.mkdir()
    con = sqlite3.connect(folder / "station.sqlite")
    con.executescript(store.SCHEMA)
    con.execute("INSERT INTO people(id,link_hash,label,roles,languages) VALUES('a','h','x','[]','[]')")
    con.commit(), con.close()
    for _ in range(2):
        s = store.Station(folder)
    with s.db() as con:
        assert dict(con.execute("SELECT id, hotkey FROM people").fetchone()) == {"id": "a", "hotkey": None}


# ------------------------------------------------------ what people on the subnet agree to, and what they see

def test_people_on_the_subnet_agree_to_words_that_say_results_are_public(net):
    token = net.join("a", agree=False)
    assert net.state(token)["on_subnet"] is True
    assert net.call(token, "POST", "agree", json={"adult": True, "testing": True}).status_code == 200
    net.s.tick()
    net.speak(token)
    net.s.tick()
    assert [c["consent_version"] for c in net.rows("SELECT * FROM clips")] == ["3.1"]


def test_older_consent_does_not_cover_a_public_record(net):
    """Somebody who agreed to the shorter words is asked again, and gets no work until they answer."""
    token = net.join("a")
    with net.station.db() as con:
        con.execute("UPDATE consents SET version='2.1'")
    assert net.state(token)["step"] == "consent" and net.station.roster() == []
    net.s.tick()
    assert net.rows("SELECT * FROM rounds WHERE sent=1 AND state='open'") == []
    assert net.call(token, "POST", "agree", json={"adult": True, "testing": True}).status_code == 200
    assert net.state(token)["step"] == "work" and len(net.station.roster()) == 1


def test_validator_drops_a_clip_whose_consent_does_not_cover_publishing(net):
    """A station could be running older words. The validator checks for itself."""
    token = net.join("a")
    net.s.tick()
    with net.station.db() as con:
        con.execute("INSERT INTO consents(person,version,public_demo,research,screen,at) SELECT person,'2.1',0,0,'en',at+1 FROM consents")      # the newest one counts
    net.speak(token)
    net.s.tick()
    clip, = net.rows("SELECT * FROM clips")
    assert clip["status"] == "no consent" and not net.s.sound(clip["id"]).exists()


def test_phone_shows_only_the_tokens_the_chain_holds(net):
    token = net.join("a")
    page = lambda subnet: TestClient(make_app(net.station, earned_by=lambda k: earned_by(subnet, k))).get(  # noqa: E731
        "/api/state", headers={"Authorization": "Bearer " + token}).json()
    seen, down = Watcher(net.graph), Watcher(lambda: 1 / 0)
    assert page(seen)["earned"] is None          # nothing read from the chain yet, so nothing is claimed
    net.members[net.person(token)] = replace(net.members[net.person(token)], earned=8.62)
    seen.get(), down.get()
    assert page(seen)["earned"] == 8.62 and page(down)["earned"] is None
    assert net.person(token) not in json.dumps(page(seen))
    assert net.state(token)["earned"] is None


def test_hosted_app_without_a_subnet_says_nothing_about_a_public_record(tmp_path):
    w = World(tmp_path)
    s = w.state(w.join("a"))
    assert (s["on_subnet"], s["earned"]) == (False, None)
    with w.station.db() as con:
        assert [c["version"] for c in con.execute("SELECT version FROM consents")] == ["2.3"]


def test_subnet_is_read_from_the_sdks_own_types():
    """Balances carry a unit, and asking for the wrong one is an error that once left the validator blind."""
    from types import SimpleNamespace

    from bittensor import Balance
    from bittensor.metagraph import MetagraphNeuron
    n = MetagraphNeuron(uid=3, hotkey="h", coldkey="c", active=True, validator_permit=False, last_update=0, block_at_registration=0,
                        rank=0.0, trust=0.0, consensus=0.0, incentive=0.25, dividends=0.0, pruning_score=0.0,
                        emission=Balance.from_alpha(1, 2), alpha_stake=Balance.from_alpha(8.5, 2), tao_stake=Balance.from_tao(0),
                        total_stake=Balance.from_alpha(8.5, 2), axon="10.0.0.5:8091", identity=None, commitment=None)
    found = SimpleNamespace(block=20, owner_hotkey="o", neurons=[n], last_step=11)
    # As the private chain answered on 24 December 2026.
    keys = [("h", {"public_key": "0x" + "ab" * 32, "algorithm": 88}), ("other", {"public_key": "0x01", "algorithm": 1})]
    chain = SimpleNamespace(subnets=SimpleNamespace(metagraph=lambda netuid, commitments: found), query_map=lambda item, params: keys)
    assert metagraph.read(chain, 2) == Graph(20, "o", {"h": Member(3, "h", "c", False, "10.0.0.5:8091", 0.25, 8.5, b"\xab" * 32)}, 11)
