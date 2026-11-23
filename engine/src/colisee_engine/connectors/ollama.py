"""Connecteur Ollama natif (/api/chat). Donne le temps de chargement et les compteurs précis."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator

import httpx

from .base import (
    Chunk,
    ConnectorError,
    Done,
    GenOptions,
    Metrics,
    ModelInfo,
    Stopwatch,
    build_messages,
)

NS = 1e9


class OllamaConnector:
    kind = "ollama"

    def __init__(
        self, base_url: str = "http://127.0.0.1:11434", name: str = "ollama", **client_kw
    ) -> None:
        self.name = name
        self.base_url = base_url.rstrip("/")
        self._http = httpx.AsyncClient(
            base_url=self.base_url, timeout=httpx.Timeout(10, read=600), **client_kw
        )

    async def ping(self) -> bool:
        try:
            r = await self._http.get("/api/version", timeout=2)
            return r.status_code == 200 and "version" in r.json()
        except (httpx.HTTPError, ValueError):
            return False

    async def list_models(self) -> list[ModelInfo]:
        r = await self._http.get("/api/tags")
        r.raise_for_status()
        out = []
        for m in r.json().get("models", []):
            d = m.get("details") or {}
            out.append(
                ModelInfo(
                    backend=self.name,
                    name=m["name"],
                    family=d.get("family"),
                    parameter_size=d.get("parameter_size"),
                    quantization=d.get("quantization_level"),
                    size_bytes=m.get("size"),
                    context_length=d.get("context_length"),
                )
            )
        return sorted(out, key=lambda m: m.name)

    async def stream(
        self, model: str, prompt: str, opts: GenOptions | None = None, system: str | None = None
    ) -> AsyncIterator[Chunk | Done]:
        opts = opts or GenOptions()
        options = {
            k: v
            for k, v in {
                "temperature": opts.temperature,
                "seed": opts.seed,
                "num_predict": opts.max_tokens,
            }.items()
            if v is not None
        }
        body = {"model": model, "messages": build_messages(prompt, system), "stream": True}
        if options:
            body["options"] = options
        if opts.think is not None:
            body["think"] = opts.think
        if opts.json:
            body["format"] = "json"
        if opts.keep_alive is not None:
            body["keep_alive"] = opts.keep_alive

        sw, text, reasoning, final = Stopwatch(), [], [], None
        async with self._http.stream("POST", "/api/chat", json=body) as r:
            if r.status_code != 200:
                raise ConnectorError(f"{self.name}: {r.status_code} {(await r.aread()).decode()}")
            async for line in r.aiter_lines():
                if not line.strip():
                    continue
                ev = json.loads(line)
                if "error" in ev:
                    raise ConnectorError(f"{self.name}: {ev['error']}")
                msg = ev.get("message") or {}
                for kind, key, acc in (
                    ("reasoning", "thinking", reasoning),
                    ("content", "content", text),
                ):
                    if piece := msg.get(key):
                        sw.tick()
                        acc.append(piece)
                        yield Chunk(piece, kind)  # type: ignore[arg-type]
                if ev.get("done"):
                    final = ev

        m = Metrics()
        tokens = None
        if final:
            tokens = final.get("eval_count")
            m.finish_reason = final.get("done_reason")
            m.prompt_tokens = final.get("prompt_eval_count")
            if final.get("load_duration") is not None:
                m.load_s = final["load_duration"] / NS
            if final.get("eval_duration") and tokens:
                m.server_tok_s = tokens / (final["eval_duration"] / NS)
        yield Done(sw.finish(m, tokens), "".join(text), "".join(reasoning))

    async def loaded_bytes(self) -> int:
        """Mémoire des modèles chargés : Ollama la libère s'il doit en charger d'autres."""
        try:
            r = await self._http.get("/api/ps", timeout=3)
            r.raise_for_status()
            return sum(m.get("size") or 0 for m in r.json().get("models", []))
        except (httpx.HTTPError, ValueError):
            return 0

    async def placement(self, model: str) -> dict | None:
        """Où le modèle est chargé (GPU, partiel, CPU), d'après /api/ps."""
        from colisee_engine.hardware import placement_from_ps

        try:
            r = await self._http.get("/api/ps", timeout=3)
            r.raise_for_status()
            return placement_from_ps(r.json(), model)
        except (httpx.HTTPError, ValueError):
            return None

    async def aclose(self) -> None:
        await self._http.aclose()
