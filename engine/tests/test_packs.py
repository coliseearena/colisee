import asyncio

import pytest
from fastapi.testclient import TestClient

from colisee_engine.app import create_app
from colisee_engine.cli import main
from colisee_engine.connectors import Chunk, Done, Metrics, ModelInfo, Registry
from colisee_engine.db import DB
from colisee_engine.graders import extract_code, extract_json, grade, run_python_tests
from colisee_engine.packs import PackError, load_all, validate
from colisee_engine.speed import speed_verdict

from .test_fight import sampler


@pytest.fixture(autouse=True)
def _local_sandbox(monkeypatch):
    monkeypatch.setenv("COLISEE_SANDBOX", "local")  # pas de Docker en CI


# --- extraction et juges ---------------------------------------------------------------------


def test_extract_code_and_json():
    assert extract_code("Voici :\n```python\nx = 1\n```\nfin") == "x = 1\n"
    assert extract_code("x = 2") == "x = 2"
    assert extract_json('Résultat :\n```json\n{"a": 1}\n```') == {"a": 1}
    assert extract_json('blabla {"a": [1, 2]} blabla') == {"a": [1, 2]}
    with pytest.raises(ValueError):
        extract_json("pas de json")


def test_tests_grader_partial_score_and_errors():
    spec = {"type": "tests", "tests": "assert f(1) == 2\nassert f(2) == 4\nassert f(3) == 7"}
    g = grade("```python\ndef f(x):\n    return 2 * x\n```", spec)
    assert g["score"] == pytest.approx(2 / 3) and g["sandbox"] == "local"
    assert not g["details"][2]["ok"] and "AssertionError" in g["details"][2]["info"]
    assert grade("```python\ndef f(:\n```", spec)["score"] == 0  # syntaxe invalide
    assert grade("du texte sans code", spec)["score"] == 0


def test_local_sandbox_times_out():
    res = run_python_tests("while True: pass", ["assert True"], mode="local")
    assert "timed out" in res["error"]


def test_json_grader():
    spec = {
        "type": "json",
        "schema": {
            "type": "object",
            "required": ["a", "b"],
            "properties": {"a": {"type": "number"}},
        },
        "attendu": {"a": 3, "b.0": "Oui"},
    }
    assert grade('{"a": 3, "b": ["oui "]}', spec)["score"] == 1  # chaînes normalisées
    g = grade('{"a": "3", "b": ["non"]}', spec)
    assert g["score"] == 0.25  # JSON ok, schéma ko, a ko (type), b ko
    assert grade("rien", spec)["score"] == 0


def test_criteria_grader():
    spec = {
        "type": "criteres",
        "criteres": [
            {"exact": ["nous irons"]},
            {"mots_max": 3},
            {"langue": "fr"},
        ],
    }
    assert grade("Nous irons.", spec)["score"] == 1
    assert grade("We will go", spec)["score"] == pytest.approx(1 / 3)
    g = grade(
        "Le chat dort sur le canapé",
        {
            "type": "criteres",
            "criteres": [{"contient": ["chat", "dort"]}, {"absent": "cat"}, {"regex": "canap[ée]"}],
        },
    )
    assert g["score"] == 1


# --- packs -----------------------------------------------------------------------------------


def test_repo_packs_load_and_references_score_100(monkeypatch):
    packs, errors = load_all()
    assert errors == [] and {
        "code-python",
        "extraction-json",
        "francais",
        "resume",
        "outils",
    } <= set(packs)
    for p in packs.values():
        for e in p["epreuves"]:
            if e.get("juge") and e.get("reference"):
                assert grade(e["reference"], e["juge"])["score"] == 1, (p["pack"], e["id"])


@pytest.mark.parametrize(
    "bad, msg",
    [
        ({}, "pack"),
        ({"pack": "x", "epreuves": []}, "tasks"),
        ({"pack": "x", "categorie": "cuisine", "epreuves": [{"prompt": "p"}]}, "category"),
        ({"pack": "x", "epreuves": [{"prompt": "p", "juge": {"type": "llm"}}]}, "grader.type"),
        (
            {"pack": "x", "epreuves": [{"id": "a", "prompt": "p"}, {"id": "a", "prompt": "q"}]},
            "duplicate",
        ),
        ({"pack": "x", "epreuves": [{"prompt": "p", "juge": {"type": "tests"}}]}, "tests"),
    ],
)
def test_validation_errors(bad, msg):
    with pytest.raises(PackError, match=msg):
        validate(bad, "t")


def test_user_pack_dir_and_cli_check(tmp_path, monkeypatch, capsys):
    d = tmp_path / "mes-packs"
    d.mkdir()
    (d / "a.yaml").write_text(
        "pack: perso\nepreuves:\n  - prompt: Dis oui\n    juge: {type: criteres, criteres: [{exact: oui}]}\n    reference: oui\n",
        encoding="utf-8",
    )
    (d / "casse.yaml").write_text("pack: [\n", encoding="utf-8")
    monkeypatch.setenv("COLISEE_PACKS_DIR", str(d))
    packs, errors = load_all()
    assert "perso" in packs and any("casse.yaml" in e for e in errors)
    assert main(["pack", "check", str(d / "a.yaml")]) == 0
    assert "✓ perso" in capsys.readouterr().out
    (d / "b.yaml").write_text(
        "pack: faux\nepreuves:\n  - prompt: Dis oui\n    juge: {type: criteres, criteres: [{exact: oui}]}\n    reference: non\n",
        encoding="utf-8",
    )
    assert main(["pack", "check", str(d / "b.yaml")]) == 1


# --- verdict score puis vitesse ---------------------------------------------------------------


def e(slot, gen, score):
    return {
        "slot": slot,
        "model": f"o/{slot.lower()}",
        "status": "termine",
        "metrics": {"gen_s": gen},
        "score": score,
    }


def test_score_beats_speed_and_speed_breaks_ties():
    v = speed_verdict({"entries": [e("A", 1.0, 0.5), e("B", 9.0, 1.0)]})
    assert v["winner_slot"] == "B" and v["judge"] == "score+vitesse" and v["points"]["A"] == 0.5
    v = speed_verdict({"entries": [e("A", 3.0, 1.0), e("B", 2.0, 1.0)]})
    assert v["winner_slot"] == "B" and "tie broken" in v["reason"]
    assert (
        speed_verdict({"entries": [e("A", 1.0, 0.0), e("B", 2.0, 0.0)]})["outcome"]
        == "tous_mauvais"
    )


# --- série complète ---------------------------------------------------------------------------


class ScriptConn:
    """Moteur factice : réponses écrites à l'avance par modèle et par épreuve (mot-clé du prompt)."""

    kind = "openai"
    base_url = "http://script"
    name = "s"

    def __init__(self, answers, speeds):
        self.answers, self.speeds = answers, speeds

    async def ping(self):
        return True

    async def list_models(self):
        return [ModelInfo("s", m, size_bytes=10**6) for m in self.answers]

    async def stream(self, model, prompt, opts=None, system=None):
        text = next((a for k, a in self.answers[model].items() if k in prompt), "je ne sais pas")
        yield Chunk(text)
        await asyncio.sleep(0.001)
        yield Done(Metrics(tokens=5, gen_s=self.speeds[model], tok_s=5 / self.speeds[model]), text)

    async def placement(self, model):
        return None

    async def aclose(self):
        pass


PACK = """pack: mini
titre: Mini
categorie: code
epreuves:
  - id: double
    prompt: Écris double(x)
    juge: {type: tests, tests: "assert double(2) == 4\\nassert double(0) == 0"}
  - id: oui
    prompt: Réponds oui
    juge: {type: criteres, criteres: [{exact: oui}]}
  - id: libre
    prompt: Raconte
"""


def test_pack_run_scores_each_model(tmp_path, monkeypatch):
    d = tmp_path / "p"
    d.mkdir()
    (d / "mini.yaml").write_text(PACK, encoding="utf-8")
    monkeypatch.setenv("COLISEE_PACKS_DIR", str(d))
    conn = ScriptConn(
        answers={
            "bon": {
                "double": "```python\ndef double(x):\n    return 2 * x\n```",
                "oui": "Oui.",
                "Raconte": "Il était une fois",
            },
            "rapide": {
                "double": "```python\ndef double(x):\n    return x + 2\n```",
                "oui": "non",
                "Raconte": "Fin",
            },
        },
        speeds={"bon": 3.0, "rapide": 1.0},
    )
    with TestClient(
        create_app(registry=Registry([conn]), db=DB(":memory:"), sampler_factory=sampler)
    ) as c:
        assert any(p["id"] == "mini" for p in c.get("/v1/packs").json()["packs"])
        assert (
            c.post("/v1/packs/inconnu/run", json={"models": ["s/bon", "s/rapide"]}).status_code
            == 404
        )
        rid = c.post("/v1/packs/mini/run", json={"models": ["s/bon", "s/rapide"]}).json()["id"]
        for _ in range(300):
            rep = c.get(f"/v1/pack-runs/{rid}").json()
            if rep["status"] == "termine" and all(
                r["winner"] or r["juge"] is None for r in rep["epreuves"]
            ):
                break
            asyncio.run(asyncio.sleep(0.05))
        assert rep["total"] == 3 and rep["done"] == 3
        top = rep["ranking"][0]
        assert (
            top["model"] == "s/bon"
            and top["score"] == 1.0
            and top["perfect"] == 2
            and top["graded"] == 2
        )
        assert (
            rep["ranking"][1]["score"] == 0.25
        )  # double(2) == 4 réussi par hasard, double(0) raté
        by = {r["epreuve"]: r for r in rep["epreuves"]}
        assert by["double"]["winner"] == "s/bon"  # le score passe avant la vitesse
        assert (
            by["libre"]["juge"] is None and by["libre"]["winner"] == "s/rapide"
        )  # sans juge : vitesse
        assert by["double"]["cells"]["s/rapide"]["details"][1]["ok"] is False
        assert c.get("/v1/pack-runs").json()[0]["id"] == rid
        auto = c.get("/v1/elo?category=code").json()["ranking"]
        assert auto[0]["model"] == "s/bon"


def test_english_pack_format_is_accepted():
    p = validate(
        {
            "pack": "en",
            "title": "English",
            "category": "summary",
            "tasks": [
                {
                    "prompt": "Say yes",
                    "grader": {
                        "type": "criteria",
                        "criteria": [
                            {"exact": "yes"},
                            {"max_words": 2},
                            {"language": "en"},
                            {"contains": "yes"},
                        ],
                    },
                },
                {"prompt": "JSON", "grader": {"type": "json", "expected": {"a": 1}}},
            ],
        },
        "t",
    )
    assert p["titre"] == "English" and p["categorie"] == "resume" and len(p["epreuves"]) == 2
    j = p["epreuves"][0]["juge"]
    assert (
        j["type"] == "criteres"
        and j["criteres"][1] == {"mots_max": 2}
        and j["criteres"][2] == {"langue": "en"}
    )
    assert grade("yes", j)["score"] == pytest.approx(3 / 4)  # « yes » seul : langue indéterminée
    assert p["epreuves"][1]["juge"]["attendu"] == {"a": 1}
