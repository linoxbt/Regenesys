"""The hosted app's place on the subnet. The server holds everything it needs, so nobody taking part needs a wallet.

- Each invited person gets a coldkey and a hotkey of their own. **We make them and we hold them**, so they show who earned
  what and don't prove that people are independent. Test networks only: see NETWORKS in packages/chain/__init__.py.
- One small wallet here pays the fee for their places. What's in it is the most that can ever be spent.
- The validator runs beside the app as its own program and reaches people the way any validator would: over the chain's
  published address, with signed and sealed requests.
The app carries on whatever happens to the chain.
"""
from __future__ import annotations

import logging
import os
import secrets
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

from chain import NETWORKS, connect, steps
from chain.metagraph import Watcher, earned_by, read
from core import evidence
from station.store import ROOT, Station, private_folder
from validator.scheduler import Scheduler

PAYER, VALIDATOR = "payer", "validator"     # the wallets here that aren't somebody's place
FEES = 0.002            # for the few things a new place sends to the chain
EVERY_S = 30


class Subnet:
    def __init__(self, station: Station, folder: Path, network: str, netuid: int, address: str, port: int = 8091, most: float = 0.02,
                 now=time.time, extra: tuple[str, ...] = ()):
        """`address` is host:port as the outside reaches it, and `port` is where we answer. `most` is the most one place may cost."""
        if network not in NETWORKS:
            raise SystemExit(f"{network} isn't open to this code.")
        self.station, self.network, self.netuid, self.most, self.now = station, network, netuid, most, now
        self.host, _, public = address.rpartition(":")
        self.public, self.port, self.extra = int(public), port, extra
        self.folder = private_folder(folder)
        self.wallets, self.record = private_folder(folder / "wallets"), self.folder / "evidence" / f"{network}-{netuid}"
        self.payer, self.validator = self.wallet(PAYER), self.wallet(VALIDATOR)
        self.me = self.validator.hotkey.ss58_address
        self.rounds = Scheduler(self.folder / "validator", None, now=now)       # the validator's own record. It does the work, we read it
        self.chain = None
        self.graph = Watcher(self._look, every=5 if network == "local" else 60)
        self.stop, self.starting, self.program, self.balance = threading.Event(), threading.Lock(), None, None

    def _look(self):
        self.chain = self.chain or connect(self.network, self.netuid, self.most)
        try:
            return read(self.chain, self.netuid)
        except (Exception, SystemExit) as e:
            self.chain = None       # a line that broke is opened again next time
            raise RuntimeError(str(e)) from None        # never a SystemExit, which would quietly end whichever job asked

    def wallet(self, name: str):
        """Keys made here, readable only by this program. They hold test tokens and nothing else."""
        import bittensor as bt
        w = bt.Wallet(name=name, path=str(self.wallets))
        if not w.coldkey_file.exists_on_device():
            w.create_new_coldkey(use_password=False, suppress=True)
        if not w.hotkey_file.exists_on_device():
            w.create_new_hotkey(use_password=False, suppress=True)
        return w

    # ------------------------------------------------------------ people

    def new_place(self) -> str:
        """A hotkey for somebody. It reaches the chain a little later, so an invitation never waits for it."""
        return self.wallet("person-" + secrets.token_hex(8)).hotkey.ss58_address

    def places(self) -> list:
        return [self.wallet(p.name) for p in sorted(self.wallets.iterdir()) if p.name.startswith("person-")]

    def settle(self) -> None:
        """Give everyone who's waiting their place, and tell the chain where to find them. Every step looks first, so doing it
        again after a crash spends nothing twice."""
        graph = self.graph.get()
        if graph is None:
            return
        ip, certificate = self.where(graph), self.certificate()

        def ready(graph, w) -> bool:
            m = graph.members.get(w.hotkey.ss58_address)
            return m is not None and m.address == f"{ip}:{self.public}" and m.key == bytes.fromhex(certificate[4:])
        with connect(self.network, self.netuid, self.most + FEES) as client:
            self.balance = client.read("balance", coldkey_ss58=self.payer.coldkeypub.ss58_address).tao
            waiting = [w for w in self.places() if not ready(graph, w)]
            if not waiting:
                return
            graph = read(client, self.netuid)       # the copy we hold may be from before their place was paid for
            for w in waiting:
                if not ready(graph, w) and not self._give_place(client, w, w.hotkey.ss58_address in graph.members, ip, certificate):
                    return

    def _give_place(self, client, w, member: bool, ip: str, certificate: str) -> bool:
        """False if there's no point in trying the others now."""
        import bittensor as bt
        try:
            if not member:
                price = int(client.query(self._burn(), [self.netuid])) / 1e9
                if price > self.most:
                    logging.warning("A place costs %.4f test tokens now, more than we allow", price)
                    return False
                short = min(self.most, price * 1.2) + FEES - client.read("balance", coldkey_ss58=w.coldkeypub.ss58_address).tao
                if short > 0:
                    if self.balance < short + FEES:
                        logging.warning("The payer is out of test tokens. Send some to %s", self.payer.coldkeypub.ss58_address)
                        return False
                    steps.send(client, bt.Transfer(dest_ss58=w.coldkeypub.ss58_address, amount_tao=short), self.payer, 3, spends=True)
                    self.balance -= short
                steps.join(client, w, self.netuid, self.most)
            steps.publish(client, w, self.netuid, ip, self.public, certificate)
        except (SystemExit, bt.BittensorError, OSError) as e:
            logging.warning("Somebody's place isn't ready yet and will be tried again: %s", str(e)[:200])
        return True

    def where(self, graph) -> str:
        """Our address as a number. If the name has several, keep the one the chain already shows, since changing it costs a fee."""
        here = socket.gethostbyname_ex(self.host)[2]
        shown = {m.address for w in self.places() if (m := graph.members.get(w.hotkey.ss58_address))}
        return next((ip for ip in here if f"{ip}:{self.public}" in shown), here[0])

    @staticmethod
    def _burn():
        from bittensor._generated.storage import SubtensorModule
        return SubtensorModule.Burn

    def certificate(self) -> str:
        from chain.seal import StationKey
        return StationKey(self.station.folder / "station.key").certificate

    def earned(self, hotkey: str) -> float | None:
        return earned_by(self.graph, hotkey)

    # ------------------------------------------------------------ running

    def start(self) -> None:
        for job in (self._serve, self._keep_places, self._keep_validator):
            threading.Thread(target=job, daemon=True).start()

    def _serve(self) -> None:
        import uvicorn

        from chain.auth import Nonces
        from chain.seal import StationKey
        from station.miner_api import make_miner_app
        app = make_miner_app(self.station, self.graph, Nonces(self.station.folder / "nonces.sqlite"), {self.me},
                             StationKey(self.station.folder / "station.key"))
        server = uvicorn.Server(uvicorn.Config(app, host="0.0.0.0", port=self.port, access_log=False, server_header=False, limit_concurrency=128))
        server.run()

    def _keep_places(self) -> None:
        while True:
            try:
                self.settle()
            except Exception:
                logging.exception("The subnet's places couldn't be looked after, and will be tried again")
            if self.stop.wait(5 if self.network == "local" else EVERY_S):
                return

    def _keep_validator(self) -> None:
        """Its own program, so nothing it does can hold up somebody's phone. It carries on from its own record."""
        while not self.stop.is_set():
            graph = self.graph.get()
            if graph is None or self.me not in graph.members:       # not on the subnet yet
                self.stop.wait(5 if self.network == "local" else EVERY_S)
                continue
            with self.starting:
                if self.stop.is_set():
                    return
                self.program = subprocess.Popen(
                    [sys.executable, "-m", "validator", "run", "--network", self.network, "--netuid", str(self.netuid), "--wallet", VALIDATOR,
                     "--wallet-path", str(self.wallets), "--evidence", str(self.record), *self.extra],
                    cwd=ROOT, env={**os.environ, "REGENESYS_VALIDATOR_DATA": str(self.rounds.folder)})
            self.program.wait()
            logging.warning("The validator stopped and will be started again")
            self.stop.wait(15)

    def close(self, patience: float = 10) -> None:
        """Returns once the validator has gone. It may finish what it's doing, but not for ever: it carries on from its own record."""
        self.stop.set()
        with self.starting:         # so none can start behind our back
            program = self.program
        if program and program.poll() is None:
            program.terminate()
            try:
                program.wait(patience)
            except subprocess.TimeoutExpired:
                program.kill()
                program.wait()

    # ------------------------------------------------------------ what it says

    def status(self) -> dict:
        """For everyone. Nothing here is about a person: only counts, and what the chain shows anyway."""
        graph, last = self.graph.graph, {}
        try:
            for e in evidence.read(self.record) if self.record.exists() else []:
                last[e["kind"]] = e
        except evidence.Broken:
            logging.error("The validator's record doesn't add up")
        out = {"network": self.network, "netuid": self.netuid, "block": graph and graph.block, "validator": self.me,
               "people": sum(m.key is not None and k != self.me for k, m in graph.members.items()) if graph else 0, "pay": None}
        if "sent" in last and graph:
            sent, clips = last["sent"], last["epoch"]["facts"]["clips"] if "epoch" in last else []
            burned = sum(x for uid, x in sent["uids"].items() if sent["hotkeys"][uid] == graph.owner_hotkey)
            out["pay"] = {"epoch": sent["epoch"], "at": sent["at"], "burned": round(burned, 6), "clips": len(clips), "seen": last.get("seen", {}).get("epoch")}
        return out

    def for_owner(self) -> dict:
        graph = self.graph.graph
        mine = [w.hotkey.ss58_address for w in self.places()]
        member = graph and graph.members.get(self.me)
        return {**self.status(), "payer": self.payer.coldkeypub.ss58_address, "payer_has": self.balance,
                "validator_ready": bool(member and member.validator), "validator_joined": bool(member),
                "places": len(mine), "places_ready": sum(bool(graph and (m := graph.members.get(k)) and m.key) for k in mine)}


class Both:
    """The app's own rounds and the subnet's, for the owner to look after as one."""
    def __init__(self, *all_: Scheduler):
        self.all = all_

    def _with(self, clip: str) -> Scheduler:
        for s in self.all:
            with s.look() as con:
                if con.execute("SELECT 1 FROM clips WHERE id=?", (clip,)).fetchone():
                    return s
        raise ValueError("No clip has that name.")

    def sound(self, clip: str) -> Path:
        return self._with(clip).sound(clip)

    def review(self, clip: str, keep: bool) -> None:
        self._with(clip).review(clip, keep)

    def retire(self, clip: str) -> int:
        return self._with(clip).retire(clip)

    def reported(self) -> list[dict]:
        return [c for s in self.all for c in s.reported()]

    def known_clips(self) -> list[dict]:
        return sorted((c for s in self.all for c in s.known_clips()), key=lambda c: c["right"] / max(1, c["answers"]))

    def summary(self) -> dict:
        out: dict = {}
        for s in self.all:
            for language, counts in s.summary().items():
                mine = out.setdefault(language, {})
                for k, n in counts.items():
                    mine[k] = max(mine.get(k, 0), n) if k == "oldest_waiting_hours" else mine.get(k, 0) + n
        return out
