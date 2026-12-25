"""The addresses AI teams use, and what the owner decides about them. The rules are in station/learn.py.

They're served inside the open app, and by themselves beside a validator, where lessons come from clips the subnet paid for.
"""
from __future__ import annotations

import hmac
import time
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, ConfigDict, Field

from core.config import LANGUAGES
from core.limits import Arrivals, Busy, SmallBodies
from core.protocol import Id
from station.learn import Learning
from station.store import NotAllowed

Languages = Annotated[list[Literal[tuple(LANGUAGES)]], Field(min_length=1, max_length=len(LANGUAGES))]


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class ExamStart(Body):
    language: Literal[tuple(LANGUAGES)]


class ExamAnswer(Body):
    question: Id
    pick: Annotated[int, Field(ge=0, le=5)] | None


class Team(Body):
    name: Annotated[str, Field(min_length=2, max_length=60, pattern=r"^[\w.&'()-]+( [\w.&'()-]+)*$")]      # goes on the public chart
    languages: Languages


class Asking(Team):
    about: Annotated[str, Field(min_length=10, max_length=600)]
    link: Annotated[str, Field(max_length=200, pattern=r"^https://[^\s/]+\.[^\s]+$")]     # somewhere the owner can see who they are
    promise: Literal[True]      # what the page says about using people's voices


class TeamName(Body):
    name: str


class Decision(Body):
    team: Id
    yes: bool


def bearer(authorization: Annotated[str, Header()] = "") -> str:
    """The key travels in a header. In a link it sits after a #, so it never reaches a server log."""
    return authorization.removeprefix("Bearer ")


Token = Annotated[str, Depends(bearer)]


def owner_only(owner_key: str):
    if owner_key and len(owner_key) < 32:
        raise SystemExit("OWNER_KEY must be at least 32 characters.")

    def owner(token: Token):
        """For the owner only, and only on a server started with an owner key."""
        if not owner_key or not hmac.compare_digest(token.encode(), owner_key.encode()):
            raise HTTPException(404)
    return owner


def came_from(request: Request) -> str:
    """The visitor's address comes first."""
    return (request.headers.get("x-forwarded-for") or (request.client.host if request.client else "")).split(",")[0].strip()[:60]


def add_school(app: FastAPI, learning: Learning, owner) -> None:
    asks = Arrivals(network=5, everyone=60)

    def team(token: Token) -> dict:
        return learning.who(token)

    def said(do, *a):
        try:
            return do(*a)
        except ValueError as e:
            raise HTTPException(400, str(e)) from None

    drawn: list = [0.0, None]

    @app.get("/api/ai")
    def ai_chart():
        """For everyone. Made at most every 20 seconds, however many people look."""
        if drawn[1] is None or time.monotonic() - drawn[0] > 20:
            drawn[:] = time.monotonic(), learning.chart()
        return drawn[1]

    @app.post("/api/ai/ask")
    def ai_ask(request: Request, body: Asking):
        try:
            asks.one(came_from(request))
        except Busy:
            return JSONResponse({"detail": "Too many teams are asking right now. Please try again in an hour."}, 429, {"Retry-After": "3600"})
        return {"key": said(learning.ask, body.name, body.languages, body.about, body.link)}

    @app.get("/api/ai/me")
    def ai_me(token: Token):
        return learning.overview(learning.who(token, waiting=True))

    @app.get("/api/ai/lessons")
    def ai_lessons(language: str, again: Annotated[int, Field(ge=0, le=10**6)] | None = None, t: dict = Depends(team)):
        return learning.lessons(t, language, again)

    @app.get("/api/ai/sound/{name}")
    def ai_sound(name: Id, t: dict = Depends(team)):
        return Response(learning.sound(t, name), media_type="audio/flac")

    @app.post("/api/ai/test")
    def ai_test(body: ExamStart, t: dict = Depends(team)):
        return learning.exam(t, body.language)

    @app.post("/api/ai/answer")
    def ai_answer(body: ExamAnswer, t: dict = Depends(team)):
        return learning.answer(t, body.question, body.pick)

    @app.get("/api/owner/teams", dependencies=[Depends(owner)])
    def teams():
        return {"teams": learning.teams(), "asking": learning.asking()}

    @app.post("/api/owner/team", dependencies=[Depends(owner)])
    def let_in(body: Team):
        return {"key": said(learning.let_in, body.name, body.languages)}

    @app.post("/api/owner/team/decide", dependencies=[Depends(owner)])
    def decide_team(body: Decision):
        said(learning.decide, body.team, body.yes)
        return {"ok": True}

    @app.post("/api/owner/team/stop", dependencies=[Depends(owner)])
    def stop_team(body: TeamName):
        said(learning.stop, body.name)
        return {"ok": True}


def school_app(learning: Learning, owner_key: str = "") -> FastAPI:
    """Only the school, for beside a validator. Put HTTPS in front of it: voices and keys pass through."""
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(SmallBodies)

    @app.middleware("http")
    async def headers(request: Request, call_next):
        r = await call_next(request)
        r.headers.update({"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "X-Robots-Tag": "noindex"})
        return r

    @app.exception_handler(NotAllowed)
    async def not_allowed(_, e):
        return JSONResponse({"detail": str(e)}, 403)

    @app.exception_handler(RequestValidationError)
    async def bad_request(_, e):
        return JSONResponse({"detail": "That isn't a valid request."}, 400)
    add_school(app, learning, owner_only(owner_key))
    return app
