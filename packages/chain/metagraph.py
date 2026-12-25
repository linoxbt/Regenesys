"""Who is on the subnet, read from the chain and kept for when the chain can't be reached."""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from threading import Lock


@dataclass(frozen=True)
class Member:
    uid: int
    hotkey: str
    coldkey: str
    validator: bool             # holds a validator permit
    address: str | None         # ip:port it published
    share: float = 0.0          # of the miners' pay, the last time the chain worked it out
    earned: float = 0.0         # tokens it holds for them on this subnet
    key: bytes | None = None    # what to seal requests with, published by the hotkey itself


@dataclass(frozen=True)
class Graph:
    block: int
    owner_hotkey: str
    members: dict[str, Member]  # by hotkey
    last_step: int = 0          # the block where the chain last worked out pay


def read(chain, netuid: int) -> Graph:
    g = chain.subnets.metagraph(netuid, commitments=False)
    if g is None:
        raise SystemExit(f"There's no subnet {netuid} on this network.")
    from bittensor._generated.storage import SubtensorModule

    from chain.seal import from_chain
    keys = {str(k): from_chain(v) for k, v in chain.query_map(SubtensorModule.NeuronCertificates, [netuid])}
    return Graph(g.block, g.owner_hotkey, {
        n.hotkey: Member(n.uid, n.hotkey, n.coldkey, bool(n.validator_permit), n.axon, float(n.incentive),
                         n.alpha_stake.alpha, keys.get(n.hotkey)) for n in g.neurons}, g.last_step)


def earned_by(subnet: "Watcher", hotkey: str) -> float | None:
    """The tokens the chain itself holds for somebody, never our own guess. None until we've read it.
    It only looks at the copy we hold, so a slow chain never holds up somebody's phone."""
    graph = subnet.graph
    member = graph and graph.members.get(hotkey)
    return member.earned if member else None


class Watcher:
    """The latest picture of the subnet. If the chain goes quiet, the last good one is used."""
    def __init__(self, load, every: float = 60, now=time.monotonic):
        self.load, self.every, self.now = load, every, now
        self.graph: Graph | None = None
        self.tried, self.lock = float("-inf"), Lock()

    def get(self, fresh: bool = False) -> Graph | None:
        if fresh:
            self.tried = float("-inf")
        if self.now() - self.tried >= self.every and self.lock.acquire(blocking=self.graph is None):
            try:
                if self.now() - self.tried >= self.every:
                    self.tried = self.now()
                    self.graph = self.load()
            except Exception as e:      # any failure to read the chain means the same: keep what we have
                logging.warning("Couldn't read the subnet, using the last copy: %s: %s", type(e).__name__, str(e)[:200])
            finally:
                self.lock.release()
        return self.graph
