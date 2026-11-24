"""Connecteur pour toute API compatible OpenAI : LM Studio, llama.cpp server, vLLM, Ollama /v1…

Lit aussi les champs non standard quand ils existent : `reasoning` / `reasoning_content`
(réflexion), `timings` (llama.cpp, Ollama), `usage` (avec stream_options.include_usage).
"""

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


def _params(n: int | None) -> str | None:
    """4205751296 → « 4.2B », comme Ollama."""
    if not n:
        return None
    return f"{n / 1e9:.1f}B" if n >= 1e9 else f"{n / 1e6:.0f}M"


class OpenAICompatConnector:
    kind = "openai"

    def __init__(
        self, base_url: str, name: str = "openai", api_key: str | None = None, **client_kw
    ) -> None:
        self.name = name
        self.base_url = base_url.rstrip("/")
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        self._http = httpx.AsyncClient(
            base_url=self.base_url,
            timeout=httpx.Timeout(10, read=600),
            headers=headers,
            **client_kw,
        )

    async def ping(self) -> bool:
        try:
            r = await self._http.get("/models", timeout=2)
            return r.status_code == 200 and isinstance(r.json().get("data"), list)
        except (httpx.HTTPError, ValueError, AttributeError):
            return False

    async def list_models(self) -> list[ModelInfo]:
        r = await self._http.get("/models")
        r.raise_for_status()
        out = []
        for m in r.json().get("data", []):
            meta = m.get("meta") or {}  # llama.cpp donne quelques métadonnées
            out.append(
                ModelInfo(
                    backend=self.name,
                    name=m["id"],
                    parameter_size=_params(meta.get("n_params")),
                    quantization=meta.get("ftype"),
                    size_bytes=meta.get("size"),
                    context_length=meta.get("n_ctx_train"),
                )
            )
        return sorted(out, key=lambda m: m.name)

    async def stream(
        self, model: str, prompt: str, opts: GenOptions | None = None, system: str | None = None
    ) -> AsyncIterator[Chunk | Done]:
        opts = opts or GenOptions()
        body = {
            "model": model,
            "messages": build_messages(prompt, system),
            "stream": True,
            "stream_options": {"include_usage": True},
            **{
                k: v
                for k, v in {
                    "temperature": opts.temperature,
                    "seed": opts.seed,
                    "max_tokens": opts.max_tokens,
                    "top_p": opts.top_p,
                    # Hors standard OpenAI, compris par llama.cpp server et vLLM.
                    "top_k": opts.top_k,
                    "repeat_penalty": opts.repeat_penalty,
                }.items()
                if v is not None
            },
        }

        if opts.think is False:
            # Compris par llama.cpp server et vLLM (gabarits Qwen, etc.) ; ignoré ailleurs.
            body["chat_template_kwargs"] = {"enable_thinking": False}
            body["reasoning_effort"] = "none"
        sw, text, reasoning = Stopwatch(), [], []
        usage, timings, finish = None, None, None
        async with self._http.stream("POST", "/chat/completions", json=body) as r:
            if r.status_code != 200:
                raise ConnectorError(f"{self.name}: {r.status_code} {(await r.aread()).decode()}")
            async for line in r.aiter_lines():
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    break
                ev = json.loads(data)
                if "error" in ev:
                    raise ConnectorError(f"{self.name}: {ev['error']}")
                usage = ev.get("usage") or usage
                timings = ev.get("timings") or timings
                for choice in ev.get("choices") or []:
                    delta = choice.get("delta") or {}
                    finish = choice.get("finish_reason") or finish
                    think = delta.get("reasoning_content") or delta.get("reasoning")
                    for kind, piece, acc in (
                        ("reasoning", think, reasoning),
                        ("content", delta.get("content"), text),
                    ):
                        if piece:
                            sw.tick()
                            acc.append(piece)
                            yield Chunk(piece, kind)  # type: ignore[arg-type]

        m = Metrics(finish_reason=finish)
        tokens = None
        if usage:
            tokens = usage.get("completion_tokens")
            m.prompt_tokens = usage.get("prompt_tokens")
        if timings:
            tokens = tokens if tokens is not None else timings.get("predicted_n")
            m.prompt_tokens = m.prompt_tokens or timings.get("prompt_n")
            m.server_tok_s = timings.get("predicted_per_second")
        yield Done(sw.finish(m, tokens), "".join(text), "".join(reasoning))

    async def placement(self, model: str) -> dict | None:
        return None  # l'API OpenAI ne dit pas où vit le modèle

    async def aclose(self) -> None:
        await self._http.aclose()
