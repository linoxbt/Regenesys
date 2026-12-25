"""Checks a public wallet address the way the chain writes one, so a slip of the finger is caught before anything is ever sent to it."""
from hashlib import blake2b

LETTERS = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
BITTENSOR = 42          # the first byte of every address on Bittensor


def is_address(text: str) -> bool:
    """33 bytes, then two that check them. Nothing here can tell whose it is, or whether anybody holds its key."""
    if not 46 <= len(text) <= 49 or set(text) - set(LETTERS):
        return False
    n = 0
    for c in text:
        n = n * 58 + LETTERS.index(c)
    try:
        raw = n.to_bytes(35, "big")
    except OverflowError:
        return False
    return raw[0] == BITTENSOR and blake2b(b"SS58PRE" + raw[:33]).digest()[:2] == raw[33:]
