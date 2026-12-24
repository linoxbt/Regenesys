"""What one phone, or one stranger, can make the server do."""
from __future__ import annotations

import asyncio
import re
import threading
import time
from contextlib import contextmanager

SMALL = 16 * 1024           # every request but a recording fits in this many times over
DECODING = 2                # recordings being decoded at once, over everybody
PER_HOUR = 60               # recordings that arrive from one link. Honest work is a few a minute at most
QUIET_S = 20                # an upload that sends nothing for this long is dropped, so the phone can start again


# The only addresses a big body may go to: the 20-clip test's, and the app's. Matching any path with "clip" in it let a
# stranger use a link called "clip" to fill the memory.
def test_recording(path: str) -> bool:
    return bool(re.fullmatch(r"(/test)?/api/[^/]+/clip/[^/]+", path))


def app_recording(path: str) -> bool:
    return bool(re.fullmatch(r"/api/clip/[^/]+", path)) or path.startswith("/test/") and test_recording(path)


class SmallBodies:
    """Refuse a big body while it arrives. Without this the whole of it was held in memory before the link was checked,
    so anyone could fill the server up. `big(path)` says which paths take a recording and count for themselves."""
    def __init__(self, app, big=lambda path: False, limit: int = SMALL):
        self.app, self.big, self.limit = app, big, limit

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or self.big(scope["path"]):
            return await self.app(scope, receive, send)
        said = dict(scope["headers"]).get(b"content-length", b"0")
        if not said.isdigit() or int(said) > self.limit:
            return await self._refuse(send)
        got, body, more = 0, [], True
        while more:                 # read here, so nothing behind this ever sees more than the limit
            m = await receive()
            if m["type"] == "http.disconnect":
                return
            got += len(m.get("body", b""))
            if got > self.limit:
                return await self._refuse(send)
            body.append(m.get("body", b""))
            more = m.get("more_body", False)
        whole = [{"type": "http.request", "body": b"".join(body), "more_body": False}]

        async def again():
            return whole.pop() if whole else await receive()
        await self.app(scope, again, send)

    @staticmethod
    async def _refuse(send):
        await send({"type": "http.response.start", "status": 413,
                    "headers": [(b"content-type", b"application/json"), (b"connection", b"close")]})
        await send({"type": "http.response.body", "body": b'{"detail":"That was too big."}'})


class Busy(Exception):
    """Try again in a moment. Nothing is wrong with the recording."""


class Arrivals:
    """How many people may start by themselves in an hour: from one network, and in all. Many phones share one address on
    mobile data, so the first is generous. Kept in memory only, so no address is ever written down."""
    def __init__(self, now=time.monotonic, network: int = 40, everyone: int = 300):
        self.now, self.lock, self.most, self.everyone = now, threading.Lock(), network, everyone
        self.at: list[tuple[float, str]] = []

    def one(self, address: str) -> None:
        with self.lock:
            self.at = [(t, a) for t, a in self.at if t > self.now() - 3600]
            if len(self.at) >= self.everyone or sum(a == address for _, a in self.at) >= self.most:
                raise Busy
            self.at.append((self.now(), address))


class Uploads:
    """One recording at a time from each link, and a few decoded at once over everyone. Decoding is the only heavy work here."""
    def __init__(self, now=time.monotonic):
        self.now, self.lock, self.decoding = now, threading.Lock(), threading.BoundedSemaphore(DECODING)
        self.at: dict[str, list[float]] = {}
        self.busy: set[str] = set()

    @contextmanager
    def one(self, who: str):
        """Held from the first byte, so one link can't fill memory with half-sent recordings either."""
        with self.lock:
            recent = [t for t in self.at.get(who, []) if t > self.now() - 3600]
            if who in self.busy or len(recent) >= PER_HOUR:
                raise Busy
            self.at[who] = recent
            self.busy.add(who)
        try:
            yield
        finally:
            with self.lock:
                self.busy.discard(who)

    async def read(self, who: str, request, most: int) -> bytes | None:
        """The whole recording, or None if it's too big. One that broke off halfway doesn't count towards the hour, because
        a bad signal used to lock people out."""
        raw, chunks = bytearray(), request.stream().__aiter__()
        while True:
            try:
                raw += await asyncio.wait_for(chunks.__anext__(), QUIET_S)
            except StopAsyncIteration:
                break
            except asyncio.TimeoutError:
                raise Busy from None
            if len(raw) > most:
                return None
        with self.lock:
            self.at[who].append(self.now())
        return bytes(raw)

    @contextmanager
    def decode(self):
        if not self.decoding.acquire(timeout=20):
            raise Busy
        try:
            yield
        finally:
            self.decoding.release()
