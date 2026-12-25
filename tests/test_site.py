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
ROUTES, SITE = json.loads((ROOT / "vercel.json").read_text())["routes"], (WEB / "site.ts").read_text()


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
    assert code.count("fetch('/api/ai')") == 1          # the one request it makes: numbers for the chart, with nothing sent
    assert not re.search(r"fetch\(|XMLHttpRequest|sendBeacon|WebSocket", code.replace("fetch('/api/ai')", ""))


def test_the_site_says_what_the_money_is_worth_and_that_it_is_not_live():
    foot = SITE[SITE.index("const foot"):SITE.index("const head")]
    assert "Prototype" in foot and "no cash value" in foot
    assert "no pay yet" in PAGES["how"] and "Subnet 782 is up, with no pay yet" in PAGES["index"]
    assert "No results from real people yet" in PAGES["results"]
    assert "Simulated, with no real people" in PAGES["cheat"] and "Simulated, with no real people" in PAGES["index"]


def test_the_pass_rule_on_the_site_is_the_fixed_one():
    rule = re.sub(r"<[^>]+>", " ", PAGES["results"])
    protocol = (ROOT / "evidence/PROTOCOL.md").read_text()
    for number in ("48 of 60", "42 of 60"):
        assert number in rule and number.split()[0] in protocol
    assert "8 of 20 or fewer" in rule and "12 of 20 or more" in rule and "24 of 60" in rule


def sent(path):
    """The headers and the destination Vercel gives a path."""
    headers = {}
    for r in ROUTES:
        if "src" in r and (m := re.fullmatch(r["src"], path)):
            headers |= r.get("headers", {})
            if not r.get("continue"):
                return headers, re.sub(r"\$(\d)", lambda g: m[int(g[1])], r["dest"])


def test_both_hosts_send_the_same_page_rules():
    from benchmark import gate1
    for path in ("/", "/how", "/app/speak", "/nothing"):
        assert PAGE_HEADERS.items() <= sent(path)[0].items()
    theirs, ours = sent("/test/p/abc")[0], TestClient(gate1.app).get("/healthz").headers
    assert all(ours[k] == v for k, v in theirs.items()) and len(theirs) == 5


def test_every_address_goes_where_it_should():
    for name in set(PAGES) - {"index", "404", "app"}:
        assert sent("/" + name)[1] == f"/{name}.html"
    assert sent("/app")[1] == sent("/app/listen")[1] == "/app.html" and sent("/test/p/abc")[1] == "/test.html"
    assert sent("/api/clip/1")[1] == "${API_URL}/api/clip/1" and sent("/test/api/k/clip/1")[1] == "${API_URL}/test/api/k/clip/1"
    assert sent("/test/op/k/session.zip")[1] == "${API_URL}/test/op/k/session.zip"


def test_the_server_has_no_pages_and_old_links_still_work(server):
    for old, new in {"/": "/", "/p/abc": "/test/p/abc", "/test/p/abc": "/test/p/abc", "/op/abc": "/test/op/abc"}.items():
        r = server.get(old)
        assert r.status_code == 307 and r.headers["location"] == "https://pages.example" + new
    assert server.get("/app").status_code == 404
    assert server.get("/healthz").json() == {"ok": True}


def test_only_the_owner_can_invite(server):
    body = {"label": "a", "speak": True, "languages": ["ego"], "read_aloud": True}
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
    rows = {a["attack"]: a for a in json.loads((ROOT / "evidence/attacks/system.json").read_text())["attacks"]}
    picks = [n.replace("\\'", "'") for n in re.findall(r"^  \['((?:[^'\\]|\\.)+)', '", SITE[SITE.index("const PICKS"):SITE.index("const row")], re.M)]
    assert set(picks) <= set(rows)
    # the ones that pay best can't be left out, whichever they turn out to be
    assert {n for n, a in rows.items() if a["share_of_honest_pay"] > 0.5} <= set(picks)
    assert not re.search(r"\d+(\.\d+)?% of honest", PAGES["cheat"] + PAGES["index"])
    # what beats us can't be left off the page people try first
    assert {n for n, a in rows.items() if a["within_limit"] is False} <= set(picks)
    assert "A machine voice that says the right thing" in picks


def test_the_run_on_the_site_is_a_published_one_and_never_looks_real():
    run = ROOT / "evidence/runs" / re.search(r"const RUN = '(.+)'", SITE)[1]
    start = json.loads((run / "00000-start.json").read_text())
    assert start["simulated"] and start["network"] == "local"
    assert "Simulated. Scripted people on a private chain." in PAGES["run"] and "no cash value" in PAGES["run"]
    assert not re.search(r"\b\d{2,}\b", re.sub(r"<[^>]+>", "", PAGES["run"]))      # numbers are filled in from the run


def test_every_figure_on_the_home_page_has_a_source():
    from packages.core.scoring import language_gap
    from validator import scheduler
    home, facts = re.sub(r"<!--.*?-->|<[^>]+>", " ", PAGES["index"]), (ROOT / "FACTS.md").read_text()
    wrong = float(re.search(r"^\| Eggon \| ego \| 6\.5 \| ([\d.]+)% \|$", facts, re.M)[1])
    assert "one in three Eggon letters" in home and 30 <= wrong <= 36
    assert "| Hausa | hau | 836.4 |" in facts and "About 270,000" in facts
    assert "One clip in five is a test" in home and scheduler.GOLD_SHARE == 0.2
    assert "About 15 in 100 passed clips" in home and scheduler.AUDIT_SHARE == 0.15
    assert "that language stops paying" in home and language_gap(190, 200, 190, 200) == 0
    runs = [json.loads(f.read_text()) for f in (ROOT / "evidence/runs").glob("*/00000-start.json")]
    assert "as subnet 782" in home and [r["netuid"] for r in runs if r["network"] == "test"] == [782]
    # a new number needs a source here first
    assert set(re.findall(r"\d[\d,.]*\d|\d", home)) == {"270,000", "6.5", "836", "5", "20", "7", "60", "40", "15", "100", "3", "10", "18", "782"}


def test_anyone_can_start_speaking_from_every_page_in_any_language_we_take():
    from packages.core.config import LANGUAGES
    assert 'href="/app"' in SITE[SITE.index("const START"):].split("\n")[0] and SITE.count("${START}") == 2
    assert 'href="/app"' in PAGES["index"] and "<!--pick-->" in PAGES["index"] and "href=\"/app?speak=${code}\"" in SITE
    assert len(LANGUAGES) == 8
    assert "no pay yet" in PAGES["index"].split("</section>")[0]


def test_the_home_page_says_what_is_not_done_yet():
    home = PAGES["index"]
    for said in ("only simulated people have used the app", "Example figures, not measurements", "still looking for our first customer",
                 "with one validator: ours", "we can't detect it yet", "test network, but there's no pay yet"):
        assert said in home, said
    done, waiting = home.split('state-of">')[1].split("</ul>")[0].split("First test with Eggon speakers")
    assert done.count('class="done"') == 4 and 'class="done"' not in waiting
