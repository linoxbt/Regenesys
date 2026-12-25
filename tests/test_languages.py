"""Nobody should meet a half-translated screen, or agree to one that no native speaker has checked."""
import json
import re
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from core.config import LANGUAGES, SCREENS
from station.store import Station
from station.web import make_app

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "web/src"
SPOKEN = json.loads((SRC / "languages.json").read_text())
APP, SITE = ({c: json.loads((SRC / f / f"{c}.json").read_text()) for c in SPOKEN} for f in ("words", "site/words"))
each = pytest.mark.parametrize("code", SPOKEN)
sys.path.insert(0, str(ROOT / "scripts"))
import check_sheets  # noqa: E402


def on_screens():
    code = "".join(f.read_text() for f in (ROOT / "web/src").glob("*.ts*") if f.name != "words.ts")
    return {s.replace("\\'", "'") for s in re.findall(r"\b[tm]\('((?:[^'\\]|\\.)*)'", code)}


def from_server():
    code = "".join((ROOT / f).read_text() for f in ("station/store.py", "station/web.py", "station/passkeys.py", "packages/core/audio.py"))
    found = set(re.findall(r'(?:NotAllowed\(|HTTPException\(\d+, |BadAudio\(|"detail": |return f?|FAILED = )"([A-Z][^"]+ [^"]+)"', code))
    out = set()
    for s in found:
        n = iter(range(9))
        out.add(re.sub(r"\{[^}]+\}", lambda _: f"{{{next(n)}}}", s))
    return out


@each
def test_every_sentence_is_translated_and_none_is_left_over(code):
    assert len(from_server()) >= 14
    assert on_screens() | from_server() == set(APP[code])


@each
def test_every_word_of_the_practice_round_is_translated(code):
    code_ = "".join((SRC / "site" / f).read_text() for f in ("stage.ts", "game.ts"))
    said = {x.replace("\\'", "'") for x in re.findall(r"\bt\('((?:[^'\\]|\\.)*)'", code_)}
    assert len(said) >= 25 and said <= set(APP[code]) | set(SITE[code])
    assert set(SITE[code]) == set(SITE["hau"])


@each
def test_blanks_survive_translation(code):
    def blanks(x):
        return sorted(re.findall(r"\{\d\}", x))
    for english, other in [*APP[code].items(), *SITE[code].items()]:
        assert other.strip() and blanks(english) == blanks(other), english
        assert other != english or english in ("Menu", "Stations", "Questions"), english


@each
def test_numbers_survive_translation(code):
    """A pay share, a pass mark or an age that changes in translation is a false promise."""
    def digits(x):
        return sorted(re.findall(r"\d+", x))
    for english, other in [*APP[code].items(), *SITE[code].items()]:
        assert digits(english) == digits(other), (english, other)


@each
def test_a_translation_cannot_break_the_page(code):
    assert not [x for x in SITE[code].values() if re.search(r'[<>&"]', x)]


@each
def test_consent_names_the_delete_button_as_it_is_written(code):
    consent = APP[code]['Stop any time. "Delete everything I gave" is in the menu.']
    assert APP[code]["Delete everything I gave"] in consent


def test_every_list_of_languages_agrees():
    assert SCREENS == ("en", *SPOKEN)
    for code, x in SPOKEN.items():
        assert x["english"] == LANGUAGES[code] and set(x["names"]) == set(LANGUAGES)
    tags = "|".join(x["tag"] for x in SPOKEN.values())
    assert (ROOT / "vercel.json").read_text().count(f"/({tags})/") == 2


def test_no_english_is_typed_straight_into_a_screen():
    for f in ("App", "Dashboard", "Settings", "Account", "Menu", "Open", "Speak", "Listen", "ui"):
        code = (ROOT / f"web/src/{f}.tsx").read_text()
        assert re.findall(r">[^<>{}=()]*[a-z]{3,}[^<>{}=()]*</", code) == [], f


def test_the_app_names_the_wording_it_shows():
    """The server refuses consent to words the page didn't show, so the two have to agree."""
    from core.config import CONSENT_VERSION, SUBNET_CONSENT_VERSION
    assert f"WORDING = {{ open: '{CONSENT_VERSION}', subnet: '{SUBNET_CONSENT_VERSION}' }}" in (SRC / "App.tsx").read_text()


@each
def test_check_sheets_match_the_app(code):
    assert check_sheets.path(code).read_text() == check_sheets.sheet(code), "run python scripts/check_sheets.py"


def test_picture_words_match_the_word_list():
    assert set(check_sheets.WORDS) == set(json.loads((ROOT / "docs/words_to_fill.json").read_text())["hau"])


@each
def test_an_unchecked_language_is_never_offered_or_agreed_to(code, tmp_path, monkeypatch):
    import station.web
    monkeypatch.setattr(station.web, "CHECKED_SCREENS", ("en",))
    s = Station(tmp_path / "s")
    head = {"Authorization": "Bearer " + s.invite("a", ["speak"], [code])}
    yes = {"adult": True, "testing": True, "screen": code}
    real, drafts = TestClient(make_app(s)), TestClient(make_app(s, drafts=True))
    assert list(real.get("/api/state", headers=head).json()["screens"]) == ["en"]
    assert real.post("/api/agree", headers=head, json=yes).status_code == 400
    shown = drafts.get("/api/state", headers=head).json()
    assert shown["screens"] == list(SCREENS) and shown["draft_screens"] == list(SPOKEN)
    assert drafts.post("/api/agree", headers=head, json=yes).status_code == 200
    with s.db() as con:
        assert con.execute("SELECT screen FROM consents").fetchone()["screen"] == code
