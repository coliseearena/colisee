import asyncio
import json

import httpx
import pytest

from colisee_engine.connectors import (
    Chunk,
    ConnectorError,
    Done,
    GenOptions,
    OllamaConnector,
    OpenAICompatConnector,
    Registry,
    parse_backends,
)


def collect(agen):
    async def go():
        return [x async for x in agen]

    return asyncio.run(go())


def ndjson(*events):
    return "".join(json.dumps(e) + "\n" for e in events)


def sse(*events):
    return "".join(f"data: {json.dumps(e)}\n\n" for e in events) + "data: [DONE]\n\n"


# --- Ollama ---------------------------------------------------------------------------------


def ollama(handler):
    return OllamaConnector("http://o", transport=httpx.MockTransport(handler))


def test_ollama_list_models():
    def h(req):
        assert req.url.path == "/api/tags"
        return httpx.Response(
            200,
            json={
                "models": [
                    {
                        "name": "qwen3.5:4b",
                        "size": 3_300_000_000,
                        "details": {
                            "family": "qwen35",
                            "parameter_size": "4.2B",
                            "quantization_level": "Q4_K_M",
                            "context_length": 262144,
                        },
                    },
                    {"name": "a:1b", "details": {}},
                ]
            },
        )

    models = asyncio.run(ollama(h).list_models())
    assert [m.ref for m in models] == ["ollama/a:1b", "ollama/qwen3.5:4b"]
    assert models[1].quantization == "Q4_K_M" and models[1].parameter_size == "4.2B"


def test_ollama_stream_options_reasoning_and_metrics():
    seen = {}

    def h(req):
        seen.update(json.loads(req.content))
        return httpx.Response(
            200,
            text=ndjson(
                {"message": {"thinking": "Hmm"}, "done": False},
                {"message": {"content": "Bon"}, "done": False},
                {"message": {"content": "jour"}, "done": False},
                {
                    "message": {"content": ""},
                    "done": True,
                    "done_reason": "stop",
                    "load_duration": 2_000_000_000,
                    "prompt_eval_count": 12,
                    "eval_count": 3,
                    "eval_duration": 500_000_000,
                },
            ),
        )

    items = collect(
        ollama(h).stream("m", "salut", GenOptions(temperature=0, seed=7, max_tokens=50), "sys")
    )
    assert seen["options"] == {"temperature": 0, "seed": 7, "num_predict": 50}
    assert seen["messages"][0] == {"role": "system", "content": "sys"}
    chunks = [i for i in items if isinstance(i, Chunk)]
    assert [(c.kind, c.text) for c in chunks] == [
        ("reasoning", "Hmm"),
        ("content", "Bon"),
        ("content", "jour"),
    ]
    done = items[-1]
    assert isinstance(done, Done) and done.text == "Bonjour" and done.reasoning == "Hmm"
    m = done.metrics
    assert m.tokens == 3 and m.tokens_source == "serveur"
    assert m.load_s == 2.0 and m.prompt_tokens == 12 and m.server_tok_s == 6.0
    assert m.finish_reason == "stop" and m.ttft_s is not None and m.ttft_s <= m.total_s


def test_ollama_error_in_stream():
    def h(req):
        return httpx.Response(200, text=ndjson({"error": "model not found"}))

    with pytest.raises(ConnectorError, match="model not found"):
        collect(ollama(h).stream("absent", "x"))


def test_ollama_http_error():
    def h(req):
        return httpx.Response(404, text="nope")

    with pytest.raises(ConnectorError, match="404"):
        collect(ollama(h).stream("absent", "x"))


# --- Compatible OpenAI ----------------------------------------------------------------------


def oai(handler):
    return OpenAICompatConnector("http://l/v1", name="lms", transport=httpx.MockTransport(handler))


def test_openai_list_models_with_llamacpp_meta():
    def h(req):
        assert req.url.path == "/v1/models"
        return httpx.Response(
            200,
            json={
                "data": [
                    {"id": "plain"},
                    {
                        "id": "qwen",
                        "meta": {"n_params": 4_205_751_296, "ftype": "Q4_K - Medium", "size": 9},
                    },
                ]
            },
        )

    plain, qwen = asyncio.run(oai(h).list_models())
    assert plain.ref == "lms/plain" and plain.parameter_size is None
    assert qwen.parameter_size == "4.2B" and qwen.quantization == "Q4_K - Medium"


def test_openai_stream_usage_timings_and_reasoning_variants():
    seen = {}

    def h(req):
        seen.update(json.loads(req.content))
        return httpx.Response(
            200,
            text=sse(
                {"choices": [{"delta": {"role": "assistant", "reasoning_content": "Je"}}]},
                {"choices": [{"delta": {"content": "", "reasoning": " pense"}}]},
                {"choices": [{"delta": {"content": "Oui"}}]},
                {"choices": [{"delta": {}, "finish_reason": "stop"}]},
                {
                    "choices": [],
                    "usage": {"prompt_tokens": 5, "completion_tokens": 3},
                    "timings": {"predicted_per_second": 42.0},
                },
            ),
        )

    items = collect(oai(h).stream("qwen", "q", GenOptions(seed=1, max_tokens=9)))
    assert seen["stream_options"] == {"include_usage": True}
    assert seen["seed"] == 1 and seen["max_tokens"] == 9 and "temperature" not in seen
    done = items[-1]
    assert done.text == "Oui" and done.reasoning == "Je pense"
    m = done.metrics
    assert (m.tokens, m.tokens_source, m.prompt_tokens) == (3, "serveur", 5)
    assert m.server_tok_s == 42.0 and m.finish_reason == "stop" and m.load_s is None


def test_openai_without_usage_counts_chunks():
    def h(req):
        return httpx.Response(
            200, text=sse(*({"choices": [{"delta": {"content": c}}]} for c in "abcd"))
        )

    m = collect(oai(h).stream("x", "q"))[-1].metrics
    assert (m.tokens, m.tokens_source) == (4, "client")
    assert m.tok_s is not None and m.tok_s > 0


def test_openai_ping_rejects_non_openai_server():
    # Ex. cAdvisor sur le port 8080 : répond 200 mais pas en JSON OpenAI.
    def h(req):
        return httpx.Response(200, text="<html>cadvisor</html>")

    assert asyncio.run(oai(h).ping()) is False


# --- Registre --------------------------------------------------------------------------------


def test_parse_backends():
    assert parse_backends("a=ollama:http://h:1, b=openai:http://h:2/v1") == [
        ("a", "ollama", "http://h:1"),
        ("b", "openai", "http://h:2/v1"),
    ]
    with pytest.raises(ValueError):
        parse_backends("a=vllm:http://h")


def test_registry_discover_keeps_offline_backends_visible():
    def up(req):
        if req.url.path == "/api/version":
            return httpx.Response(200, json={"version": "1"})
        return httpx.Response(200, json={"models": [{"name": "m:1b", "details": {}}]})

    def down(req):
        raise httpx.ConnectError("refusé")

    reg = Registry(
        [
            OllamaConnector("http://o", transport=httpx.MockTransport(up)),
            OpenAICompatConnector("http://l/v1", name="lms", transport=httpx.MockTransport(down)),
        ]
    )
    found = asyncio.run(reg.discover())
    assert [(b["name"], b["online"]) for b in found["backends"]] == [
        ("ollama", True),
        ("lms", False),
    ]
    assert [m["ref"] for m in found["models"]] == ["ollama/m:1b"]
    conn, model = reg.resolve("lms/qwen:4b")
    assert conn.name == "lms" and model == "qwen:4b"
    assert reg.resolve("m:1b")[0].name == "ollama"


def test_registry_from_env(monkeypatch):
    monkeypatch.delenv("COLISEE_BACKENDS", raising=False)
    monkeypatch.setenv("OLLAMA_HOST", "10.0.0.5:11434")
    reg = Registry.from_env()
    assert reg.get("ollama").base_url == "http://10.0.0.5:11434"
    assert "lmstudio" in reg.connectors
    monkeypatch.setenv("COLISEE_BACKENDS", "x=openai:http://h/v1")
    assert list(Registry.from_env().connectors) == ["x"]
