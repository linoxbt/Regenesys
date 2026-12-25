"""The validator's loop: rounds all the time, and once an epoch, pay.

Order for pay: settle and save, write the evidence, send weights, record how, read them back from the chain, then wait
until the chain has worked out pay from them. The next epoch closes only after that, because new weights replace old ones
and anyone paid by the old ones would get nothing.
A crash between any two of those carries on from the last one that was saved.
"""
from __future__ import annotations

import logging
import time

from chain import weights
from chain.metagraph import Watcher
from core import scoring
from core.config import ROUND_RULES, SCORING_RULES, SUBNET_CONSENT_VERSION
from core.evidence import Run, read
from validator import scheduler as rules
from validator.epochs import Epochs
from validator.scheduler import Scheduler

PATIENCE = 10           # epochs of waiting for the chain before moving on, in case weights never show up
RETRY_S = 5             # between tries when the chain says "too soon" or doesn't answer


def setup(network: str, netuid: int, me: str, epochs: Epochs, epoch_s: float, commit: str, simulated: bool) -> dict:
    """The rules this run was held to, written down before the first round."""
    return {"network": network, "netuid": netuid, "validator": me, "code": commit, "simulated": simulated,
            "note": "SIMULATED: scripted people and made-up language rates. Not evidence that people understand anything."
                    if simulated else "On testnet, whose tokens have no cash value. Nobody here is scripted, and an epoch with no clips "
                                      "means nobody took part in it.",
            "consent": SUBNET_CONSENT_VERSION, "epoch_s": epoch_s, "capacity": epochs.capacity, "benchmark": epochs.benchmark,
            "rules": {k: getattr(m, k) for m, names in ((scoring, SCORING_RULES), (rules, ROUND_RULES)) for k in names}}


class Validator:
    def __init__(self, scheduler: Scheduler, epochs: Epochs, chain, wallet, netuid: int, subnet: Watcher, run: Run,
                 epoch_s: float, now=time.time):
        self.scheduler, self.epochs, self.chain, self.wallet = scheduler, epochs, chain, wallet
        self.netuid, self.subnet, self.run, self.epoch_s, self.now = netuid, subnet, run, epoch_s, now
        self.next_try, self.next_look, self.began = 0.0, 0.0, now()
        self.unseen: tuple[int, dict[int, float]] | None = None     # sent, and not on the chain yet
        self.unpaid: tuple[int, int] | None = None                  # on the chain since this block, and not paid on yet
        self.sent_at = now()
        self._catch_up()

    def _catch_up(self) -> None:
        """After a restart: note down weights that were sent just before it, and carry on following them."""
        written = {(e["kind"], e["epoch"]): e for e in read(self.run.folder) if "epoch" in e}
        last = self.epochs.last_sent()
        if last is None:
            return
        if ("sent", last["epoch"]) not in written:
            self.run.add("sent", **last)
        if seen := written.get(("seen", last["epoch"])):
            self.unpaid = None if ("paid", last["epoch"]) in written else (last["epoch"], seen["block"])
        else:
            self.unseen = last["epoch"], {int(k): v for k, v in last["uids"].items()}

    def step(self) -> None:
        try:
            self.scheduler.tick()
        finally:                    # trouble with rounds never holds up pay for clips already judged
            self.pay()

    def pay(self) -> None:
        graph = self.subnet.get()
        if graph is None or self.now() < self.next_try:
            return
        self._look(graph)
        self._paid(graph)
        epoch = self.epochs.waiting()
        if epoch is None:
            if self.now() - max(self.epochs.last()[1], self.began) < self.epoch_s:
                return
            if (self.unseen or self.unpaid) and self.now() - self.sent_at < PATIENCE * self.epoch_s:
                return
            epoch = self.epochs.close(list(graph.members), graph.owner_hotkey)
        self._write(epoch)
        graph = self.subnet.get(fresh=True)     # uids are recycled, so use today's
        shares = weights.by_uid(epoch["result"]["weights"], graph, epoch["facts"]["burn"])
        try:
            how = weights.send(self.chain, self.wallet, self.netuid, shares)
        except Exception as e:      # too soon, no permit yet, or no chain: the epoch is saved, so try again
            logging.info("Weights not sent yet: %s", str(e)[:200])
            self.next_try = self.now() + RETRY_S
            return
        names = {m.uid: m.hotkey for m in graph.members.values()}
        how = {"epoch": epoch["n"], "uids": {str(k): round(v, 9) for k, v in shares.items()},
               "hotkeys": {str(k): names[k] for k in shares}, **how}
        self.epochs.sent(epoch["n"], how)
        self.run.add("sent", **how)
        self.unseen, self.unpaid, self.sent_at = (epoch["n"], shares), None, self.now()

    def _write(self, epoch: dict) -> None:
        if not any(e["kind"] == "epoch" and e["epoch"] == epoch["n"] for e in read(self.run.folder)):
            self.run.add("epoch", epoch=epoch["n"], facts=epoch["facts"], result=epoch["result"])

    def _look(self, graph) -> None:
        """Hidden weights show up later, so keep looking until the chain agrees or a newer epoch replaces them."""
        if self.unseen is None or self.now() < self.next_look:
            return
        self.next_look = self.now() + min(60, self.epoch_s / 10)
        n, shares = self.unseen
        try:
            shown = weights.seen(self.chain, self.netuid, graph.members[self.wallet.hotkey.ss58_address].uid)
        except Exception as e:
            logging.info("Couldn't read weights back yet: %s", type(e).__name__)
            return
        if weights.same(shares, shown):
            block = self.chain.block
            self.run.add("seen", epoch=n, block=block, uids={str(k): round(v, 6) for k, v in shown.items()})
            self.unseen, self.unpaid = None, (n, block)

    def _paid(self, graph) -> None:
        """The chain works out pay every so often, from whatever weights it has then. Note down what it decided."""
        if self.unpaid and graph.last_step > self.unpaid[1]:
            self.run.add("paid", epoch=self.unpaid[0], block=graph.last_step,
                         uids={str(m.uid): round(m.share, 6) for m in graph.members.values() if m.share})
            self.unpaid = None
