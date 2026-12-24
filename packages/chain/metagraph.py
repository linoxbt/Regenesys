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


@dataclass(frozen=True)
class Graph:
    block: int
    owner_hotkey: str
    members: dict[str, Member]  # by hotkey


def read(chain, netuid: int) -> Graph:
    g = chain.subnets.metagraph(netuid, commitments=False)
    if g is None:
        raise SystemExit(f"There's no subnet {netuid} on this network.")
    return Graph(g.block, g.owner_hotkey, {
        n.hotkey: Member(n.uid, n.hotkey, n.coldkey, bool(n.validator_permit), n.axon) for n in g.neurons})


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
                logging.warning("Couldn't read the subnet, using the last copy: %s", type(e).__name__)
            finally:
                self.lock.release()
        return self.graph
