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
from colisee_engine.hardware import machine_profile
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


def create_app(static_dir: Path | None = None, registry: Registry | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.registry = registry or Registry.from_env()
        yield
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

    if static_dir and static_dir.is_dir():
        app.mount("/", StaticFiles(directory=static_dir, html=True), name="web")

    return app
