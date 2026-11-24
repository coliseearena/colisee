import json

from fastapi.testclient import TestClient

from colisee_engine.app import create_app
from colisee_engine.community import (
    FORMAT,
    _ram_class,
    build_payload,
    create_community_app,
    hardware_class,
    leaderboard,
    render_page,
)
from colisee_engine.connectors import Registry
from colisee_engine.db import DB

from .test_fight import FakeConn, sampler

GB = 1024**3
MACHINE = {
    "id": "x",
    "cpu": "AMD Ryzen 7 6800H with Radeon Vega Mobile Gfx",
    "cores_logical": 16,
    "ram_total": int(30.6 * GB),
    "vram_total": 0,
    "dedicated_gpu": False,
    "gpus": [{"name": "AMD Radeon 680M", "integrated": True}],
    "os": "Linux 6.8.0-149-generic",
    "distro": "Ubuntu 24.04",
}


def db_with_results():
    db = DB(":memory:")
    fid = db.create_fight(
        "MON PROMPT SECRET", "système", {}, ["ollama/qwen", "ollama/mini"], "auto"
    )
    db.update_entry(
        fid,
        "A",
        status="termine",
        text="RÉPONSE PRIVÉE",
        metrics={"tok_s": 13.7, "gen_s": 2},
        hardware={"placement": {"size": 2.87 * GB}},
    )
    db.update_entry(fid, "B", status="termine", text="autre", metrics={"tok_s": 18.0, "gen_s": 1})
    db.update_fight(fid, status="termine", mode="relais")
    rid = db.create_pack_run("code-python", "Code", ["ollama/qwen", "ollama/mini"])
    pf = db.create_fight(
        "tâche", None, {}, ["ollama/qwen", "ollama/mini"], "auto", "code", rid, "e1"
    )
    db.update_entry(pf, "A", status="termine", score=1.0, metrics={"tok_s": 13, "gen_s": 2})
    db.update_entry(pf, "B", status="termine", score=0.5, metrics={"tok_s": 18, "gen_s": 1})
    db.update_fight(pf, status="termine", mode="relais")
    return db


def test_payload_is_anonymous(monkeypatch, tmp_path):
    p = build_payload(
        db_with_results(),
        MACHINE,
        [
            {
                "ref": "ollama/qwen",
                "name": "qwen",
                "parameter_size": "4.2B",
                "quantization": "Q4_K_M",
            }
        ],
    )
    text = json.dumps(p, ensure_ascii=False)
    for secret in ("SECRET", "PRIVÉE", "système", "6.8.0", "Ubuntu", "Radeon Vega", "680M"):
        assert secret not in text, secret
    assert p["format"] == FORMAT and len(p["installation"]) == 32
    assert p["machine"] == {
        "cpu": "AMD Ryzen 7 6800H",
        "coeurs": 16,
        "ram_go": 32,
        "gpus": [],
        "vram_go": 0,
        "gpu_dedie": False,
        "os": "Linux",
    }
    q = next(m for m in p["modeles"] if m["modele"] == "qwen")
    assert q["quant"] == "Q4_K_M" and q["taille_go"] == 2.87
    assert {"pack": "code-python", "modele": "mini", "score": 0.5, "epreuves": 1} in p["packs"]
    # l'identifiant d'installation est stable et aléatoire
    assert build_payload(db_with_results(), MACHINE, [])["installation"] == p["installation"]


def test_ram_class():
    assert (
        _ram_class(int(30.6 * GB)) == 32
        and _ram_class(int(7.6 * GB)) == 8
        and _ram_class(15 * GB) == 16
    )


def envoi(iid="a" * 32, gpu=None, tok=10.0, **kw):
    m = {
        "cpu": "X",
        "coeurs": 8,
        "ram_go": 32,
        "gpus": [gpu] if gpu else [],
        "vram_go": 24 if gpu else 0,
        "gpu_dedie": bool(gpu),
        "os": "Linux",
    }
    return {
        "format": FORMAT,
        "installation": iid,
        "version": "1.0.0",
        "machine": m,
        "modeles": [
            {
                "modele": "qwen3.5:4b",
                "moteur": "ollama",
                "quant": "Q4_K_M",
                "tok_s": tok,
                "passages": 3,
            }
        ],
        "packs": [{"pack": "code-python", "modele": "qwen3.5:4b", "score": 1.0, "epreuves": 6}],
        **kw,
    }


def test_collector_accepts_replaces_and_aggregates(tmp_path):
    c = TestClient(create_community_app(tmp_path / "c.db"))
    assert c.post("/api/v1/resultats", json=envoi(tok=10)).status_code == 200
    assert c.post("/api/v1/resultats", json=envoi(tok=12)).status_code == 200  # remplace
    assert c.post("/api/v1/resultats", json=envoi("b" * 32, tok=20)).status_code == 200
    assert (
        c.post(
            "/api/v1/resultats", json=envoi("c" * 32, gpu="NVIDIA RTX 3090", tok=150)
        ).status_code
        == 200
    )
    b = c.get("/api/v1/classement").json()
    assert b["envois"] == 3
    cpu = next(x for x in b["classes"] if x["classe"].startswith("CPU"))
    assert cpu["machines"] == 2 and cpu["modeles"][0]["tok_s"] == 16.0  # médiane de 12 et 20
    assert any(x["classe"] == "NVIDIA RTX 3090 · 24 Go VRAM" for x in b["classes"])
    page = c.get("/leaderboard").text
    assert "Classement communautaire" in page and "RTX 3090" in page and "qwen3.5:4b" in page


def test_collector_rejects_bad_input(tmp_path):
    c = TestClient(create_community_app(tmp_path / "c.db"))
    assert c.post("/api/v1/resultats", json={**envoi(), "format": "autre"}).status_code == 422
    assert (
        c.post("/api/v1/resultats", json={**envoi(), "installation": "pas-hexa"}).status_code == 422
    )
    bad = envoi()
    bad["modeles"][0]["modele"] = "<script>alert(1)</script>"
    assert c.post("/api/v1/resultats", json=bad).status_code == 422
    big = envoi()
    big["modeles"] = big["modeles"] * 101
    assert c.post("/api/v1/resultats", json=big).status_code in (413, 422)


def test_rate_limit(tmp_path, monkeypatch):
    monkeypatch.setenv("COLISEE_COMMUNITY_RATE", "2")
    c = TestClient(create_community_app(tmp_path / "c.db"))
    codes = [c.post("/api/v1/resultats", json=envoi(f"{i:x}" * 32)).status_code for i in range(3)]
    assert codes == [200, 200, 429]


def test_page_escapes_html():
    board = leaderboard(
        [{**envoi(), "machine": {**envoi()["machine"], "gpu_dedie": True, "gpus": ["<b>GPU</b>"]}}]
    )
    assert "&lt;b&gt;GPU&lt;/b&gt;" in render_page(board)
    assert hardware_class({"gpu_dedie": False, "ram_go": 8}) == "CPU seul · 8 Go RAM"


def test_send_requires_explicit_consent():
    with TestClient(
        create_app(registry=Registry([FakeConn()]), db=DB(":memory:"), sampler_factory=sampler)
    ) as c:
        assert c.get("/v1/communaute/apercu").json()["payload"]["format"] == FORMAT
        assert c.post("/v1/communaute/envoyer", json={}).status_code == 400
        assert c.post("/v1/communaute/envoyer", json={"accord": "oui"}).status_code == 400
        assert (
            c.post("/v1/communaute/envoyer", json={"accord": True}).status_code == 409
        )  # rien à envoyer
