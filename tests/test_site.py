"""The public pages, the server without pages, and the rules both hosts must agree on."""
import json
import re
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from station.store import Station
from station.web import PAGE_HEADERS, make_app
from validator.scheduler import Scheduler

ROOT = Path(__file__).resolve().parents[1]
WEB, KEY = ROOT / "web", "k" * 40
PAGES = {f.stem: f.read_text() for f in WEB.glob("*.html")}
VERCEL, SITE = (ROOT / "vercel.ts").read_text(), (WEB / "site.ts").read_text()


@pytest.fixture
def server(tmp_path, monkeypatch):
    monkeypatch.setenv("REGENESYS_DATA", str(tmp_path / "gate1"))
    from station.hosted import hosted
    station = Station(tmp_path / "s")
    scheduler = Scheduler(tmp_path / "v", station)
    c = TestClient(hosted(station, scheduler, "https://pages.example/", KEY), follow_redirects=False)
    c.scheduler, c.station = scheduler, station
    return c


def test_practice_pictures_come_from_the_generator():
    sys.path.insert(0, str(ROOT / "scripts"))
    import practice_rounds
    assert {f.name: f.read_text() for f in practice_rounds.OUT.iterdir()} == practice_rounds.files()


def test_every_link_on_the_site_leads_somewhere():
    links = set(re.findall(r'href="(/[a-z]*)"', "".join(PAGES.values()) + SITE)) | set(re.findall(r"path: '(/[a-z]*)'", SITE))
    assert len(links) >= 8
    assert {x.strip("/") or "index" for x in links} <= set(PAGES)


def test_the_site_never_sends_a_voice_anywhere():
    code = "".join(f.read_text() for f in (WEB / "src/site").glob("*.ts")) + (WEB / "src/sound.ts").read_text()
    assert not re.search(r"fetch\(|XMLHttpRequest|sendBeacon|WebSocket", code)


def test_the_site_says_what_the_money_is_worth_and_that_it_is_not_live():
    foot = SITE[SITE.index("const foot"):SITE.index("const head")]
    assert "no cash value" in foot and "It isn't live" in foot
    assert "no results from real people yet" in PAGES["results"]
    assert "simulations, with no real people" in PAGES["cheat"] and "Simulated, with no real people" in PAGES["index"]


def test_the_pass_rule_on_the_site_is_the_fixed_one():
    rule = re.sub(r"<[^>]+>", " ", PAGES["results"])
    protocol = (ROOT / "evidence/PROTOCOL.md").read_text()
    for number in ("48 of 60", "42 of 60"):
        assert number in rule and number.split()[0] in protocol
    assert "8 of 20 or fewer" in rule and "12 of 20 or more" in rule and "24 of 60" in rule


def test_both_hosts_send_the_same_page_rules():
    from benchmark import gate1
    found = re.findall(r"""'Content-Security-Policy', value: "([^"]+)\"""", VERCEL)
    assert found[0] == PAGE_HEADERS["Content-Security-Policy"]
    ours = TestClient(gate1.app).get("/healthz").headers["Content-Security-Policy"]
    assert found[1] == ours
    for k, v in PAGE_HEADERS.items():
        assert k in VERCEL and (k == "Content-Security-Policy" or f"value: '{v}'" in VERCEL)


def test_the_server_has_no_pages_and_old_links_still_work(server):
    for old, new in {"/": "/", "/p/abc": "/test/p/abc", "/test/p/abc": "/test/p/abc", "/op/abc": "/test/op/abc"}.items():
        r = server.get(old)
        assert r.status_code == 307 and r.headers["location"] == "https://pages.example" + new
    assert server.get("/app").status_code == 404
    assert server.get("/healthz").json() == {"ok": True}


def test_only_the_owner_can_invite(server):
    body = {"label": "a", "speak": True, "languages": ["ego"]}
    for key in ("", "x", KEY + "x"):
        assert server.post("/api/owner/invite", json=body, headers={"Authorization": "Bearer " + key}).status_code in (401, 404)
    head = {"Authorization": "Bearer " + KEY}
    link = server.post("/api/owner/invite", json=body, headers=head).json()["key"]
    assert server.get("/api/state", headers={"Authorization": "Bearer " + link}).json()["roles"] == ["speak"]
    assert server.post("/api/owner/invite", json={**body, "speak": False}, headers=head).status_code == 400
    assert server.post("/api/owner/invite", json={**body, "listen": True, "gold": True}, headers=head).status_code == 400
    assert server.post("/api/owner/invite", json={**body, "gold": True}, headers=head).status_code == 200


def test_no_owner_key_means_no_invites(tmp_path):
    c = TestClient(make_app(Station(tmp_path / "s"), built=None))
    for key in ("", "x"):
        assert c.post("/api/owner/invite", json={"label": "a", "speak": True, "languages": ["ego"]},
                      headers={"Authorization": "Bearer " + key}).status_code in (401, 404)
    with pytest.raises(SystemExit):
        make_app(Station(tmp_path / "t"), built=None, owner_key="short")


def test_a_link_is_checked_before_its_upload_is_read(server):
    from benchmark import gate1
    gate1.setup(5, 2, 8)
    big = b"x" * (6 * 1024 * 1024)      # reading this far would answer 413
    assert server.post("/api/clip/" + "a" * 32, content=big, headers={"Authorization": "Bearer nobody"}).status_code == 403
    assert server.post("/test/api/nobody/clip/abc", content=big).status_code == 404


def test_attack_numbers_on_the_site_come_from_the_results():
    rows = {a["attack"] for a in json.loads((ROOT / "evidence/attacks/simulation.json").read_text())["attacks"]}
    for name in re.findall(r"^  \['((?:[^'\\]|\\.)+)', '", SITE, re.M):
        assert name.replace("\\'", "'") in rows
    assert not re.search(r"\d+(\.\d+)?% of honest", PAGES["cheat"] + PAGES["index"])
