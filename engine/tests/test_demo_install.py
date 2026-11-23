import asyncio

import httpx
from fastapi.testclient import TestClient

from colisee_engine.app import create_app
from colisee_engine.connectors import OllamaConnector, Registry
from colisee_engine.demo import DEMO_FILE, demo_db


def test_demo_data_is_bundled_and_complete():
    db = demo_db()
    fights = db.list_fights(100)
    assert len(fights) >= 8
    f = db.get_fight("8b2bb92a2809", timeline=True)
    assert len(f["entries"]) == 4 and all(e["timeline"] for e in f["entries"])
    assert DEMO_FILE.stat().st_size < 1_000_000
    assert db.list_pack_runs()


def test_demo_mode_serves_recorded_fights_without_engines(monkeypatch):
    monkeypatch.setenv("COLISEE_DEMO", "1")
    with TestClient(create_app(registry=Registry.from_env())) as c:
        v = c.get("/v1/version").json()
        assert v["demo"] is True
        assert c.get("/v1/models").json()["backends"] == []
        assert len(c.get("/v1/fights?limit=50").json()) >= 8
        f = c.get("/v1/fights/8b2bb92a2809").json()
        assert f["verdict"]["status"] == "termine"  # verdicts recalculés au démarrage
        assert (
            c.post("/v1/fights/8b2bb92a2809/vote", json={"outcome": "delegue"}).status_code == 200
        )
        assert c.get("/v1/elo").json()["ranking"]
        assert c.get("/v1/conseil").json()["verdicts"]


def test_locate_ollama_tries_docker_host_addresses(monkeypatch):
    seen = []

    async def fake_ping(self):
        seen.append(self.base_url)
        return self.base_url == "http://host.docker.internal:11434"

    monkeypatch.setattr(OllamaConnector, "ping", fake_ping)
    monkeypatch.delenv("OLLAMA_HOST", raising=False)
    monkeypatch.delenv("COLISEE_BACKENDS", raising=False)
    monkeypatch.delenv("COLISEE_DEMO", raising=False)
    reg = Registry.from_env()
    url = asyncio.run(reg.locate_ollama())
    assert url == "http://host.docker.internal:11434"
    assert reg.get("ollama").base_url == url and seen[0] == "http://127.0.0.1:11434"


def test_explicit_ollama_host_is_not_overridden(monkeypatch):
    monkeypatch.setenv("OLLAMA_HOST", "10.1.2.3:11434")
    monkeypatch.delenv("COLISEE_BACKENDS", raising=False)
    monkeypatch.delenv("COLISEE_DEMO", raising=False)
    reg = Registry.from_env()

    def down(req):
        raise httpx.ConnectError("x")

    reg.connectors["ollama"] = OllamaConnector(
        "http://10.1.2.3:11434", transport=httpx.MockTransport(down)
    )
    assert asyncio.run(reg.locate_ollama()) == "http://10.1.2.3:11434"  # pas d'auto-détection
