"""What the owner can see and do, for the control page and for `python -m station ... --server`. Every address needs the owner's key."""
from __future__ import annotations

import json
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import Response
from pydantic import Field

from core import evidence, scenes
from core.config import LANGUAGES
from core.protocol import Id
from station.school import Body, Languages
from station.store import Station

SHOWN = 60          # known-answer clips on the page, worst first


class Review(Body):
    clip: Id
    keep: bool


class Clip(Body):
    clip: Id


class Invite(Body):
    label: Annotated[str, Field(min_length=1, max_length=80)] = "someone"       # never saved
    speak: bool = False
    listen: bool = False
    languages: Languages
    gold: bool = False
    subnet: bool = False            # on the subnet, with a hotkey we make and hold for them
    read_aloud: bool = False        # the owner will read them the consent words, because nobody has recorded them yet


READ_IT = ("Nobody has recorded the consent words in a language this person speaks. Record docs/CONSENT.md with a speaker first, "
           "or read it to this person yourself and invite them with --read-aloud.")


def decide(station: Station, scheduler, clip: str, keep: bool) -> None:
    """The owner's word on a reported recording. Taking it down removes every copy."""
    scheduler.review(clip, keep)
    if not keep:
        station.remove(clip)


def shown(c: dict) -> dict:
    """With the picture it's about, so the owner can hear whether it fits."""
    picture = json.loads(c["pictures"])[c["target"]]
    return {k: v for k, v in c.items() if k not in ("pictures", "target")} | {"picture": scenes.svg(scenes.Scene(**picture))}


def add_control(app: FastAPI, station: Station, scheduler, learning, owner, trust_as_gold=None, subnet=None) -> None:
    guard = [Depends(owner)]
    if subnet:
        from station.subnet import Both
        scheduler = Both(scheduler, subnet.rounds)

    @app.get("/api/owner/overview", dependencies=guard)
    def overview():
        """Counts only. Nobody can be told apart here."""
        people, clips, known, lessons = station.counts(), scheduler.summary() if scheduler else {}, {}, {}
        for c in scheduler.known_clips() if scheduler else []:
            known[c["language"]] = known.get(c["language"], 0) + 1
        if learning:
            lessons = {x["code"]: x["lessons"] for x in learning.chart()["languages"]}
        return {"subnet": subnet and subnet.for_owner(), "people": people["people"], "today": people["today"], "consent_recorded": [x for x in LANGUAGES if not station.must_be_read_to([x])],
                "languages": [{
                    "code": x, "name": name, "people": people["languages"].get(x, 0), "lessons": lessons.get(x, 0), "known": known.get(x, 0),
                    "waiting": clips.get(x, {}).get("waiting", 0), "passed": clips.get(x, {}).get("passed", 0), "failed": clips.get(x, {}).get("failed", 0),
                    "trusted": clips.get(x, {}).get("trusted_listeners", 0), "out_of_known": clips.get(x, {}).get("listeners_out_of_known_answers", 0),
                    "oldest_waiting_hours": clips.get(x, {}).get("oldest_waiting_hours")} for x, name in LANGUAGES.items()]}

    @app.get("/api/owner/record", dependencies=guard)
    def record():
        """The subnet validator's record, file by file, to publish. It has no voices, names or links in it."""
        if subnet is None or not subnet.record.exists():
            raise HTTPException(404, "There's no record yet.")
        return {f.name: f.read_text() for f in sorted(subnet.record.iterdir()) if evidence.NAME.match(f.name)}

    @app.get("/api/owner/reports", dependencies=guard)
    def reports():
        return {"reports": [shown(c) for c in scheduler.reported()] if scheduler else []}

    @app.get("/api/owner/known", dependencies=guard)
    def known():
        all_ = scheduler.known_clips() if scheduler else []
        return {"known": [shown(c) for c in all_[:SHOWN]], "more": max(0, len(all_) - SHOWN)}

    @app.get("/api/owner/sound/{clip}", dependencies=guard)
    def sound(clip: Id):
        """Only what the owner has a reason to hear: something reported, or a known answer that may be wrong."""
        if not scheduler or clip not in {r["clip"] for r in scheduler.reported()} | {c["id"] for c in scheduler.known_clips()} or not scheduler.sound(clip).exists():
            raise HTTPException(404)
        return Response(scheduler.sound(clip).read_bytes(), media_type="audio/flac")

    @app.post("/api/owner/review", dependencies=guard)
    def review(body: Review):
        if not scheduler or body.clip not in {r["clip"] for r in scheduler.reported()}:
            raise HTTPException(404)
        decide(station, scheduler, body.clip, body.keep)
        return {"ok": True}

    @app.post("/api/owner/retire", dependencies=guard)
    def retire(body: Clip):
        try:
            return {"ok": True, "answers": scheduler.retire(body.clip)}
        except (ValueError, AttributeError):
            raise HTTPException(404) from None

    @app.post("/api/owner/invite", dependencies=guard)
    def invite(body: Invite):
        roles = [r for r in ("speak", "listen") if getattr(body, r)]
        if not roles or (body.gold and roles != ["speak"]):
            raise HTTPException(400, "Choose speak, listen or both. Known-answer clips come from people who only speak.")
        if station.must_be_read_to(body.languages) and not body.read_aloud:
            raise HTTPException(400, READ_IT)
        if body.subnet and not subnet:
            raise HTTPException(400, "This server isn't on the subnet yet.")
        hotkey = subnet.new_place() if body.subnet else None
        link = station.invite(body.label, roles, body.languages, hotkey)
        if body.gold and hotkey:
            subnet.rounds.trust_as_gold(hotkey)
        elif body.gold:
            trust_as_gold(station.id_of(link))
        return {"key": link}
