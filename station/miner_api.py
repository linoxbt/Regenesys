"""What validators talk to. It runs on its own port, apart from the page people open on their phones.

Every request must be signed by a validator the owner chose, that still holds a permit, for one of our people's hotkeys.
A permit alone isn't enough: anyone who earns enough on a small subnet gets one, and this door leads to voices. The checks
run in the order Bittensor's guide asks for: cheap refusals, the raw body, the signature, the permit, and only then the JSON.
"""
from __future__ import annotations

import base64
import binascii
import hashlib

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, ValidationError
from starlette.concurrency import run_in_threadpool

from chain import auth
from chain.metagraph import Watcher
from core.config import LANGUAGES
from core.protocol import MAX_REQUEST, MAX_RESULTS, GiveTask, Health, Id, Left, Numbered, Results, Withdraw
from station.store import Station


def make_miner_app(station: Station, subnet: Watcher, nonces: auth.Nonces, validators: set[str]) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    def validator(hotkey: str) -> bool:
        graph = subnet.get()
        if graph is None:
            raise HTTPException(503, "Not connected to the chain yet.")
        member = graph.members.get(hotkey)
        return bool(member and member.validator and hotkey in validators)

    async def signed(request: Request) -> tuple[str, str, bytes]:
        """(person, validator, body), or a refusal."""
        caller, me = auth.claimed(request.headers)
        if not await run_in_threadpool(validator, caller):
            raise HTTPException(403, "Only validators this station trusts can ask.")
        person = await run_in_threadpool(station.by_hotkey, me)
        if person is None:
            raise HTTPException(401, "Not signed for anyone here.")
        body = bytearray()
        async for chunk in request.stream():
            body += chunk
            if len(body) > MAX_REQUEST:
                raise HTTPException(413, "Too big.")
        path = request.scope["raw_path"].decode("ascii", "replace")     # as sent, before anything decodes it
        if request.scope["query_string"]:
            path += "?" + request.scope["query_string"].decode("ascii", "replace")
        try:
            proven = await run_in_threadpool(auth.verify, request.headers, bytes(body), request.method, path, me, nonces)
        except auth.AuthError as e:
            raise HTTPException(401, type(e).__name__) from None
        if not await run_in_threadpool(validator, proven):
            raise HTTPException(403, "Only validators this station trusts can ask.")
        return person, proven, bytes(body)

    def read(kind: type[BaseModel], body: bytes):
        try:
            return kind.model_validate_json(body)
        except ValidationError:
            raise HTTPException(400, "That isn't a valid request.") from None

    def reply(model: BaseModel, status: int = 200) -> Response:
        return Response(model.model_dump_json(), status, media_type="application/json")

    @app.post("/v1/tasks", status_code=202)
    async def tasks(request: Request):
        person, caller, body = await signed(request)
        asked = read(GiveTask, body)
        if asked.task.person != auth.claimed(request.headers)[1]:
            raise HTTPException(400, "That task is for somebody else.")
        task, sound = asked.task.model_copy(update={"person": person}), None
        if task.kind == "listen":
            try:
                sound = base64.b64decode(asked.sound or "", validate=True)
            except binascii.Error:
                raise HTTPException(400, "That isn't a valid request.") from None
            if hashlib.sha256(sound).hexdigest() != task.audio_sha256:
                raise HTTPException(400, "The recording doesn't match its hash.")
        if not await run_in_threadpool(station.give, task, sound, caller):
            raise HTTPException(409, "They can't take that now.")
        return {"ok": True}

    @app.get("/v1/results")
    async def results(request: Request, after: int = 0):
        person, caller, _ = await signed(request)
        me = auth.claimed(request.headers)[1]
        found = await run_in_threadpool(station.results, person, max(0, after), MAX_RESULTS, caller)
        return reply(Results(results=[Numbered(n=n, result=Left(person=me) if isinstance(r, Left) else r) for n, r in found]))

    @app.get("/v1/clips/{clip_id}")
    async def clip(request: Request, clip_id: Id):
        person, caller, _ = await signed(request)
        sound = await run_in_threadpool(station.clip, person, clip_id, caller)
        if sound is None:
            raise HTTPException(404, "Not here.")
        return Response(sound, media_type="audio/flac")

    @app.post("/v1/withdraw")
    async def withdraw(request: Request):
        person, caller, body = await signed(request)
        for task_id in read(Withdraw, body).task_ids:
            await run_in_threadpool(station.cancel, person, task_id, caller)
        return {"ok": True}

    @app.get("/v1/health")
    async def health(request: Request):
        person, _, _ = await signed(request)
        p = next((p for p in await run_in_threadpool(station.roster) if p["person"] == person), None)
        if p is None:
            return reply(Health(here=False))
        return reply(Health(here=True, roles=p["roles"], languages=[x for x in p["languages"] if x in LANGUAGES],
                            seen_s_ago=max(0.0, station.now() - p["last_seen"])))

    @app.exception_handler(HTTPException)
    async def refused(_, e):
        return JSONResponse({"detail": e.detail}, e.status_code)
    return app
