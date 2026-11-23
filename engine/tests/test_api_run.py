import httpx
from fastapi.testclient import TestClient

from colisee_engine.app import create_app
from colisee_engine.connectors import OllamaConnector, Registry


def fake_ollama(req):
    if req.url.path == "/api/version":
        return httpx.Response(200, json={"version": "1"})
    if req.url.path == "/api/tags":
        return httpx.Response(200, json={"models": [{"name": "m:1b", "details": {}}]})
    if req.content and b'"absent"' in req.content:
        return httpx.Response(200, text='{"error":"model \\"absent\\" not found"}\n')
    return httpx.Response(
        200,
        text='{"message":{"content":"Salut"},"done":false}\n'
        '{"message":{"content":""},"done":true,"eval_count":1,"done_reason":"stop"}\n',
    )


def client():
    reg = Registry([OllamaConnector("http://o", transport=httpx.MockTransport(fake_ollama))])
    return TestClient(create_app(registry=reg))


def events(text):
    out = []
    for block in text.strip().split("\n\n"):
        lines = dict(line.split(": ", 1) for line in block.splitlines())
        out.append((lines["event"], lines["data"]))
    return out


def test_models_endpoint():
    with client() as c:
        d = c.get("/v1/models").json()
    assert d["models"][0]["ref"] == "ollama/m:1b"


def test_run_streams_tokens_then_done():
    with client() as c:
        r = c.post("/v1/run", json={"model": "ollama/m:1b", "prompt": "hey", "seed": 1})
    ev = events(r.text)
    assert r.headers["content-type"].startswith("text/event-stream")
    assert ev[0] == ("token", '{"text": "Salut", "kind": "content"}')
    assert ev[-1][0] == "done" and '"tokens": 1' in ev[-1][1]


def test_run_reports_engine_error_as_event():
    with client() as c:
        r = c.post("/v1/run", json={"model": "ollama/absent", "prompt": "hey"})
    assert events(r.text)[-1][0] == "error"


def test_run_rejects_unknown_backend():
    with client() as c:
        assert c.post("/v1/run", json={"model": "nope/m", "prompt": "x"}).status_code == 400
