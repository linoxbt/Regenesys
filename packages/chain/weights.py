"""Weights to the chain, and back again."""
from __future__ import annotations

import bittensor as bt

from chain.metagraph import Graph


def by_uid(shares: dict[str, float], graph: Graph, burn: str) -> dict[int, float]:
    """Hotkeys to uids. Whoever left the subnet since the epoch closed goes to the burn."""
    out: dict[int, float] = {}
    for hotkey, share in shares.items():
        uid = graph.members[hotkey if hotkey in graph.members else burn].uid
        out[uid] = out.get(uid, 0.0) + share
    return out


def send(chain, wallet, netuid: int, shares: dict[int, float]) -> dict:
    """The SDK hides them until the reveal when the subnet asks for that. Raises BittensorError when refused."""
    result = chain.execute(bt.SetWeights(netuid=netuid, uids=list(shares), weights=list(shares.values())), wallet)
    if not result.success:
        raise bt.BittensorError(result.message)
    return {"extrinsic": result.extrinsic_id, "block_hash": result.block_hash,
            "reveal_round": (result.data or {}).get("reveal_round")}


def seen(chain, netuid: int, uid: int) -> dict[int, float]:
    """This validator's weights as the chain shows them now, as shares of 1."""
    row = {int(k): float(v) for k, v in dict(chain.read("weights", netuid=netuid).get(uid, {})).items()}
    total = sum(row.values())
    return {k: v / total for k, v in sorted(row.items())} if total else {}


def same(sent: dict[int, float], shown: dict[int, float], within: float = 0.0001) -> bool:
    """The chain rounds each weight to one part in 65,535 of the largest."""
    return bool(shown) and all(abs(sent.get(u, 0) - shown.get(u, 0)) <= within for u in {*sent, *shown})
