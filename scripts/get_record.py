"""Bring the hosted validator's record here, so it can be published. The owner's key is read from OWNER_KEY and never printed.

    OWNER_KEY=... python scripts/get_record.py https://SITE evidence/runs/NAME

It holds no voices, names or links: only what a run's record always holds. Running it again adds the new files, and stops
if one we already have was changed.
"""
from __future__ import annotations

import json
import os
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "packages")]

from core import evidence  # noqa: E402


def save(files: dict[str, str], folder: Path) -> int:
    folder.mkdir(parents=True, exist_ok=True)
    if not files or not all(evidence.NAME.match(name) for name in files):
        raise SystemExit("That isn't a record.")
    for name, text in files.items():
        if (folder / name).exists() and (folder / name).read_bytes() != text.encode():
            raise SystemExit(f"{name} isn't what it was. Nothing was replaced.")
    new = 0
    for name, text in sorted(files.items()):
        new += not (folder / name).exists()
        (folder / name).write_bytes(text.encode())
    evidence.read(folder)               # every file follows from the one before it
    return new


if __name__ == "__main__":
    ask = urllib.request.Request(sys.argv[1].rstrip("/") + "/api/owner/record", headers={"Authorization": f"Bearer {os.environ['OWNER_KEY']}"})
    with urllib.request.urlopen(ask, timeout=30) as answer:
        print(save(json.load(answer), Path(sys.argv[2])), "new files")
