"""Test réel contre l'Ollama local. Sauté s'il n'est pas joignable (en CI par exemple)."""

import asyncio
import os

import pytest

from colisee_engine.connectors import Done, GenOptions, OllamaConnector, OpenAICompatConnector

URL = os.environ.get("COLISEE_TEST_OLLAMA", "http://127.0.0.1:11434")


async def _smallest():
    c = OllamaConnector(URL)
    try:
        if not await c.ping():
            return None
        models = await c.list_models()
        return min(models, key=lambda m: m.size_bytes or 0).name if models else None
    finally:
        await c.aclose()


MODEL = asyncio.run(_smallest())
pytestmark = pytest.mark.skipif(MODEL is None, reason="pas d'Ollama local avec un modèle")


@pytest.mark.parametrize(
    "make", [lambda: OllamaConnector(URL), lambda: OpenAICompatConnector(URL + "/v1")]
)
def test_same_prompt_native_and_openai(make):
    async def go():
        c = make()
        try:
            return [x async for x in c.stream(MODEL, "Réponds juste : ok", GenOptions(0, 1, 16))]
        finally:
            await c.aclose()

    done = asyncio.run(go())[-1]
    assert isinstance(done, Done)
    m = done.metrics
    assert m.tokens > 0 and m.ttft_s is not None and m.tok_s is not None
