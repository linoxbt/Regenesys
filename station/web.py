"""What a phone talks to. Every reply is plain words, and none says whether an answer was right."""
from __future__ import annotations

import hashlib
import hmac
import json
from pathlib import Path
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import Field
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect

from core import audio, scenes
from core.config import CHECKED_SCREENS, CONSENT_VERSION, LANGUAGES, NAME, SCREENS, SUBNET_CONSENT_VERSION
from core.limits import Arrivals, Busy, SmallBodies, Uploads, app_recording
from core.protocol import Id, LanguageAnswer
from station.control import add_control
from station.learn import Learning
from station.passkeys import Passkeys
from station.school import Body, Languages, Token, add_school, came_from, owner_only
from station.store import NotAllowed, Station

BUILT = Path(__file__).resolve().parents[1] / "web" / "dist"
SPOKEN = ("consent", "speak", "listen")     # voice instructions, each recorded by a real speaker


class Agree(Body):
    adult: bool
    testing: bool
    public_demo: bool = False
    research: bool = False
    learn: bool = False                 # may AI learn from their recordings?
    screen: Literal[SCREENS] = "en"     # the language they read all this in
    version: str | None = None          # the wording their page showed. The pages and this server are updated separately


class Choices(Body):
    public_demo: bool
    research: bool
    learn: bool | None = None           # None from an older page, which doesn't ask


class Join(Body):
    languages: Languages


class Wallet(Body):
    address: Annotated[str, Field(max_length=60)] | None      # public. None takes it back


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


class Passkey(Body):
    credential: dict                    # what the phone answered. station/passkeys.py checks every part of it


# The public pages carry the same rules on Vercel. tests/test_site.py compares the two.
PAGE_HEADERS = {
    "Referrer-Policy": "no-referrer", "X-Content-Type-Options": "nosniff", "Permissions-Policy": "microphone=(self)",
    "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; media-src blob:; base-uri 'none'; "
                               "form-action 'none'; frame-ancestors 'none'"}


def make_app(station: Station, pay_note: str = "", drafts: bool = False, built: Path | None = BUILT,
             owner_key: str = "", trust_as_gold=None, earned_by=None, scheduler=None, open_doors: bool = False,
             site: str = "", subnet=None) -> FastAPI:
    """`built` holds the pages. Pass None for a server that only answers the app, with the pages hosted elsewhere.
    `earned_by` gives the tokens the chain holds for a hotkey, or None when we can't tell.
    `scheduler` is given when rounds come from this same process. It can say how a recording did, and take reports.
    `subnet` is given when the server also has people on the subnet. Their rounds come from there, and so does what became of them.
    `open_doors` lets anyone start without an invitation, and lets AI learn from the speakers who say yes.
    `site` is the address people see, such as https://example.org. Without it nobody can sign in with a passkey."""
    owner = owner_only(owner_key)
    screens = SCREENS if drafts else CHECKED_SCREENS
    earned_by = subnet.earned if subnet else earned_by

    def judge(token: str) -> tuple:
        """Who hands this person their rounds, if it's in this process, and what they call them."""
        hotkey = station.on_subnet(token)
        return (subnet and subnet.rounds, hotkey) if hotkey else (scheduler, station.id_of(token))

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    uploads, arrivals, sign_ins = Uploads(), Arrivals(), Arrivals(network=300, everyone=10_000)
    passkeys = Passkeys(station, site) if site else None
    learning = Learning(station, scheduler, scheduler.now) if scheduler and open_doors else None
    app.add_middleware(SmallBodies, big=app_recording)

    @app.middleware("http")
    async def headers(request: Request, call_next):
        r = await call_next(request)
        path = request.url.path
        if path.startswith("/test/"):       # the 20-clip test sends its own
            return r
        r.headers.update(PAGE_HEADERS)
        if built is None or path.startswith(("/api/", "/app", "/owner", "/team")):
            r.headers["X-Robots-Tag"] = "noindex"
        r.headers.setdefault("Cache-Control", "public, max-age=31536000, immutable"
                             if path.startswith("/assets/") else "no-store")
        return r

    @app.exception_handler(NotAllowed)
    async def not_allowed(_, e):
        return JSONResponse({"detail": str(e)}, 403)

    @app.exception_handler(Busy)
    async def busy(_, e):               # the phone keeps the clip and sends it again in a while
        return JSONResponse({"detail": "The server is busy. Your recording is safe and will be sent again."}, 429, {"Retry-After": "20"})

    @app.exception_handler(ClientDisconnect)
    async def lost_signal(_, e):        # the phone keeps the clip and sends it again
        return Response(status_code=400)

    @app.exception_handler(RequestValidationError)
    async def bad_request(_, e):
        return JSONResponse({"detail": "Something went wrong. Please reload the page."}, 400)

    @app.get("/api/open")
    def doors():
        """For someone with no link yet."""
        return {"open": open_doors, "name": NAME, "language_names": LANGUAGES, "passkeys": passkeys and passkeys.place}

    @app.post("/api/join")
    def join(request: Request, body: Join):
        if not open_doors:
            raise HTTPException(403, "You need an invitation to take part.")
        try:                    # the visitor's address comes first
            arrivals.one(came_from(request))
        except Busy:
            return JSONResponse({"detail": "Too many people are joining right now. Please try again in an hour."}, 429, {"Retry-After": "3600"})
        return {"key": station.join(body.languages)}

    def with_passkeys() -> Passkeys:
        if passkeys is None:
            raise HTTPException(404)
        return passkeys

    @app.post("/api/signin/ask")
    def ask(request: Request, p: Passkeys = Depends(with_passkeys)):
        try:
            sign_ins.one(came_from(request))
        except Busy:
            return JSONResponse({"detail": "Too many people are signing in right now. Please try again in an hour."}, 429, {"Retry-After": "3600"})
        return p.ask()

    @app.post("/api/signin")
    def sign_in(body: Passkey, p: Passkeys = Depends(with_passkeys)):
        return {"key": p.enter(body.credential)}

    @app.post("/api/passkey/ask")
    def offer(token: Token, p: Passkeys = Depends(with_passkeys)):
        return p.offer(token)

    @app.post("/api/passkey")
    def add_passkey(token: Token, body: Passkey, p: Passkeys = Depends(with_passkeys)):
        p.add(token, body.credential)
        return {"ok": True}

    @app.post("/api/signout")
    def sign_out(token: Token, p: Passkeys = Depends(with_passkeys)):
        p.leave(token)
        return {"ok": True}

    @app.get("/api/state")
    def state(token: Token, seen: str = ""):
        """`seen` is the mark of the last reply this page got. If nothing has changed the pictures aren't sent again."""
        s = whole_state(token)
        mark = hashlib.sha256(json.dumps(s, sort_keys=True).encode()).hexdigest()[:16]
        return {"same": True, "mark": mark} if hmac.compare_digest(mark.encode(), seen.encode()) else s | {"mark": mark}

    def whole_state(token: str) -> dict:
        s = station.state(token)
        for kind in ("speak", "listen"):
            if task := (s.get(kind) or {}).get("task"):
                # Only these fields reach the page. The hash stays here: it would let friends match clips.
                keep = {"task_id", "language", "min_s", "max_s"} | ({"target"} if kind == "speak" else set())
                s[kind]["task"] = {k: v for k, v in task.items() if k in keep} | {
                    "pictures": [scenes.svg(scenes.Scene(**p)) for p in task["pictures"]]}
        rounds, who = judge(token)
        if rounds and s.get("listen"):
            s["listen"]["waiting"] = rounds.waiting_for(who, s["languages"])
        hotkey = s.pop("hotkey")
        s |= {"on_subnet": bool(hotkey), "earned": earned_by(hotkey) if earned_by and hotkey and s["step"] == "work" else None}
        return s | {"name": NAME, "language_names": LANGUAGES, "pay_note": pay_note, "tells": rounds is not None,
                    "passkeys": passkeys and passkeys.place, "teaches": learning is not None or bool(hotkey),
                    "version": SUBNET_CONSENT_VERSION if hotkey else CONSENT_VERSION, "screens": screens,
                    "draft_screens": [x for x in screens if x not in CHECKED_SCREENS], "spoken": [
            f"{n}_{x}" for n in SPOKEN for x in s["languages"] if station.spoken(n, x).exists()]}

    @app.post("/api/agree")
    def agree(token: Token, body: Agree):
        if not (body.adult and body.testing):
            raise HTTPException(400, "You need to be 18 or older and agree to take part.")
        if body.screen not in screens:
            raise HTTPException(400, "Something went wrong. Please reload the page.")
        if body.version is not None and body.version != (
                SUBNET_CONSENT_VERSION if station.on_subnet(token) else CONSENT_VERSION):
            raise HTTPException(409, "Something went wrong. Please reload the page.")
        station.agree(token, body.public_demo, body.research, body.screen, body.learn)
        return {"ok": True}

    @app.post("/api/choices")
    def choices(token: Token, body: Choices):
        station.choose(token, body.public_demo, body.research, body.learn)
        return {"ok": True}

    @app.post("/api/wallet")
    def wallet(token: Token, body: Wallet):
        station.set_wallet(token, body.address)
        return {"ok": True}

    @app.post("/api/languages")
    def languages(token: Token, body: Join):
        station.set_languages(token, body.languages)
        return {"ok": True}

    @app.get("/api/mine")
    def mine(token: Token):
        """Someone's own recordings and what became of them."""
        rounds, who = judge(token)
        known = rounds.progress(who) if rounds else {}
        return {"clips": [{"clip": c["clip"], "language": c["task"]["language"], "at": c["at"],
                           "picture": scenes.svg(scenes.Scene(**c["task"]["pictures"][c["task"]["target"]])),
                           **known.get(c["clip"], {"status": "waiting", "heard": 0, "found": 0})} for c in station.mine(token)]}

    @app.get("/api/mine/{clip}")
    def my_sound(token: Token, clip: Id):
        return Response(station.my_sound(token, clip), media_type="audio/flac")

    @app.post("/api/report")
    def report(token: Token, body: TaskOnly):
        """A listener says a recording shouldn't be here."""
        hidden = False
        rounds, who = judge(token)
        if rounds:
            task = station.listen_task(token, body.task_id)
            hidden = rounds.report(who, task)
            station.cancel(station.id_of(token), task, subnet.me if subnet and rounds is subnet.rounds else "")
        return {"ok": True, "hidden": hidden}

    @app.post("/api/clip/{task_id}")
    async def clip(token: Token, task_id: Id, request: Request):
        await run_in_threadpool(station.state, token)       # they're here
        await run_in_threadpool(station.speak_task, token, task_id)     # only for a picture they agreed to describe
        with uploads.one(token):
            raw = await uploads.read(token, request, audio.MAX_APP_UPLOAD)
            if raw is None:
                return JSONResponse({"detail": "That recording is too big. Please keep it short.", "record_again": True}, 413)
            async with uploads.turn(token):
                return await run_in_threadpool(save, token, task_id, raw)

    def save(token: str, task_id: str, raw: bytes):
        task = station.speak_task(token, task_id)
        if task is None:
            # Already have it, or its time ran out. Either way the phone can let go of its copy, but it's told which.
            return {"ok": True, "counted": station.has_clip(token, task_id)}
        try:
            a = audio.process(raw)
            problem = a.problem(task.min_s, task.max_s)
        except audio.Unwell:
            raise Busy from None
        except audio.BadAudio as e:
            problem = str(e)
        if problem:
            return JSONResponse({"detail": problem, "record_again": True}, 422)
        return {"ok": True, "counted": station.save_clip(token, task_id, a.flac, a.sha256, a.duration_ms)}

    @app.post("/api/redo")
    def redo(token: Token, body: Redo):
        station.redo(token, body.task_id, body.reason)
        return {"ok": True}

    @app.post("/api/skip")
    def skip(token: Token, body: TaskOnly):
        station.skip(token, body.task_id)
        return {"ok": True}

    @app.post("/api/pick")
    def pick(token: Token, body: TaskOnly):
        """The one they want to hear, from the list they were dealt."""
        station.pick(token, body.task_id)
        return {"ok": True}

    @app.get("/api/sound/{task_id}")
    def sound(token: Token, task_id: Id):
        return Response(station.sound(token, task_id), media_type="audio/flac")

    @app.get("/api/spoken/{name}/{language}")
    def spoken_file(token: Token, name: Literal["consent", "speak", "listen"], language: str):
        station.state(token)
        if language not in LANGUAGES or not station.spoken(name, language).exists():
            raise HTTPException(404, "No spoken version yet.")
        return FileResponse(station.spoken(name, language), media_type="audio/mpeg")

    @app.post("/api/answer")
    def answer(token: Token, body: Answer):
        return {"ok": True, "counted": station.answer(token, body.task_id, body.pick, body.language_ok, body.answer_ms)}

    @app.post("/api/leave")
    def leave(token: Token):
        station.leave(token)
        return {"ok": True}

    # ------------------------------------------------- the owner, and AI that learns. AI gets no vote and no pay
    add_control(app, station, scheduler, learning, owner, trust_as_gold, subnet)
    if subnet:
        @app.get("/api/subnet")
        def on_chain():
            return subnet.status()
    if learning:
        add_school(app, learning, owner)

    @app.get("/healthz")
    def healthz():
        return {"ok": True}

    if built and (built / "index.html").exists():
        pages = {f.stem: f for f in built.glob("*.html") if f.stem not in ("404", "test")}
        for folder in ("assets", "pictures"):
            app.mount(f"/{folder}", StaticFiles(directory=built / folder))

        @app.get("/{path:path}", response_class=HTMLResponse)
        def page(path: str):
            path = path.rstrip("/")
            name = "index" if path == "" else "app" if path.startswith("app/") else path.replace("/", "-")
            if name in pages:
                return HTMLResponse(pages[name].read_text())
            return HTMLResponse((built / "404.html").read_text(), 404)
    return app
