"""The owner's control page, and the address people save for pay. Everyone here is simulated."""
import pytest
from test_learn import School
from test_open import KEY

from station.store import Station

ALICE = "5GrwvaEF5zXb26Fz9rcQpDWS57CtERHpNehXCPcNoHGKutQY"      # everybody's example address on test chains
OWNER = {"Authorization": "Bearer " + KEY}


@pytest.fixture
def w(tmp_path):
    return School(tmp_path)


def see(w, path): return w.web.get("/api/owner/" + path, headers=OWNER).json()


def known(w, speaker, n=1):
    return w.heard(speaker, n, status="gold")


def test_every_control_needs_the_owners_key(w):
    a = w.start("yor")
    for path in ("overview", "reports", "known", "teams", "sound/" + "0" * 32):
        assert w.web.get("/api/owner/" + path).status_code == 404 and w.call(a, "GET", "owner/" + path).status_code == 404
    for path in ("review", "retire", "invite", "team", "team/decide", "team/stop"):
        assert w.call(a, "POST", "owner/" + path, json={}).status_code in (400, 404)
    assert w.call(a, "POST", "owner/retire", json={"clip": "0" * 32}).status_code == 404


def test_the_overview_counts_people_and_clips_and_names_nobody(w):
    a, b = w.start("yor"), w.start("yor", "hau")
    w.call(b, "GET", "state")
    w.heard(a, 3), w.heard(a, 1, status="failed"), known(w, a, 2), w.web.post("/api/join", json={"languages": ["yor"]})
    x = see(w, "overview")
    yor = next(y for y in x["languages"] if y["code"] == "yor")
    assert x["people"] == 2 and x["today"] == 2 and (yor["people"], yor["passed"], yor["failed"], yor["known"]) == (2, 3, 1, 2)
    assert next(y for y in x["languages"] if y["code"] == "hau")["people"] == 1 and x["consent_recorded"] == []
    assert w.person(a) not in str(x) and a not in str(x)
    w.call(b, "POST", "leave")
    assert see(w, "overview")["people"] == 1


def test_a_wrong_known_answer_can_be_heard_seen_and_taken_out(w):
    a = w.start("yor")
    clip, passed = known(w, a)[0], w.heard(a, 1)[0]
    shown = see(w, "known")
    assert [c["id"] for c in shown["known"]] == [clip] and shown["known"][0]["picture"].startswith("<svg") and "target" not in shown["known"][0]
    assert w.web.get("/api/owner/sound/" + clip, headers=OWNER).content[:4] == b"fLaC"
    assert w.web.get("/api/owner/sound/" + passed, headers=OWNER).status_code == 404         # no reason to hear that one
    assert w.web.post("/api/owner/retire", json={"clip": clip}, headers=OWNER).status_code == 200
    assert see(w, "known")["known"] == [] and w.web.get("/api/owner/sound/" + clip, headers=OWNER).status_code == 404
    assert w.web.post("/api/owner/retire", json={"clip": passed}, headers=OWNER).status_code == 404


def test_someone_can_save_change_and_take_back_a_public_address(w):
    a = w.start("yor")
    assert w.state(a)["wallet"] is None
    assert w.call(a, "POST", "wallet", json={"address": ALICE}).status_code == 200 and w.state(a)["wallet"] == ALICE
    for bad in (ALICE[:-1] + "Z", ALICE.lower(), "abandon ability able about above absent", "0x" + "a" * 40, "", "5" * 48):
        assert w.call(a, "POST", "wallet", json={"address": bad}).status_code == 403
    assert w.state(a)["wallet"] == ALICE
    assert w.call(a, "POST", "wallet", json={"address": None}).status_code == 200 and w.state(a)["wallet"] is None


def test_an_address_puts_nobody_on_the_subnet_and_goes_when_they_leave(w):
    a = w.start("yor")
    w.call(a, "POST", "wallet", json={"address": ALICE})
    s = w.state(a)
    assert s["on_subnet"] is False and s["earned"] is None and s["step"] == "work" and w.station.by_hotkey(ALICE) is None
    assert ALICE not in str(w.station.roster()) + str(see(w, "overview")) + str(w.call(w.start("yor"), "GET", "state").json())
    w.call(a, "POST", "leave")
    assert not [f for f in w.folder.rglob("*.sqlite*") if ALICE.encode() in f.read_bytes() and not f.name.endswith("-wal")]
    with w.station.db() as con:
        assert con.execute("SELECT count(*) FROM people WHERE wallet IS NOT NULL").fetchone()[0] == 0


def test_nobody_saves_an_address_before_agreeing(w):
    token = w.web.post("/api/join", json={"languages": ["yor"]}).json()["key"]
    assert w.call(token, "POST", "wallet", json={"address": ALICE}).status_code == 403
    assert isinstance(w.station, Station)
