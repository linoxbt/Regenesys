"""Compare a testnet record with the public chain, so it isn't only our word. Reads only. Needs `pip install -e ".[chain]"`.

    python scripts/on_chain.py                 every testnet run in evidence/runs
    python scripts/on_chain.py FOLDER

For each set of pay shares the record says was sent, it opens that block and looks for the validator's own signature
on it, for that subnet. Then it reads the validator's shares as they are now. `make verify` checks the sums themselves.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "packages")]

from core import evidence  # noqa: E402


def signed(block, e: dict, validator: str, netuid: int) -> bool:
    """Is what the record points at really there, and is it this validator sending shares for this subnet?"""
    index = int(e["extrinsic"].split("-")[1])
    if block is None or block.hash != e["block_hash"] or index >= len(block.extrinsics):
        return False
    x = getattr(block.extrinsics[index], "value", block.extrinsics[index])
    call = x["call"]
    args = {a["name"]: a["value"] for a in call["call_args"]}
    return x.get("address") == validator and call["call_module"] == "SubtensorModule" and "weights" in call["call_function"] \
        and args.get("netuid") == netuid


def check(entries: list[dict], chain, say) -> None:
    from chain.weights import same, seen
    start, sent = entries[0], [e for e in entries if e["kind"] == "sent"]
    found = [signed(chain.block_info(int(e["extrinsic"].split("-")[0])), e, start["validator"], start["netuid"]) for e in sent]
    say("The chain has every set of shares the record says was sent, signed by this validator", bool(sent) and all(found), f"{sum(found)} of {len(sent)}")
    shown = [e for e in entries if e["kind"] == "seen"]
    uid = next((n.uid for n in chain.subnets.metagraph(start["netuid"], commitments=False).neurons if n.hotkey == start["validator"]), None)
    now = seen(chain, start["netuid"], uid) if uid is not None else {}
    # a validator that kept running has newer shares than an older copy of its record, so this one is only told, never judged
    if shown:
        like = same({int(k): v for k, v in shown[-1]["uids"].items()}, now)
        print(f"        Its shares on the chain now: {now or 'none'}. " + ("The record's last ones are the same." if like else "The record's last ones differ."))


def main() -> int:
    from chain import NETWORKS
    import bittensor as bt
    folders = [Path(sys.argv[1])] if len(sys.argv) > 1 else sorted(p.parent for p in (ROOT / "evidence" / "runs").glob("*/00000-start.json"))
    results = []

    def say(claim: str, ok: bool, detail: str = "") -> None:
        results.append(ok)
        print(f"  {'PASS' if ok else 'FAIL'}  {claim}  ({detail})")

    for folder in folders:
        entries = evidence.read(folder)
        if entries[0]["simulated"]:
            print(f"Run {folder.name}\n        Simulated on a private chain that's gone, so there's nothing to compare.")
            continue
        print(f"Run {folder.name}, {entries[0]['network']} subnet {entries[0]['netuid']}")
        with bt.Subtensor(NETWORKS[entries[0]["network"]]) as chain:
            check(entries, chain, say)
    print(f"\n{'PASS' if results and all(results) else 'NOTHING COMPARED' if not results else 'FAIL'}")
    return 0 if all(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
