"""The local chain scripts must never reach a public network or a real wallet."""
import re
from pathlib import Path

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
