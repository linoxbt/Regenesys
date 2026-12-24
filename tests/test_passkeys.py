"""Signing in with a passkey. The phone here is software: it makes real keys and real signatures, and no finger."""
import base64
import hashlib
import json
import struct

import cbor2
import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient
from test_open import Open

from station import passkeys
from station.web import make_app

SITE, PLACE = "https://example.org", "example.org"


def b64(x): return base64.urlsafe_b64encode(x).rstrip(b"=").decode()
def raw(x): return base64.urlsafe_b64decode(x + "=" * (-len(x) % 4))


class Phone:
    def __init__(self, site=SITE, place=PLACE, touched=True):
        self.key, self.id = ec.generate_private_key(ec.SECP256R1()), hashlib.sha256(str(id(self)).encode()).digest()
        self.site, self.place, self.flags, self.uses = site, place, 0x05 if touched else 0x01, 0       # 0x04: they proved it's them

    def _said(self, kind, challenge):
        return json.dumps({"type": kind, "challenge": challenge, "origin": self.site, "crossOrigin": False}).encode()

    def make(self, options):
        self.handle, n = options["user"]["id"], self.key.public_key().public_numbers()
        public = cbor2.dumps({1: 2, 3: -7, -1: 1, -2: n.x.to_bytes(32, "big"), -3: n.y.to_bytes(32, "big")})
        data = hashlib.sha256(self.place.encode()).digest() + bytes([self.flags | 0x40]) + struct.pack(">I", 0) + b"\0" * 16 + struct.pack(">H", 32) + self.id + public
        return {"id": b64(self.id), "rawId": b64(self.id), "type": "public-key", "response": {
            "clientDataJSON": b64(self._said("webauthn.create", options["challenge"])),
            "attestationObject": b64(cbor2.dumps({"fmt": "none", "attStmt": {}, "authData": data}))}}

    def touch(self, options, uses=None):
        self.uses = self.uses + 1 if uses is None else uses
        data = hashlib.sha256(self.place.encode()).digest() + bytes([self.flags]) + struct.pack(">I", self.uses)
        said = self._said("webauthn.get", options["challenge"])
        return {"id": b64(self.id), "rawId": b64(self.id), "type": "public-key", "response": {
            "clientDataJSON": b64(said), "authenticatorData": b64(data), "userHandle": self.handle,
            "signature": b64(self.key.sign(data + hashlib.sha256(said).digest(), ec.ECDSA(hashes.SHA256())))}}


class Door(Open):
    def __init__(self, folder):
        super().__init__(folder)
        self.web = TestClient(make_app(self.station, scheduler=self.s, open_doors=True, site=SITE))

    def turn_on(self, token, phone=None):
        phone = phone or Phone()
        options = self.call(token, "POST", "passkey/ask").json()
        return phone, self.call(token, "POST", "passkey", json={"credential": phone.make(options)})

    def ask(self): return self.web.post("/api/signin/ask").json()
    def sign_in(self, credential): return self.web.post("/api/signin", json={"credential": credential})


@pytest.fixture
def w(tmp_path):
    return Door(tmp_path)


def test_someone_signs_in_on_another_phone_and_finds_their_recordings(w):
    a = w.start("yor")
    w.s.tick(), w.speak(a), w.s.tick()
    assert w.state(a)["signed"] is False
    phone, r = w.turn_on(a)
    assert r.status_code == 200, r.text
    assert w.state(a)["signed"] is True
    r = w.sign_in(phone.touch(w.ask()))
    assert r.status_code == 200, r.text
    b = r.json()["key"]
    assert b != a and w.mine(b) == w.mine(a) and len(w.mine(b)) == 1
    w.s.tick()
    assert w.speak(b)[1].json()["counted"] is True and len(w.mine(a)) == 2


def test_nothing_about_a_person_is_asked_or_kept(w, tmp_path):
    a = w.start("yor")
    options = w.call(a, "POST", "passkey/ask").json()
    assert options["user"]["name"].startswith("Regenesys, ") and w.person(a) not in json.dumps(options)
    assert options["authenticatorSelection"]["userVerification"] == "required" and options["attestation"] == "none"
    assert w.ask().get("allowCredentials", []) == []                 # signing in never lists anybody's accounts
    phone, _ = w.turn_on(a)
    key = w.sign_in(phone.touch(w.ask())).json()["key"]
    assert not [f for f in tmp_path.rglob("*") if f.is_file() and key.encode() in f.read_bytes()]


@pytest.mark.parametrize("wrong", [dict(site="https://examp1e.org"), dict(place="examp1e.org"), dict(touched=False)])
def test_a_look_alike_site_or_an_unlocked_phone_is_not_enough(w, wrong):
    a = w.start("yor")
    assert w.turn_on(a, Phone(**wrong))[1].status_code == 403 and w.state(a)["signed"] is False
    phone, _ = w.turn_on(a)
    phone.site, phone.place = wrong.get("site", SITE), wrong.get("place", PLACE)
    phone.flags = 0x05 if wrong.get("touched", True) else 0x01
    assert w.sign_in(phone.touch(w.ask())).status_code == 403


def test_an_answer_works_once_and_only_for_the_question_it_was_given_to(w):
    a, b = w.start("yor"), w.start("yor")
    phone, _ = w.turn_on(a)
    answer = phone.touch(w.ask())
    assert w.sign_in(answer).status_code == 200 and w.sign_in(answer).status_code == 403
    late = phone.touch(w.ask())
    for p in _passkeys(w):
        p.now = lambda: 10**12
    assert w.sign_in(late).status_code == 403
    for p in _passkeys(w):
        p.now = __import__("time").time
    assert w.sign_in(phone.touch({"challenge": b64(b"x" * 32)})).status_code == 403
    mine = Phone().make(w.call(a, "POST", "passkey/ask").json())
    assert w.call(b, "POST", "passkey", json={"credential": mine}).status_code == 403     # somebody else's question
    assert w.call(a, "POST", "passkey", json={"credential": Phone().make(w.ask() | {"user": {"id": "x"}})}).status_code == 403


def _passkeys(w):
    import gc
    return [x for x in gc.get_objects() if isinstance(x, passkeys.Passkeys) and x.station is w.station]


def test_another_key_or_a_copied_one_is_refused(w):
    a = w.start("yor")
    phone, _ = w.turn_on(a)
    thief = Phone()
    thief.id, thief.handle = phone.id, phone.handle
    assert w.sign_in(thief.touch(w.ask())).status_code == 403
    stranger = Phone()
    stranger.handle = phone.handle
    r = w.sign_in(stranger.touch(w.ask()))
    assert r.status_code == 403 and "don't know that passkey" in r.json()["detail"]
    assert w.sign_in(phone.touch(w.ask(), uses=9)).status_code == 200
    assert w.sign_in(phone.touch(w.ask(), uses=3)).status_code == 403             # its count went backwards, so there are two of it
    assert w.turn_on(w.start("yor"), phone)[1].status_code == 403                 # and one passkey opens one account


@pytest.mark.parametrize("junk", [{}, {"id": 5}, {"response": {}}, {"response": {"clientDataJSON": "!!"}}, {"response": {"clientDataJSON": b64(b"[]")}},
                                  {"response": {"clientDataJSON": b64(b'{"challenge": 7}')}}])
def test_nonsense_is_refused_politely(w, junk):
    a = w.start("yor")
    assert w.sign_in(junk).status_code == 403 and w.call(a, "POST", "passkey", json={"credential": junk}).status_code == 403
    good = Phone().make(w.call(a, "POST", "passkey/ask").json())
    good["response"]["attestationObject"] = b64(b"\xff\x00junk")
    assert w.call(a, "POST", "passkey", json={"credential": good}).status_code == 403


def test_signing_out_shuts_this_phone_and_no_other(w):
    a = w.start("yor")
    assert w.call(a, "POST", "signout").status_code == 403           # they'd have no way back
    phone, _ = w.turn_on(a)
    b, c = (w.sign_in(phone.touch(w.ask())).json()["key"] for _ in range(2))
    assert w.call(b, "POST", "signout").status_code == 200 and w.call(b, "GET", "state").status_code == 403
    assert w.state(a)["step"] == w.state(c)["step"] == "work"
    assert w.call(a, "POST", "signout").status_code == 200 and w.call(a, "GET", "state").status_code == 403
    assert w.state(c)["step"] == "work" and w.sign_in(phone.touch(w.ask())).status_code == 200


def test_an_invitation_still_opens_after_signing_out(w):
    a = w.join("a", languages=("yor",))
    w.turn_on(a)
    assert w.call(a, "POST", "signout").status_code == 200 and w.state(a)["step"] == "work"


def test_deleting_everything_takes_the_passkey_and_every_phone_with_it(w):
    a = w.start("yor")
    phone, _ = w.turn_on(a)
    b, c = (w.sign_in(phone.touch(w.ask())).json()["key"] for _ in range(2))
    assert w.call(b, "POST", "leave").status_code == 200
    assert w.state(b)["step"] == "left" and w.call(c, "GET", "state").status_code == 403
    assert w.sign_in(phone.touch(w.ask())).status_code == 403
    with w.station.look() as con:
        assert con.execute("SELECT count(*) FROM passkeys").fetchone()[0] == 0


def test_an_eleventh_sign_in_ends_the_oldest(w):
    a = w.start("yor")
    phone, _ = w.turn_on(a)
    keys = [w.sign_in(phone.touch(w.ask())).json()["key"] for _ in range(passkeys.DEVICES + 1)]
    assert w.call(keys[0], "GET", "state").status_code == 403 and all(w.state(k)["step"] == "work" for k in keys[1:])


def test_a_passkey_waits_for_consent_and_needs_an_address(w, tmp_path):
    token = w.web.post("/api/join", json={"languages": ["yor"]}).json()["key"]
    assert w.call(token, "POST", "passkey/ask").status_code == 403
    without = Open(tmp_path / "other")
    assert without.web.get("/api/open").json()["passkeys"] is None and without.web.post("/api/signin/ask").status_code == 404


def test_a_flood_of_questions_cannot_fill_the_memory(w, monkeypatch):
    p = passkeys.Passkeys(w.station, SITE)
    monkeypatch.setattr(passkeys, "MOST", 50)
    for _ in range(80):
        p.ask()
    assert len(p.asked) == 50
    head = {"X-Forwarded-For": "203.0.113.9"}
    codes = {w.web.post("/api/signin/ask", headers=head).status_code for _ in range(301)}
    assert codes == {200, 429} and w.web.post("/api/signin/ask", headers={"X-Forwarded-For": "203.0.113.8"}).status_code == 200


def test_practice_and_public_answers_need_no_sign_in(w):
    assert w.web.get("/api/open").status_code == w.web.get("/api/ai").status_code == 200
