"""Write docs/HAUSA_CHECK.md, the sheet a Hausa speaker uses to check our wording. Run it after changing hausa.json."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# Our draft words for the pictures. They aren't used anywhere until a speaker confirms them in words_to_fill.json.
WORDS = {"goat": "akuya", "bird": "tsuntsu", "fish": "kifi", "yam": "doya", "hoe": "fartanya", "motorcycle": "babur",
         "one": "ɗaya", "two": "biyu", "three": "uku", "four": "huɗu", "red": "ja", "black": "baƙi", "white": "fari",
         "yellow": "rawaya", "pot": "tukunya", "basket": "kwando", "well": "rijiya", "tree": "bishiya", "hut": "bukka",
         "above": "a sama", "below": "a ƙasa", "beside": "a gefe"}


def table(rows, left="English") -> str:
    return f"| {left} | Hausa | Better wording |\n|---|---|---|\n" + "".join(f"| {a} | {b} | |\n" for a, b in rows)


def sheet() -> str:
    said = json.loads((ROOT / "web/src/hausa.json").read_text())
    app = (ROOT / "web/src/App.tsx").read_text().replace("\\'", "'")
    consent = set(re.findall(r"\bt\('(.*?)'[,)]", app[app.index("function Consent"):app.index("const Tick")]))
    consent |= {"I am 18 or older.", "I agree to take part."}
    first = [(k, v) for k, v in said.items() if k in consent]
    rest = [(k, v) for k, v in said.items() if k not in consent]
    return f"""# Hausa check

**The Hausa here is a draft written by an AI tool.** Real people won't see it until a Hausa speaker has checked every line.

**If you're checking:** read each line. If it's how you'd say it, leave the last box empty. If it's wrong, stiff or unclear, write how you'd say it. `{{0}}` and `{{1}}` stand for numbers or the name of a language, so keep them. We say "ku" to everyone, to be polite and to suit men and women.

Don't check it with anyone who'll be a listener in the 20-clip test, because the last table lists the picture words.

## 1. What people agree to

The most important part. It has to mean the same as the English.

{table(first)}
## 2. The rest of the app

{table(rest)}
## 3. Words for the pictures

What do most people around you call each one? This list goes to the AI in the test, so that it's fair to it.

{table(WORDS.items(), "Picture")}"""


if __name__ == "__main__":
    (ROOT / "docs/HAUSA_CHECK.md").write_text(sheet())
