"""Signed requests between validators and stations (btauth/1)."""
from __future__ import annotations

import sqlite3
import time
from pathlib import Path
from threading import Lock

from bittensor import CRYPTO_SR25519, http_auth

AuthError = http_auth.AuthError


class Nonces:
    """Remembers accepted requests on disk, so a restart or a second worker can't be fooled by a replay."""
    retention = 60.0        # requests older than about 12 seconds are refused before we look here

    def __init__(self, path: Path, now=time.time):
        self.now, self.lock = now, Lock()
        self.con = sqlite3.connect(path, timeout=20, isolation_level=None, check_same_thread=False)
        self.con.execute("PRAGMA journal_mode=WAL")
        self.con.execute("CREATE TABLE IF NOT EXISTS seen(hotkey TEXT, nonce TEXT, at REAL, PRIMARY KEY(hotkey, nonce))")

    def check_and_store(self, hotkey_ss58: str, nonce_ns: int) -> bool:
        with self.lock:
            self.con.execute("DELETE FROM seen WHERE at<?", (self.now() - self.retention,))
            return self.con.execute("INSERT OR IGNORE INTO seen VALUES(?,?,?)",
                                    (hotkey_ss58, str(nonce_ns), self.now())).rowcount == 1


def sign(signer, method: str, path: str, body: bytes, receiver: str) -> dict[str, str]:
    """Call this again for every retry: a signature works once."""
    return http_auth.sign(signer, method=method, path=path, body=body, receiver_ss58=receiver)


def claimed(headers) -> tuple[str, str]:
    """Who the request says it's from and for. Not proof of anything until `verify` has run."""
    return headers.get(http_auth.HEADER_HOTKEY, ""), headers.get(http_auth.HEADER_RECEIVER, "")


def verify(headers, body: bytes, method: str, path: str, me: str, nonces: Nonces) -> str:
    """The caller's hotkey, or an AuthError. The signature type is fixed here, never read from the request."""
    return http_auth.verify(dict(headers), body, method=method, path=path, self_hotkey_ss58=me,
                            expected_crypto_type=CRYPTO_SR25519, nonce_store=nonces).hotkey_ss58
