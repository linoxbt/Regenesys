"""Every station on the subnet, reached over signed and sealed requests. The scheduler uses it exactly like a Station.

People are hotkeys here. Where each one is and which coldkey owns it come from the chain. Whatever a station says is
size-limited, checked against a strict schema, and only ever taken as being about the hotkey that was asked.
"""
from __future__ import annotations

import base64
import ipaddress
import logging
import time
from concurrent.futures import ThreadPoolExecutor

import httpx
from pydantic import BaseModel, ValidationError

from chain import auth, seal
from chain.metagraph import Watcher
from core.protocol import (MAX_REQUEST, MAX_SOUND, GiveTask, Health, Left, ListenResult, ListenTask, Results, SpeakResult, SpeakTask,
                           Withdraw)
from validator.scheduler import Unreachable

REST_S = 15             # how long a station that failed is left alone. Doubles each time, up to 16 times this
SLOW_S = 3              # a short reply slower than this counts as a failure, or a few slow stations would hold up everybody
TIMEOUT = httpx.Timeout(8, connect=3)
LONGEST_S = 10          # for a whole reply, however slowly it drips in


class Miners:
    def __init__(self, wallet, subnet: Watcher, public: bool = True, now=time.time, http: httpx.Client | None = None):
        """`public` refuses private addresses, so a miner can't point us at something inside our own network."""
        self.key = wallet.hotkey            # loaded once: a wallet reads its file for every signature
        self.me, self.subnet, self.public, self.now = self.key.ss58_address, subnet, public, now
        self.http = http or httpx.Client(timeout=TIMEOUT, trust_env=False, follow_redirects=False,
                                         limits=httpx.Limits(max_connections=32))
        self.resting: dict[str, float] = {}
        self.failed: dict[str, int] = {}

    # ------------------------------------------------------------ the wire

    def _address(self, hotkey: str) -> str | None:
        graph = self.subnet.get()
        member = graph and graph.members.get(hotkey)
        if not member or not member.address or hotkey == self.me:
            return None
        ip = ipaddress.ip_address(member.address.rpartition(":")[0].strip("[]"))
        port = member.address.rpartition(":")[2]
        return None if self.public and not ip.is_global else f"[{ip}]:{port}" if ip.version == 6 else f"{ip}:{port}"

    def _ask(self, hotkey: str, method: str, path: str, body: BaseModel | None = None, limit: int = 256 * 1024) -> tuple[int, bytes]:
        address = self._address(hotkey)
        member = self.subnet.get().members.get(hotkey) if address else None
        if member is None or self.resting.get(address, 0) > self.now():
            raise Unreachable(hotkey)
        if member.key is None:
            logging.info("%s hasn't published a key, so nothing is sent there", address)
            raise Unreachable(hotkey)
        try:
            box, half = seal.ask(member.key)
        except seal.NotSealed:
            raise Unreachable(hotkey) from None
        path += ("&" if "?" in path else "?") + "key=" + half
        raw = box.seal_request(body.model_dump_json().encode()) if body else b""
        headers = auth.sign(self.key, method, path, raw, hotkey) | {"Content-Type": "application/octet-stream"}
        headers["Accept-Encoding"] = "identity"
        started = time.monotonic()
        try:
            with self.http.stream(method, f"http://{address}{path}", content=raw, headers=headers) as r:
                out = bytearray()
                for chunk in r.iter_raw():      # never unpacked, so a small reply can't grow into a huge one
                    out += chunk
                    if len(out) > limit + seal.OVERHEAD or time.monotonic() - started > LONGEST_S:
                        self._rest(address)
                        raise Unreachable(hotkey)
        except httpx.HTTPError as e:
            self._rest(address)
            logging.info("%s didn't answer: %s", address, type(e).__name__)
            raise Unreachable(hotkey) from None
        if limit < MAX_SOUND and not body and time.monotonic() - started > SLOW_S:
            self._rest(address)         # what it said still counts
        else:
            self.failed.pop(address, None)
        try:
            return r.status_code, box.open_reply(r.status_code, bytes(out))
        except seal.NotSealed:          # not from the station the chain named, or it refused before opening ours
            logging.info("%s answered %s, and it wasn't sealed for us", address, r.status_code)
            raise Unreachable(hotkey) from None

    def _rest(self, address: str) -> None:
        n = self.failed[address] = self.failed.get(address, 0) + 1
        self.resting[address] = self.now() + REST_S * 2 ** min(n - 1, 4)

    def _read(self, hotkey: str, path: str, kind: type[BaseModel]):
        status, out = self._ask(hotkey, "GET", path)
        try:
            if status == 200:
                return kind.model_validate_json(out)
        except ValidationError:
            pass
        raise Unreachable(hotkey)

    # ---------------------------------------------- what the scheduler asks for

    def sources(self) -> list[str]:
        graph = self.subnet.get()
        return [k for k in graph.members if self._address(k)] if graph else []

    def roster(self) -> list[dict]:
        def one(hotkey: str) -> dict | None:
            try:
                h = self._read(hotkey, "/v1/health", Health)
            except Unreachable:
                return None
            except Exception:
                logging.exception("One station couldn't be read, so it's left out this time")
                return None
            member = self.subnet.get().members.get(hotkey)
            if not h.here or h.seen_s_ago is None or not h.languages or not h.roles or member is None:
                return None
            return {"person": hotkey, "roles": h.roles, "languages": h.languages, "last_seen": self.now() - h.seen_s_ago,
                    "owner": member.coldkey, "learn": h.learn}

        everyone = self.sources()
        if not everyone:
            return []
        with ThreadPoolExecutor(min(16, len(everyone))) as pool:
            return [p for p in pool.map(one, everyone) if p]

    def results(self, source: str, after: int = 0) -> list[tuple[int, SpeakResult | ListenResult | Left]]:
        got = self._read(source, f"/v1/results?after={after}", Results).results
        return sorted(((x.n, x.result) for x in got if x.n > after), key=lambda x: x[0])

    def clip(self, source: str, clip_id: str) -> bytes | None:
        status, out = self._ask(source, "GET", f"/v1/clips/{clip_id}", limit=MAX_SOUND)
        if status in (200, 404):
            return out if status == 200 else None
        raise Unreachable(source)

    def give(self, task: SpeakTask | ListenTask, sound: bytes | None = None) -> bool:
        status, _ = self._ask(task.person, "POST", "/v1/tasks",
                              GiveTask(task=task, sound=base64.b64encode(sound).decode() if sound else None))
        if status in (202, 409):
            return status == 202
        raise Unreachable(task.person)

    def cancel(self, person: str, task_id: str) -> None:
        if self._ask(person, "POST", "/v1/withdraw", Withdraw(task_ids=[task_id]))[0] != 200:
            raise Unreachable(person)


assert MAX_SOUND * 4 // 3 + 16384 < MAX_REQUEST      # a full-length recording always fits in a task
