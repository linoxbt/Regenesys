"""What one phone, or one stranger, can make the server do."""
from __future__ import annotations

import threading
import time
from contextlib import contextmanager

SMALL = 16 * 1024           # every request but a recording fits in this many times over
DECODING = 2                # recordings being decoded at once, over everybody
PER_HOUR = 60               # uploads from one link. Honest work is a few a minute at most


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
            self.at[who] = [*recent, self.now()]
            self.busy.add(who)
        try:
            yield
        finally:
            with self.lock:
                self.busy.discard(who)

    @contextmanager
    def decode(self):
        if not self.decoding.acquire(timeout=20):
            raise Busy
        try:
            yield
        finally:
            self.decoding.release()
