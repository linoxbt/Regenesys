"""The local chain scripts must never reach a public network or a real wallet."""
import re
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).parents[1] / "scripts"


def test_chain_check_only_connects_to_this_machine():
    code = (SCRIPTS / "chain_check.py").read_text()
    assert set(re.findall(r"bt\.Subtensor\((\w+|\"[^\"]*\")", code)) == {"LOCAL"}
    assert re.search(r'^LOCAL = "ws://127\.0\.0\.1:9944"', code, re.M)


def test_chain_check_never_opens_a_wallet_on_disk():
    assert "bt.Wallet" not in (SCRIPTS / "chain_check.py").read_text()


def test_local_chain_is_pinned_and_only_open_to_this_machine():
    code = (SCRIPTS / "localnet.sh").read_text()
    assert re.search(r"^IMAGE=\S+@sha256:[0-9a-f]{64}$", code, re.M)
    ports = re.findall(r"-p (\S+)", code)
    assert ports and all(p.startswith("127.0.0.1:") for p in ports)


def test_operator_script_only_reaches_the_networks_we_allow():
    from chain import NETWORKS, connect
    code = (SCRIPTS / "subnet.py").read_text()
    assert "Subtensor(" not in code and "ws" + "s://" not in code
    assert set(NETWORKS) == {"local", "test"} and "test." in NETWORKS["test"]      # mainnet never
    for name in ("finney", "main", "wss://entrypoint-finney.opentensor.ai:443"):
        with pytest.raises(SystemExit):
            connect(name)


@pytest.mark.parametrize("args", [["create"], ["join", "--netuid", "2"], ["stake", "--netuid", "2", "--most", "5"],
                                  ["join", "--netuid", "2", "--most", "5", "--hotkey", "a", "b"], ["publish", "--netuid", "2"]])
def test_operator_script_stops_without_a_spending_limit_or_what_it_needs(args, monkeypatch):
    from scripts import subnet
    monkeypatch.setattr("sys.argv", ["subnet.py", args[0], "--wallet", "w", *args[1:]])
    monkeypatch.setattr(subnet, "connect", lambda *a, **k: pytest.fail("it connected"))
    with pytest.raises(SystemExit):
        subnet.main()


def test_operator_script_asks_before_it_spends(monkeypatch):
    from scripts import subnet
    monkeypatch.setattr("sys.argv", ["subnet.py", "join", "--wallet", "w", "--netuid", "2", "--most", "5"])
    monkeypatch.setattr("builtins.input", lambda _: "y")
    monkeypatch.setattr(subnet, "connect", lambda *a, **k: pytest.fail("it connected"))
    with pytest.raises(SystemExit, match="Nothing was sent"):
        subnet.main()


@pytest.mark.parametrize("lost", ["raised", "returned"])
def test_a_stake_whose_answer_was_lost_is_not_sent_again(lost):
    """Trying again could spend twice what the person allowed."""
    bt = pytest.importorskip("bittensor")
    from types import SimpleNamespace as N
    from scripts import subnet
    sent = []

    class Chain:
        def execute(self, step, wallet):
            sent.append(step)
            if lost == "raised":
                raise bt.BittensorError("connection lost while waiting")
            return N(success=False, message="connection lost", data={"submission_outcome_unknown": True})
    key = N(ss58_address="5GrwvaEF5zXb26Fz9rcQpDWS57CtERHpNehXCPcNoHGKutQY")
    with pytest.raises(SystemExit, match="may have gone through"):
        subnet.stake(Chain(), N(hotkey=key), 2, 100)
    assert len(sent) == 1


class Slots:
    """A chain where a new subnet is only allowed every so often. Ours is asked for at 1 token, and costs 2 once somebody takes one."""
    def __init__(self, answers, taken_at=None):
        self.block, self.newest, self.answers, self.taken_at, self.sent = 100, 90, list(answers), taken_at, 0

    def read(self, _):
        from types import SimpleNamespace as N
        if self.taken_at and self.block >= self.taken_at:
            self.newest, self.taken_at = self.block, None
            return N(tao=2.0)
        return N(tao=1.0)

    def execute(self, step, wallet):
        from types import SimpleNamespace as N
        self.sent += 1
        self.block += 1
        what = self.answers.pop(0)
        return N(success=what == "made", message=what, data={"netuid": 9} if what == "made" else {"submission_outcome_unknown": what == "lost"})


def wait_for(chain, monkeypatch, slots=1):
    pytest.importorskip("bittensor")
    from scripts import subnet
    monkeypatch.setattr(subnet, "next_slot", lambda c: (c.newest, c.newest + 20))
    return subnet.create_when_open(lambda: chain, None, 1.2, slots, pause=lambda s: setattr(chain, "block", chain.block + max(1, int(s // 12))))


def test_waiting_for_a_slot_asks_only_as_it_opens_and_makes_one_subnet(monkeypatch):
    chain = Slots(["a rate limit blocked this", "a rate limit blocked this", "made", "made"])
    assert wait_for(chain, monkeypatch) == 9 and chain.sent == 3 and chain.block >= 110


def test_waiting_for_a_slot_never_pays_more_and_goes_on_to_the_next(monkeypatch):
    chain = Slots(["made"], taken_at=109)
    assert wait_for(chain, monkeypatch, slots=2) == 9 and chain.sent == 1 and chain.block >= 128


@pytest.mark.parametrize("answer,says", [("lost", "may have gone through"), ("not enough tokens", "failed")])
def test_waiting_for_a_slot_stops_at_anything_unsure(answer, says, monkeypatch):
    chain = Slots([answer, "made"])
    with pytest.raises(SystemExit, match=says):
        wait_for(chain, monkeypatch, slots=3)
    assert chain.sent == 1


def test_server_does_not_run_as_root():
    text = (SCRIPTS.parent / "Dockerfile").read_text()
    assert "setpriv --reuid=app" in text and "useradd" in text


def test_every_test_the_audit_names_exists():
    audit = (SCRIPTS.parent / "docs" / "AUDIT.md").read_text()
    here = "".join(p.read_text() for p in (SCRIPTS.parent / "tests").glob("test_*.py"))
    named = set(re.findall(r"`(test_\w+)`", audit))
    assert len(named) > 20 and not {n for n in named if f"def {n}(" not in here}
