"""Nobody should meet a half-translated screen, or a Hausa one that no Hausa speaker has checked."""
import json
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from station.store import Station
from station.web import make_app

ROOT = Path(__file__).resolve().parents[1]
HAUSA = json.loads((ROOT / "web/src/hausa.json").read_text())


def on_screens():
    code = "".join(f.read_text() for f in (ROOT / "web/src").glob("*.ts*") if f.name != "words.ts")
    return {s.replace("\\'", "'") for s in re.findall(r"\b[tm]\('((?:[^'\\]|\\.)*)'", code)}


def from_server():
    code = "".join((ROOT / f).read_text() for f in ("station/store.py", "station/web.py", "packages/core/audio.py"))
    found = set(re.findall(r'(?:NotAllowed\(|HTTPException\(\d+, |BadAudio\(|"detail": |return f?)"([A-Z][^"]+ [^"]+)"', code))
    out = set()
    for s in found:
        n = iter(range(9))
        out.add(re.sub(r"\{[^}]+\}", lambda _: f"{{{next(n)}}}", s))
    return out


def test_every_sentence_has_hausa_and_none_is_left_over():
    assert len(from_server()) >= 14
    assert on_screens() | from_server() == set(HAUSA)


@pytest.mark.parametrize("english,hausa", HAUSA.items())
def test_blanks_survive_translation(english, hausa):
    blanks = lambda s: sorted(re.findall(r"\{\d\}", s))  # noqa: E731
    assert hausa.strip() and hausa != english and blanks(english) == blanks(hausa)


def test_no_english_is_typed_straight_into_a_screen():
    for f in ("App", "Speak", "Listen", "ui"):
        code = (ROOT / f"web/src/{f}.tsx").read_text()
        assert re.findall(r">[^<>{}=()]*[a-z]{3,}[^<>{}=()]*</", code) == [], f


def test_check_sheet_matches_the_app():
    import sys
    sys.path.insert(0, str(ROOT / "scripts"))
    import hausa_sheet
    assert (ROOT / "docs/HAUSA_CHECK.md").read_text() == hausa_sheet.sheet(), "run python scripts/hausa_sheet.py"
    words = json.loads((ROOT / "docs/words_to_fill.json").read_text())["hau"]
    assert set(hausa_sheet.WORDS) == set(words)


def test_unchecked_hausa_is_never_offered_or_agreed_to(tmp_path, monkeypatch):
    import station.web
    monkeypatch.setattr(station.web, "CHECKED_SCREENS", ("en",))
    s = Station(tmp_path / "s")
    head = {"Authorization": "Bearer " + s.invite("a", ["speak"], ["hau"])}
    yes = {"adult": True, "testing": True, "screen": "hau"}
    real, drafts = TestClient(make_app(s)), TestClient(make_app(s, drafts=True))
    assert list(real.get("/api/state", headers=head).json()["screens"]) == ["en"]
    assert real.post("/api/agree", headers=head, json=yes).status_code == 400
    shown = drafts.get("/api/state", headers=head).json()
    assert shown["screens"] == ["en", "hau"] and shown["draft_screens"] == ["hau"]
    assert drafts.post("/api/agree", headers=head, json=yes).status_code == 200
    with s.db() as con:
        assert con.execute("SELECT screen FROM consents").fetchone()["screen"] == "hau"

