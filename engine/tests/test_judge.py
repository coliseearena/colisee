import asyncio
import json
import re

import pytest
from fastapi.testclient import TestClient

from colisee_engine.app import create_app
from colisee_engine.connectors import Done, Metrics, ModelInfo, Registry
from colisee_engine.db import DB
from colisee_engine.judge import (
    build_prompt,
    decide,
    judge_fight,
    judge_order,
    name_answers,
    parse_scores,
)

from .test_fight import FakeConn, sampler


class FakeJudge:
    """Juge factice : met 9 à la réponse qui commence par `fav`, 4 aux autres."""

    kind = "ollama"
    base_url = "http://juge"
    name = "juge"

    def __init__(self, fav="b", raw=None):
        self.fav, self.raw, self.prompts, self.opts = fav, raw, [], []

    async def ping(self):
        return True

    async def list_models(self):
        return [ModelInfo("juge", "sage", size_bytes=10**12)]

    async def stream(self, model, prompt, opts=None, system=None):
        self.prompts.append(prompt)
        self.opts.append(opts)
        blocks = re.findall(r"### Réponse (\d+)\n(.*?)(?=\n\n### |\n\nNote chaque)", prompt, re.S)
        scores = {n: (9 if txt.startswith(self.fav) else 4) for n, txt in blocks}
        yield Done(Metrics(), self.raw or json.dumps({"scores": scores, "raison": "parce que"}))

    async def placement(self, model):
        return None

    async def aclose(self):
        pass


def fight(*models, texts=None):
    texts = texts or {}
    return {
        "id": "f1",
        "prompt": "Dis bonjour",
        "entries": [
            {
                "slot": "ABCD"[i],
                "model": f"fake/{m}",
                "status": "termine",
                "text": texts.get(m, f"{m} répond"),
            }
            for i, m in enumerate(models)
        ],
    }


def test_prompt_hides_names_and_reasoning():
    p = build_prompt("Tâche", ["réponse x", ""])
    assert "### Réponse 1\nréponse x" in p and "(aucune réponse)" in p
    assert '"1": note, "2": note' in p


def test_judge_order_is_stable_and_shuffled_per_fight():
    a = judge_order("abc", list("ABCD"))
    assert a == judge_order("abc", list("ABCD")) and sorted(a) == list("ABCD")
    assert any(judge_order(f"id{i}", list("ABCD")) != list("ABCD") for i in range(5))


def test_parse_scores_tolerates_noise_and_clamps():
    scores, why = parse_scores('voici : {"scores": {"1": 12, "2": "7"}, "raison": "ok"} fin', 2)
    assert scores == [10.0, 7.0] and why == "ok"
    with pytest.raises(ValueError):
        parse_scores('{"scores": {"1": 5}}', 2)


def test_decide():
    assert decide({"A": 8, "B": 5}) == ("gagnant", "A")
    assert decide({"A": 8, "B": 8, "C": 2}) == ("egalite", None)
    assert decide({"A": 3, "B": 1}) == ("tous_mauvais", None)


def test_judge_fight_maps_shuffled_answers_back_to_slots():
    judge = FakeJudge(fav="c")
    reg = Registry([FakeConn(), judge])
    v = asyncio.run(judge_fight(reg, fight("a", "b", "c", "d"), "juge/sage"))
    assert v["outcome"] == "gagnant" and v["winner_slot"] == "C"
    assert v["scores"] == {"A": 4, "B": 4, "C": 9, "D": 4} and v["conflict"] is False
    assert judge.opts[0].json and judge.opts[0].keep_alive == "1m" and judge.opts[0].think is False
    assert "fake/" not in judge.prompts[0]  # aucun nom de modèle dans le prompt du juge


def test_default_judge_is_biggest_model_and_conflict_flag():
    reg = Registry([FakeConn(), FakeJudge()])
    v = asyncio.run(judge_fight(reg, fight("a", "b")))
    assert v["judge"] == "juge/sage"
    f = fight("a", "b")
    f["entries"][0]["model"] = "juge/sage"  # le juge est aussi combattant
    assert asyncio.run(judge_fight(reg, f))["conflict"] is True


def test_arena_auto_judges_after_fight_and_auto_ranking(monkeypatch):
    monkeypatch.setenv("COLISEE_AUTO_JUDGE", "1")
    monkeypatch.setenv("COLISEE_JUDGE", "juge/sage")
    reg = Registry([FakeConn(), FakeJudge(fav="b")])
    with TestClient(create_app(registry=reg, db=DB(":memory:"), sampler_factory=sampler)) as c:
        body = {"models": ["fake/a", "fake/b", "fake/c"], "prompt": "P", "category": "code"}
        fid = c.post("/v1/fights", json=body).json()["id"]
        c.get(f"/v1/fights/{fid}/events")
        for _ in range(100):
            f = c.get(f"/v1/fights/{fid}").json()
            if f["verdict"] and f["verdict"]["status"] == "termine":
                break
            asyncio.run(asyncio.sleep(0.02))
        assert f["verdict"]["winner_slot"] == "B" and f["verdict"]["reason"] == "parce que"
        assert {r["slot"]: r["delta"] for r in f["verdict_reveal"]}["B"] == 32
        auto = c.get("/v1/elo?category=code").json()
        assert auto["source"] == "auto" and auto["ranking"][0]["model"] == "fake/b"
        assert c.get("/v1/elo?category=code&source=votes").json()["ranking"] == []
        assert len(c.get("/v1/duels?source=auto").json()) == 1
        # « laisser Colisée choisir » : pas de vote perso compté
        r = c.post(f"/v1/fights/{fid}/vote", json={"outcome": "delegue"})
        assert r.status_code == 200 and r.json()["reveal"] == []
        assert c.get(f"/v1/fights/{fid}").json()["vote"]["outcome"] == "delegue"
        assert c.get("/v1/duels").json() == []
        assert c.post(f"/v1/fights/{fid}/judge").status_code == 202
        assert c.get("/v1/elo?source=nimporte").status_code == 400


def test_judge_error_is_recorded_not_fatal(monkeypatch):
    monkeypatch.setenv("COLISEE_AUTO_JUDGE", "1")
    monkeypatch.setenv("COLISEE_JUDGE", "juge/sage")
    reg = Registry([FakeConn(), FakeJudge(raw="pas du json")])
    with TestClient(create_app(registry=reg, db=DB(":memory:"), sampler_factory=sampler)) as c:
        fid = c.post("/v1/fights", json={"models": ["fake/a", "fake/b"], "prompt": "P"}).json()[
            "id"
        ]
        c.get(f"/v1/fights/{fid}/events")
        for _ in range(100):
            f = c.get(f"/v1/fights/{fid}").json()
            if f["verdict"] and f["verdict"]["status"] == "erreur":
                break
            asyncio.run(asyncio.sleep(0.02))
        assert f["status"] == "termine" and f["verdict"]["status"] == "erreur"


def test_reason_uses_model_names_not_judge_numbers():
    order, names = ["C", "A", "B"], {"A": "qwen", "B": "mini", "C": "granite"}
    assert name_answers("La réponse 1 gagne.", order, names) == "La réponse de granite gagne."
    assert (
        name_answers("Les réponses 2 et 3 incluent du texte, réponse 1 parfaite.", order, names)
        == "Les réponses de qwen et mini incluent du texte, réponse de granite parfaite."
    )
