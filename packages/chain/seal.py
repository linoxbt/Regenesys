"""Everything between a validator and a station is sealed, because it carries people's voices.

Each hotkey publishes its station's public key on chain (ServeAxonTls), so nobody in between can swap it. The validator makes
a new key for every request and puts the public half in the signed path. From the two, both sides work out one secret and take
two keys from it: one for the request, one for the reply. Each key seals exactly one message. A reply that opens can only have
come from the station the chain named.
"""
from __future__ import annotations

import os
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

ALGORITHM = 0x58        # the certificate's first byte, "X" for X25519. The chain stores it and doesn't read it
OVERHEAD = 32           # more than a seal adds
ONCE = bytes(12)        # every key is used for one message, so the nonce can be fixed


class NotSealed(Exception):
    """It wasn't sealed for us, or somebody changed it."""


def _public(key: X25519PrivateKey) -> bytes:
    return key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)


class Box:
    """One request and its reply."""
    def __init__(self, mine: X25519PrivateKey, theirs: bytes, asker: bytes, station: bytes):
        try:
            shared = mine.exchange(X25519PublicKey.from_public_bytes(theirs))
        except ValueError:
            raise NotSealed from None
        keys = HKDF(hashes.SHA256(), 64, salt=asker + station, info=b"regenesys/seal/1").derive(shared)
        self._request, self._reply = ChaCha20Poly1305(keys[:32]), ChaCha20Poly1305(keys[32:])

    def seal_request(self, data: bytes) -> bytes:
        return self._request.encrypt(ONCE, data, None)

    def open_request(self, data: bytes) -> bytes:
        return self._open(self._request, data, None)

    def seal_reply(self, status: int, data: bytes) -> bytes:
        return self._reply.encrypt(ONCE, data, str(status).encode())        # the status can't be changed on the way either

    def open_reply(self, status: int, data: bytes) -> bytes:
        return self._open(self._reply, data, str(status).encode())

    @staticmethod
    def _open(cipher, data: bytes, about: bytes | None) -> bytes:
        try:
            return cipher.decrypt(ONCE, data, about)
        except InvalidTag:
            raise NotSealed from None


def ask(station: bytes) -> tuple[Box, str]:
    """For the validator: a box, and the public half to put in the path."""
    key = X25519PrivateKey.generate()
    mine = _public(key)
    return Box(key, station, mine, station), mine.hex()


class StationKey:
    """The station's own key, made on first use and kept in its private folder. It opens requests, and moves no tokens."""
    def __init__(self, path: Path):
        if not path.exists():
            part = path.with_suffix(".new")
            part.unlink(missing_ok=True)
            with os.fdopen(os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
                f.write(X25519PrivateKey.generate().private_bytes_raw())
            part.rename(path)
        self.key = X25519PrivateKey.from_private_bytes(path.read_bytes())
        self.public = _public(self.key)

    @property
    def certificate(self) -> str:
        """What each hotkey publishes, with `python scripts/subnet.py publish`."""
        return "0x" + bytes([ALGORITHM, *self.public]).hex()

    def box(self, asker: str) -> Box:
        try:
            theirs = bytes.fromhex(asker)
        except ValueError:
            raise NotSealed from None
        if len(theirs) != 32:
            raise NotSealed
        return Box(self.key, theirs, theirs, self.public)


def from_chain(certificate) -> bytes | None:
    """The key in what the chain holds, or None if it isn't one of ours."""
    if not certificate:
        return None
    raw = certificate["public_key"]
    key = bytes.fromhex(raw.removeprefix("0x")) if isinstance(raw, str) else bytes(raw)
    if int(certificate["algorithm"]) != ALGORITHM or len(key) != 32:
        return None
    try:
        ask(key)
    except NotSealed:       # a few keys can't be used by anyone. Publishing one used to stop every validator's rounds
        return None
    return key
