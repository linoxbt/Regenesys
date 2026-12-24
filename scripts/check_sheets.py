"""Write docs/<LANGUAGE>_CHECK.md, the sheets native speakers use to check our wording. Run it after changing any words."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "web/src"
LANGUAGES = json.loads((SRC / "languages.json").read_text())
# Our draft words for the pictures. They aren't used anywhere until a speaker confirms them in words_to_fill.json.
WORDS = {"goat": "akuya", "bird": "tsuntsu", "fish": "kifi", "yam": "doya", "hoe": "fartanya", "motorcycle": "babur",
         "one": "ɗaya", "two": "biyu", "three": "uku", "four": "huɗu", "red": "ja", "black": "baƙi", "white": "fari",
         "yellow": "rawaya", "pot": "tukunya", "basket": "kwando", "well": "rijiya", "tree": "bishiya", "hut": "bukka",
         "above": "a sama", "below": "a ƙasa", "beside": "a gefe"}


def path(code: str) -> Path:
    return ROOT / "docs" / f"{LANGUAGES[code]['english'].upper()}_CHECK.md"


def sheet(code: str) -> str:
    name = LANGUAGES[code]["english"]
    said, site = (json.loads((SRC / f / f"{code}.json").read_text()) for f in ("words", "site/words"))
    app = (SRC / "App.tsx").read_text().replace("\\'", "'")
    consent = set(re.findall(r"\bt\('(.*?)'[,)]", app[app.index("function Consent"):app.index("const Tick")]))
    consent |= {"I am 18 or older.", "I agree to take part."}

    def table(rows, left="English") -> str:
        return f"| {left} | {name} | Better wording |\n|---|---|---|\n" + "".join(f"| {a} | {b} | |\n" for a, b in rows)

    secret = "\nDon't check it with anyone who'll be a listener in the 20-clip test, because the last table lists the picture words.\n"
    pictures = f"""
## 5. Words for the pictures

What do most people around you call each one? This list goes to the AI in the test, so that it's fair to it.

{table(WORDS.items(), "Picture")}"""
    return f"""# {name} check

**The {name} here is a draft written by an AI tool.** Nobody can be asked to agree to anything in it until a {name} speaker has checked every line. The website part is already public, marked as unchecked.

**If you're checking:** read each line. If it's how you'd say it, leave the last box empty. If it's wrong, stiff or unclear, write how you'd say it. `{{0}}` and `{{1}}` stand for numbers or the name of a language, so keep them. We use the polite form for everyone.
{secret if code == "hau" else ""}
## 1. What people agree to

The most important part. It has to mean the same as the English.

{table((k, v) for k, v in said.items() if k in consent)}
## 2. The rest of the app

{table((k, v) for k, v in said.items() if k not in consent)}
## 3. The website

{table(site.items())}
## 4. Names of languages

{table((LANGUAGES[k]["english"] if k in LANGUAGES else "Eggon", v) for k, v in LANGUAGES[code]["names"].items())}{pictures if code == "hau" else ""}"""


if __name__ == "__main__":
    for c in LANGUAGES:
        path(c).write_text(sheet(c))
