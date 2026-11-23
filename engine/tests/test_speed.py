import asyncio

from fastapi.testclient import TestClient

from colisee_engine.app import create_app
from colisee_engine.connectors import Registry
from colisee_engine.db import DB
from colisee_engine.speed import speed_verdict

from .test_fight import FakeConn, sampler


def entry(slot, model, gen, status="termine"):
    return {"slot": slot, "model": f"ollama/{model}", "status": status, "metrics": {"gen_s": gen}}


def test_fastest_wins_loading_excluded():
    f = {"entries": [entry("A", "lent", 9.0), entry("B", "vif", 1.6), entry("C", "moyen", 4.0)]}
    v = speed_verdict(f)
    assert v["outcome"] == "gagnant" and v["winner_slot"] == "B" and v["judge"] == "vitesse"
    assert v["scores"] == {"A": 9.0, "B": 1.6, "C": 4.0}
    assert "vif arrive en premier, en 1.6 s" in v["reason"]


def test_tie_failed_entries_and_too_few():
    assert (
        speed_verdict({"entries": [entry("A", "x", 2.0), entry("B", "y", 2.0)]})["outcome"]
        == "egalite"
    )
    f = {"entries": [entry("A", "x", 0.5, "erreur"), entry("B", "y", 3.0), entry("C", "z", 2.0)]}
    assert speed_verdict(f)["winner_slot"] == "C"  # un participant en erreur ne gagne pas
    assert (
        speed_verdict({"entries": [entry("A", "x", 1.0), entry("B", "y", 1.0, "erreur")]}) is None
    )


def wait_done(c, fid):
    c.get(f"/v1/fights/{fid}/events")
    for _ in range(100):
        f = c.get(f"/v1/fights/{fid}").json()
        if f["verdict"]:
            return f
        asyncio.run(asyncio.sleep(0.02))
    return f


def test_colisee_ranking_is_speed_and_votes_are_separate():
    conn = FakeConn(speeds={"a": 3.0, "b": 1.0, "c": 2.0})
    with TestClient(
        create_app(registry=Registry([conn]), db=DB(":memory:"), sampler_factory=sampler)
    ) as c:
        body = {"models": ["fake/a", "fake/b", "fake/c"], "prompt": "P", "category": "code"}
        fid = c.post("/v1/fights", json=body).json()["id"]
        f = wait_done(c, fid)
        assert f["verdict"]["winner_slot"] == "B" and f["verdict"]["judge"] == "vitesse"
        assert {r["slot"]: r["delta"] for r in f["verdict_reveal"]}["B"] == 32
        auto = c.get("/v1/elo?category=code").json()
        assert auto["source"] == "auto" and auto["ranking"][0]["model"] == "fake/b"
        assert auto["ranking"][0]["arrival_avg"] == 1.0 and auto["ranking"][0]["tok_s_avg"] > 0
        assert c.get("/v1/elo?category=code&source=votes").json()["ranking"] == []
        # « laisser Colisée choisir » : aucun vote perso compté
        r = c.post(f"/v1/fights/{fid}/vote", json={"outcome": "delegue"})
        assert r.status_code == 200 and r.json()["reveal"] == []
        assert c.get("/v1/duels").json() == []
        assert len(c.get("/v1/duels?source=auto").json()) == 1
        # mon vote peut contredire la vitesse
        c.post(f"/v1/fights/{fid}/vote", json={"outcome": "gagnant", "slot": "A"})
        assert c.get("/v1/elo?category=code&source=votes").json()["ranking"][0]["model"] == "fake/a"
        assert c.get("/v1/elo?source=nimporte").status_code == 400


def test_restart_computes_speed_verdicts_for_old_fights(tmp_path):
    path = tmp_path / "c.db"
    db = DB(path)
    fid = db.create_fight("P", None, {"seed": 1}, ["fake/a", "fake/b"], "auto")
    for slot, gen in (("A", 2.0), ("B", 5.0)):
        db.update_entry(fid, slot, status="termine", metrics={"gen_s": gen, "tok_s": 10})
    db.update_fight(fid, status="termine")
    db.set_verdict(fid, "termine", judge="ancien-juge-llm", outcome="gagnant", winner_slot="B")
    db.close()
    with TestClient(
        create_app(registry=Registry([FakeConn()]), db=DB(path), sampler_factory=sampler)
    ) as c:
        v = c.get(f"/v1/fights/{fid}").json()["verdict"]
    assert v["judge"] == "vitesse" and v["winner_slot"] == "A"  # l'ancien verdict est remplacé
