"""A run's record: small JSON files, each holding the hash of the one before, so none can change unnoticed.

No voices, names, links or labels go in. People appear as the hotkeys the chain already shows.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

NAME = re.compile(r"^(\d{5})-([a-z]+)\.json$")
START = "0" * 64


class Broken(ValueError):
    """The record was changed, or a file is missing."""


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def read(folder: Path) -> list[dict]:
    """Every entry in order. Raises Broken if the chain of hashes doesn't hold."""
    out, previous = [], START
    for n, path in enumerate(sorted(p for p in folder.iterdir() if NAME.match(p.name))):
        number, kind = NAME.match(path.name).groups()
        data = path.read_bytes()
        try:
            entry = json.loads(data)
        except ValueError:
            raise Broken(f"{path.name} isn't readable") from None
        if int(number) != n or entry.get("n") != n or entry.get("kind") != kind:
            raise Broken(f"{path.name} is out of order, or one before it is missing")
        if entry.get("previous") != previous:
            raise Broken(f"{path.name} doesn't follow from the file before it")
        out.append(entry)
        previous = digest(data)
    return out


def head(folder: Path) -> str:
    """The hash that stands for the whole run."""
    last = max((p for p in folder.iterdir() if NAME.match(p.name)), default=None, key=lambda p: p.name)
    return digest(last.read_bytes()) if last else START


class Run:
    def __init__(self, folder: Path):
        self.folder = folder
        folder.mkdir(parents=True, exist_ok=True)
        self.n = len(read(folder))      # a restarted validator carries on, and won't build on a broken record

    @staticmethod
    def new(parent: Path) -> "Run":
        return Run(parent / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ"))

    def add(self, kind: str, **body) -> dict:
        entry = {"n": self.n, "kind": kind, "previous": head(self.folder),
                 "at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), **body}
        path = self.folder / f"{self.n:05d}-{kind}.json"
        half = path.with_suffix(".part")
        half.write_text(json.dumps(entry, indent=1, sort_keys=True) + "\n")
        os.replace(half, path)          # a power cut leaves a whole file or none
        self.n += 1
        return entry
