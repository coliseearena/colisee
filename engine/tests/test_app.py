from fastapi.testclient import TestClient

from colisee_engine import __version__
from colisee_engine.app import create_app
from colisee_engine.cli import main


def test_healthz():
    client = TestClient(create_app())
    assert client.get("/healthz").json() == {"status": "ok"}


def test_version_endpoint():
    client = TestClient(create_app())
    assert client.get("/v1/version").json()["version"] == __version__


def test_serves_web_build(tmp_path):
    (tmp_path / "index.html").write_text("<h1>Colisée</h1>", encoding="utf-8")
    client = TestClient(create_app(tmp_path))
    assert "Colisée" in client.get("/").text


def test_cli_version(capsys):
    assert main(["version"]) == 0
    assert __version__ in capsys.readouterr().out
