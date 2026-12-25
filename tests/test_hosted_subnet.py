"""The hosted server's side of the subnet, without a chain. scripts/hosted_round.py runs it on a real private one."""
from __future__ import annotations

import subprocess
import sys
from types import SimpleNamespace

import pytest

pytest.importorskip("bittensor")

from fastapi.testclient import TestClient  # noqa: E402

from chain.metagraph import Graph, Member  # noqa: E402
from station import hosted  # noqa: E402
from station.store import Station  # noqa: E402
from station.subnet import Both, Subnet  # noqa: E402
from station.web import make_app  # noqa: E402
from validator.scheduler import Scheduler  # noqa: E402

OWNER = "owner-key-for-tests-" + "x" * 20


@pytest.fixture
def station(tmp_path):
    return Station(tmp_path / "station")


@pytest.fixture
def subnet(station, tmp_path):
    return Subnet(station, tmp_path / "subnet", "local", 2, "192.0.2.5:4000")


def test_nothing_starts_unless_it_is_asked_for(station, monkeypatch):
    for name in ("SUBNET", "SUBNET_ADDRESS", "RAILWAY_TCP_PROXY_DOMAIN", "RAILWAY_TCP_PROXY_PORT"):
        monkeypatch.delenv(name, raising=False)
    assert hosted.on_subnet(station) is None
    monkeypatch.setenv("SUBNET", "test:5")
    assert hosted.on_subnet(station) is None        # nobody could reach it


@pytest.mark.parametrize("where", ["finney:5", "nonsense", "test:many"])
def test_a_wrong_setting_never_stops_the_app(station, monkeypatch, where):
    monkeypatch.setenv("SUBNET", where)
    monkeypatch.setenv("SUBNET_ADDRESS", "192.0.2.5:4000")
    assert hosted.on_subnet(station) is None


def test_the_same_keys_come_back_and_only_we_can_read_them(station, subnet, tmp_path):
    again = Subnet(station, tmp_path / "subnet", "local", 2, "192.0.2.5:4000")
    assert again.me == subnet.me and again.payer.coldkeypub.ss58_address == subnet.payer.coldkeypub.ss58_address
    assert (tmp_path / "subnet" / "wallets").stat().st_mode & 0o077 == 0


def test_everyone_gets_a_coldkey_of_their_own(subnet):
    made = [subnet.new_place() for _ in range(3)]
    assert sorted(w.hotkey.ss58_address for w in subnet.places()) == sorted(made)
    assert len({w.coldkeypub.ss58_address for w in subnet.places()} | {subnet.payer.coldkeypub.ss58_address}) == 4


def test_the_owner_can_put_somebody_on_the_subnet(station, subnet, tmp_path):
    app_rounds = Scheduler(tmp_path / "validator", station, open_doors=True)
    client = TestClient(make_app(station, "", built=None, owner_key=OWNER, trust_as_gold=app_rounds.trust_as_gold, scheduler=app_rounds,
                                 open_doors=True, site="http://testserver", subnet=subnet))
    asked = {"languages": ["ego"], "listen": True, "read_aloud": True}
    owner = {"Authorization": "Bearer " + OWNER}
    on = client.post("/api/owner/invite", json=asked | {"subnet": True}, headers=owner).json()["key"]
    off = client.post("/api/owner/invite", json=asked, headers=owner).json()["key"]
    assert station.on_subnet(on) == subnet.places()[0].hotkey.ss58_address and station.on_subnet(off) is None
    public = client.get("/api/subnet").json()
    assert public["netuid"] == 2 and public["pay"] is None and not {"payer", "payer_has", "places"} & set(public)
    assert client.get("/api/owner/overview", headers=owner).json()["subnet"]["places"] == 1


def test_a_server_without_a_subnet_says_so(station, tmp_path):
    rounds = Scheduler(tmp_path / "validator", station, open_doors=True)
    client = TestClient(make_app(station, "", built=None, owner_key=OWNER, trust_as_gold=rounds.trust_as_gold, scheduler=rounds, open_doors=True,
                                 site="http://testserver"))
    r = client.post("/api/owner/invite", json={"languages": ["ego"], "listen": True, "read_aloud": True, "subnet": True},
                    headers={"Authorization": "Bearer " + OWNER})
    assert r.status_code == 400 and client.get("/api/subnet").status_code == 404


def test_the_owner_looks_after_both_records_as_one(station, subnet, tmp_path):
    both = Both(Scheduler(tmp_path / "validator", station, open_doors=True), subnet.rounds)
    assert both.summary() == {} and both.reported() == [] and both.known_clips() == []
    with pytest.raises(ValueError):
        both.retire("0" * 32)


class Chain:
    """Just enough of a chain to count what is spent."""
    def __init__(self, balances, price=0.0005):
        self.balances, self.price, self.asked = balances, price, []

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.closed = True

    def read(self, _, coldkey_ss58):
        return SimpleNamespace(tao=self.balances.get(coldkey_ss58, 0.0))

    def query(self, *_):
        return int(self.price * 1e9)


@pytest.fixture
def paid(subnet, monkeypatch):
    """A subnet with one person waiting, a payer with one token, and a list of every step that was sent."""
    import station.subnet as code
    subnet.new_place()
    sent, chain = [], Chain({subnet.payer.coldkeypub.ss58_address: 1.0})
    monkeypatch.setattr(code, "connect", lambda *_: chain)
    monkeypatch.setattr(code.steps, "send", lambda client, step, wallet, *_, **__: sent.append((type(step).__name__, step)))
    subnet.graph.graph, subnet.graph.tried = Graph(1, "owner", {}), float("inf")        # an old copy, from before anyone joined
    return SimpleNamespace(subnet=subnet, chain=chain, sent=sent, now=lambda graph: monkeypatch.setattr(code, "read", lambda *_: graph))


def test_a_place_is_paid_for_and_published(paid):
    paid.now(Graph(1, "owner", {}))
    paid.subnet.settle()
    assert [name for name, _ in paid.sent] == ["Transfer", "BurnedRegister", "ServeAxonTls"] and paid.chain.closed
    assert paid.sent[0][1].amount_tao.tao < 0.01


def test_an_old_copy_of_the_subnet_never_pays_twice(paid):
    w = paid.subnet.places()[0]
    paid.now(Graph(2, "owner", {w.hotkey.ss58_address: Member(1, w.hotkey.ss58_address, "cold", False, None)}))
    paid.subnet.settle()
    assert [name for name, _ in paid.sent] == ["ServeAxonTls"]


@pytest.mark.parametrize("price, has", [(0.5, 1.0), (0.0005, 0.001)])
def test_nothing_is_sent_when_it_costs_too_much_or_the_payer_is_empty(paid, price, has):
    paid.now(Graph(1, "owner", {}))
    paid.chain.price = price
    paid.chain.balances[paid.subnet.payer.coldkeypub.ss58_address] = has
    paid.subnet.settle()
    assert paid.sent == []


def test_our_published_address_stays_while_the_name_still_leads_to_it(subnet, monkeypatch):
    import station.subnet as code
    me = subnet.new_place()
    monkeypatch.setattr(code.socket, "gethostbyname_ex", lambda _: ("x", [], ["192.0.2.9", "192.0.2.5"]))
    assert subnet.where(Graph(1, "owner", {})) == "192.0.2.9"
    assert subnet.where(Graph(1, "owner", {me: Member(1, me, "cold", False, "192.0.2.5:4000")})) == "192.0.2.5"


def test_a_missing_subnet_is_an_ordinary_error(subnet, monkeypatch):
    import station.subnet as code

    def missing(*_):
        raise SystemExit("There's no subnet 2 on this network.")
    monkeypatch.setattr(code, "connect", lambda *_: None)
    monkeypatch.setattr(code, "read", missing)
    assert subnet.graph.get() is None and subnet.status()["block"] is None


def test_the_validator_names_its_code_where_there_is_no_git(monkeypatch):
    """The hosted image has neither a Git folder nor Git."""
    from validator.__main__ import code
    monkeypatch.setenv("PATH", "")
    monkeypatch.setenv("RAILWAY_GIT_COMMIT_SHA", "abc123")
    assert code() == "abc123"


def test_only_the_owner_can_bring_out_the_validators_record(station, subnet, tmp_path):
    from core.evidence import Run
    client = TestClient(make_app(station, "", built=None, owner_key=OWNER, scheduler=Scheduler(tmp_path / "validator", station, open_doors=True),
                                 open_doors=True, site="http://testserver", subnet=subnet))
    owner = {"Authorization": "Bearer " + OWNER}
    assert client.get("/api/owner/record", headers=owner).status_code == 404
    Run(subnet.record).add("start", note="x")
    (subnet.record / "wallet.txt").write_text("not part of it")
    for key in ({}, {"Authorization": "Bearer wrong-" + OWNER}):
        refused = client.get("/api/owner/record", headers=key)
        assert refused.status_code != 200 and "00000" not in refused.text
    files = client.get("/api/owner/record", headers=owner).json()
    assert list(files) == ["00000-start.json"] and files["00000-start.json"] == (subnet.record / "00000-start.json").read_text()


@pytest.mark.parametrize("on_stop", ["time.sleep(0.5); os._exit(0)", "None"], ids=["finishing something", "stuck"])
def test_the_server_never_leaves_its_validator_running(subnet, on_stop):
    subnet.program = subprocess.Popen([sys.executable, "-c", f"""import os, signal, time
signal.signal(signal.SIGTERM, lambda *_: [{on_stop.replace(";", ",")}])
print("ready", flush=True)
while True: time.sleep(0.1)"""], stdout=subprocess.PIPE)
    subnet.program.stdout.readline()
    subnet.close(patience=3 if "sleep" in on_stop else 0.3)
    assert subnet.program.returncode == (0 if "sleep" in on_stop else -9)


def test_no_validator_starts_once_the_server_is_stopping(subnet, monkeypatch):
    started = []
    monkeypatch.setattr("station.subnet.subprocess.Popen", lambda *a, **k: started.append(a))

    def look():         # the server is told to stop just as the validator is about to start
        subnet.close()
        return SimpleNamespace(members={subnet.me: None})
    monkeypatch.setattr(subnet.graph, "get", look)
    subnet._keep_validator()
    assert not started
