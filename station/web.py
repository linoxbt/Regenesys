"""What a phone talks to. Every reply is plain words, and none says whether an answer was right."""
from __future__ import annotations

from pathlib import Path
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from core import audio, scenes
from core.config import CHECKED_SCREENS, LANGUAGES, NAME, SCREENS
from core.protocol import Id, LanguageAnswer
from station.store import NotAllowed, Station

BUILT = Path(__file__).resolve().parents[1] / "web" / "dist"
SPOKEN = ("consent", "speak", "listen")     # voice instructions, each recorded by a real speaker


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Agree(Body):
    adult: bool
    testing: bool
    public_demo: bool = False
    research: bool = False
    screen: Literal["en", "hau"] = "en"     # the language they read all this in


class Redo(Body):
    task_id: Id
    reason: Literal["noise", "interrupted", "mistake", "cut off"]


class TaskOnly(Body):
    task_id: Id


class Answer(Body):
    task_id: Id
    pick: Annotated[int, Field(ge=0, le=5)] | None
    language_ok: LanguageAnswer
    answer_ms: Annotated[int, Field(ge=0, le=86_400_000)]


def bearer(authorization: Annotated[str, Header()] = "") -> str:
    """The link key travels in a header. In the link it sits after a #, so it never reaches a server log."""
    return authorization.removeprefix("Bearer ")


Token = Annotated[str, Depends(bearer)]


def make_app(station: Station, pay_note: str = "", drafts: bool = False, built: Path = BUILT) -> FastAPI:
    screens = SCREENS if drafts else CHECKED_SCREENS
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def headers(request: Request, call_next):
        r = await call_next(request)
        r.headers.update({
            "Referrer-Policy": "no-referrer", "X-Robots-Tag": "noindex", "X-Content-Type-Options": "nosniff",
            "Permissions-Policy": "microphone=(self)",
            "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; media-src blob:; frame-ancestors 'none'"})
        r.headers.setdefault("Cache-Control", "public, max-age=31536000, immutable"
                             if request.url.path.startswith("/assets/") else "no-store")
        return r

    @app.exception_handler(NotAllowed)
    async def not_allowed(_, e):
        return JSONResponse({"detail": str(e)}, 403)

    @app.exception_handler(RequestValidationError)
    async def bad_request(_, e):
        return JSONResponse({"detail": "Something went wrong. Please reload the page."}, 400)

    def spoken(name: str, language: str) -> Path:
        return station.folder / "spoken" / f"{name}_{language}.mp3"

    @app.get("/api/state")
    def state(token: Token):
        s = station.state(token)
        for kind in ("speak", "listen"):
            if task := (s.get(kind) or {}).get("task"):
                # Only these fields reach the page. The hash stays here: it would let friends match clips.
                keep = {"task_id", "language", "min_s", "max_s"} | ({"target"} if kind == "speak" else set())
                s[kind]["task"] = {k: v for k, v in task.items() if k in keep} | {
                    "pictures": [scenes.svg(scenes.Scene(**p)) for p in task["pictures"]]}
        return s | {"name": NAME, "language_names": LANGUAGES, "pay_note": pay_note, "screens": screens,
                    "draft_screens": [x for x in screens if x not in CHECKED_SCREENS], "spoken": [
            f"{n}_{x}" for n in SPOKEN for x in s["languages"] if spoken(n, x).exists()]}

    @app.post("/api/agree")
    def agree(token: Token, body: Agree):
        if not (body.adult and body.testing):
            raise HTTPException(400, "You need to be 18 or older and agree to take part.")
        if body.screen not in screens:
            raise HTTPException(400, "Something went wrong. Please reload the page.")
        station.agree(token, body.public_demo, body.research, body.screen)
        return {"ok": True}

    @app.post("/api/clip/{task_id}")
    async def clip(token: Token, task_id: Id, request: Request):
        raw = bytearray()
        async for chunk in request.stream():
            raw += chunk
            if len(raw) > audio.MAX_UPLOAD:
                raise HTTPException(413, "That recording is too big. Please keep it short.")
        return await run_in_threadpool(save, token, task_id, bytes(raw))

    def save(token: str, task_id: str, raw: bytes):
        task = station.speak_task(token, task_id)
        if task is None:
            return {"ok": True}         # already have it, or its time ran out: the phone can let go of its copy
        try:
            a = audio.process(raw)
            problem = a.problem(task.min_s, task.max_s)
        except audio.BadAudio as e:
            problem = str(e)
        if problem:
            return JSONResponse({"detail": problem, "record_again": True}, 422)
        station.save_clip(token, task_id, a.flac, a.sha256, a.duration_ms)
        return {"ok": True}

    @app.post("/api/redo")
    def redo(token: Token, body: Redo):
        station.redo(token, body.task_id, body.reason)
        return {"ok": True}

    @app.post("/api/skip")
    def skip(token: Token, body: TaskOnly):
        station.skip(token, body.task_id)
        return {"ok": True}

    @app.get("/api/sound/{task_id}")
    def sound(token: Token, task_id: Id):
        return Response(station.sound(token, task_id), media_type="audio/flac")

    @app.get("/api/spoken/{name}/{language}")
    def spoken_file(token: Token, name: Literal["consent", "speak", "listen"], language: str):
        station.state(token)
        if language not in LANGUAGES or not spoken(name, language).exists():
            raise HTTPException(404, "No spoken version yet.")
        return FileResponse(spoken(name, language), media_type="audio/mpeg")

    @app.post("/api/answer")
    def answer(token: Token, body: Answer):
        station.answer(token, body.task_id, body.pick, body.language_ok, body.answer_ms)
        return {"ok": True}

    @app.post("/api/leave")
    def leave(token: Token):
        station.leave(token)
        return {"ok": True}

    @app.get("/healthz")
    def healthz():
        return {"ok": True}

    if (built / "index.html").exists():
        app.mount("/assets", StaticFiles(directory=built / "assets"))

        @app.get("/", response_class=HTMLResponse)
        def page():
            return HTMLResponse((built / "index.html").read_text())
    return app
