"""API HTTP de Colisée. Sert aussi l'interface web construite (web/dist) si elle est présente."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from colisee_engine import __version__
from colisee_engine.connectors import Chunk, ConnectorError, Done, GenOptions, Registry
from colisee_engine.db import DB
from colisee_engine.fight import Arena, FightSpec, compare
from colisee_engine.hardware import db_path, machine_profile
from colisee_engine.measure import measured_stream


class RunRequest(BaseModel):
    model: str = Field(description="`moteur/modèle`, ex. `ollama/qwen3.5:4b`")
    prompt: str
    system: str | None = None
    temperature: float | None = None
    seed: int | None = None
    max_tokens: int | None = Field(default=None, gt=0)


def sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


class FightRequest(BaseModel):
    models: list[str] = Field(min_length=2, max_length=4)
    prompt: str
    system: str | None = None
    temperature: float | None = None
    seed: int | None = None
    max_tokens: int | None = Field(default=None, gt=0)
    mode: str = "auto"
    think: bool | None = None


def create_app(
    static_dir: Path | None = None,
    registry: Registry | None = None,
    db: DB | None = None,
    sampler_factory=None,
) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.registry = registry or Registry.from_env()
        app.state.db = db or DB(db_path())
        app.state.arena = Arena(app.state.registry, app.state.db, sampler_factory)
        await app.state.arena.start()
        yield
        await app.state.arena.stop()
        await app.state.registry.aclose()

    app = FastAPI(title="Colisée", version=__version__, lifespan=lifespan)

    @app.get("/healthz")
    def healthz() -> dict:
        return {"status": "ok"}

    @app.get("/v1/version")
    def version() -> dict:
        return {"name": "colisee", "version": __version__}

    @app.get("/v1/machine")
    def machine() -> dict:
        """Profil de la machine : CPU, RAM, GPU, OS."""
        return machine_profile()

    @app.get("/v1/models")
    async def models(request: Request) -> dict:
        """Moteurs configurés (en ligne ou non) et tous les modèles installés."""
        return await request.app.state.registry.discover()

    @app.post("/v1/run")
    async def run(req: RunRequest, request: Request) -> StreamingResponse:
        """Un passage d'un modèle, en SSE : `token`… puis `done` (mesures) ou `error`."""
        reg: Registry = request.app.state.registry
        backend, sep, model = req.model.partition("/")
        if not sep or backend not in reg.connectors:
            raise HTTPException(400, f"modèle attendu sous la forme moteur/modèle : {req.model}")
        conn = reg.get(backend)
        opts = GenOptions(req.temperature, req.seed, req.max_tokens)

        async def gen() -> AsyncIterator[str]:
            try:
                async for item in measured_stream(conn, model, req.prompt, opts, req.system):
                    if isinstance(item, Chunk):
                        yield sse("token", {"text": item.text, "kind": item.kind})
                    elif isinstance(item, Done):
                        yield sse(
                            "done",
                            {
                                "model": req.model,
                                **item.metrics.to_dict(),
                                "hardware": item.hardware,
                            },
                        )
            except (ConnectorError, OSError) as e:
                yield sse("error", {"model": req.model, "message": str(e)})

        return StreamingResponse(gen(), media_type="text/event-stream")

    def _fight_or_404(request: Request, fid: str, timeline: bool = False) -> dict:
        f = request.app.state.db.get_fight(fid, timeline=timeline)
        if f is None:
            raise HTTPException(404, f"combat inconnu : {fid}")
        return f

    @app.post("/v1/fights", status_code=202)
    async def create_fight(req: FightRequest, request: Request) -> dict:
        """Met un combat en file. Suivre le direct sur /v1/fights/{id}/events."""
        try:
            fid = request.app.state.arena.submit(FightSpec(**req.model_dump()))
        except ValueError as e:
            raise HTTPException(400, str(e)) from None
        return {"id": fid, "status": "en_attente"}

    @app.get("/v1/fights")
    def list_fights(request: Request, limit: int = 20) -> list[dict]:
        return request.app.state.db.list_fights(limit)

    @app.get("/v1/fights/{fid}")
    def get_fight(fid: str, request: Request, timeline: bool = False) -> dict:
        f = _fight_or_404(request, fid, timeline)
        if f["machine_id"]:
            f["machine"] = (request.app.state.db.get_machine(f["machine_id"]) or {}).get("profile")
        return f

    @app.get("/v1/fights/{fid}/events")
    async def fight_events(fid: str, request: Request) -> StreamingResponse:
        """Direct du combat en SSE. Commence par un `snapshot` de l'état courant."""
        arena: Arena = request.app.state.arena
        _fight_or_404(request, fid)
        q = arena.subscribe(fid)

        async def gen() -> AsyncIterator[str]:
            try:
                snap = request.app.state.db.get_fight(fid)
                yield sse("snapshot", snap)
                if snap["status"] in ("termine", "annule", "erreur", "interrompu"):
                    return
                while True:
                    ev = await q.get()
                    if ev is None:
                        return
                    yield sse(ev.pop("event"), ev)
            finally:
                arena.unsubscribe(fid, q)

        return StreamingResponse(gen(), media_type="text/event-stream")

    @app.post("/v1/fights/{fid}/cancel")
    async def cancel_fight(fid: str, request: Request) -> dict:
        _fight_or_404(request, fid)
        ok = await request.app.state.arena.cancel(fid)
        return {"id": fid, "cancelled": ok}

    @app.post("/v1/fights/{fid}/resume")
    def resume_fight(fid: str, request: Request) -> dict:
        _fight_or_404(request, fid)
        if not request.app.state.arena.resume(fid):
            raise HTTPException(
                409, "seuls les combats annulés, interrompus ou en erreur reprennent"
            )
        return {"id": fid, "status": "en_attente"}

    @app.get("/v1/fights/{a}/compare/{b}")
    def compare_fights(a: str, b: str, request: Request) -> dict:
        rows = compare(_fight_or_404(request, a), _fight_or_404(request, b))
        return {"identical": all(r["identical"] for r in rows), "models": rows}

    if static_dir and static_dir.is_dir():
        app.mount("/", StaticFiles(directory=static_dir, html=True), name="web")

    return app
