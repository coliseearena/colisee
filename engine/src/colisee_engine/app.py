"""API HTTP de Colisée. Sert aussi l'interface web construite (web/dist) si elle est présente."""

from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from colisee_engine import __version__


def create_app(static_dir: Path | None = None) -> FastAPI:
    app = FastAPI(title="Colisée", version=__version__)

    @app.get("/healthz")
    def healthz() -> dict:
        return {"status": "ok"}

    @app.get("/v1/version")
    def version() -> dict:
        return {"name": "colisee", "version": __version__}

    if static_dir and static_dir.is_dir():
        app.mount("/", StaticFiles(directory=static_dir, html=True), name="web")

    return app
