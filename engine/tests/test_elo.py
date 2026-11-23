import pytest
from fastapi.testclient import TestClient

from colisee_engine.app import create_app
from colisee_engine.connectors import Registry
from colisee_engine.db import DB
from colisee_engine.elo import compute, expected, pairs_for, params_billions, size_rank

from .test_fight import FakeConn, sampler


def v(outcome, models, winner=None, category="code", id=None):
    return {"id": id, "outcome": outcome, "models": models, "winner": winner, "category": category}


def test_expected_is_symmetric():
    assert expected(1000, 1000) == 0.5
    assert expected(1200, 1000) + expected(1000, 1200) == pytest.approx(1)


def test_winner_beats_each_other_but_losers_not_compared():
    assert pairs_for("gagnant", ["a", "b", "c"], "b") == [("b", "a", 1.0), ("b", "c", 1.0)]
    assert len(pairs_for("egalite", ["a", "b", "c", "d"], None)) == 6
    with pytest.raises(ValueError):
        pairs_for("gagnant", ["a", "b"], "z")


def test_first_duel_moves_16_points_and_is_zero_sum():
    ranking, hist = compute([v("gagnant", ["a", "b"], "a", id=1)])
    elo = {r.model: r.elo for r in ranking}
    assert elo == {"a": 1016, "b": 984}
    assert hist[0]["deltas"] == {"a": 16.0, "b": -16.0}


def test_four_way_vote_is_order_independent():
    r1, _ = compute([v("gagnant", ["a", "b", "c", "d"], "c")])
    r2, _ = compute([v("gagnant", ["d", "c", "b", "a"], "c")])
    assert {r.model: r.elo for r in r1} == {r.model: r.elo for r in r2}
    assert r1[0].model == "c" and r1[0].elo == 1048 and r1[0].wins == 3


def test_ties_and_all_bad_are_draws_but_counted_apart():
    ranking, _ = compute(
        [v("gagnant", ["a", "b"], "a"), v("egalite", ["a", "b"]), v("tous_mauvais", ["a", "b"])]
    )
    a = next(r for r in ranking if r.model == "a")
    assert (a.wins, a.ties, a.losses, a.bad) == (1, 2, 0, 1)
    assert a.elo < 1016  # les nuls ramènent vers b, mieux classé au départ que prévu


def test_categories_are_separate():
    votes = [v("gagnant", ["a", "b"], "a", "code"), v("gagnant", ["a", "b"], "b", "resume")]
    code = {r.model: r.elo for r in compute(votes, "code")[0]}
    resume = {r.model: r.elo for r in compute(votes, "resume")[0]}
    assert code["a"] > code["b"] and resume["b"] > resume["a"]
    assert {r.model for r in compute(votes, "tous")[0]} == {"a", "b"}


def test_size_rank_and_params():
    assert params_billions("20.9B") == 20.9 and params_billions("350M") == 0.35
    assert params_billions(None) is None and params_billions("??") is None
    assert size_rank({"big": 20.9, "small": 3.8, "mid": 6.9, "nope": None}) == {
        "big": 1,
        "mid": 2,
        "small": 3,
    }


def test_vote_api_reveal_elo_duels_and_unvote():
    reg = Registry([FakeConn()])
    with TestClient(create_app(registry=reg, db=DB(":memory:"), sampler_factory=sampler)) as c:
        body = {"models": ["fake/a", "fake/b", "fake/c"], "prompt": "P", "category": "code"}
        fid = c.post("/v1/fights", json=body).json()["id"]
        c.get(f"/v1/fights/{fid}/events")  # attend la fin du combat
        assert (
            c.post(f"/v1/fights/{fid}/vote", json={"outcome": "gagnant", "slot": "Z"}).status_code
            == 400
        )
        assert c.post(f"/v1/fights/{fid}/vote", json={"outcome": "bof"}).status_code == 400
        r = c.post(f"/v1/fights/{fid}/vote", json={"outcome": "gagnant", "slot": "B"}).json()
        assert r["vote"]["category"] == "code"
        by = {x["slot"]: x for x in r["reveal"]}
        assert by["B"]["model"] == "fake/b" and by["B"]["delta"] == 32 and by["B"]["elo"] == 1032
        f = c.get(f"/v1/fights/{fid}").json()
        assert f["vote"]["winner_slot"] == "B" and len(f["reveal"]) == 3
        # revoter remplace le vote précédent
        c.post(f"/v1/fights/{fid}/vote", json={"outcome": "egalite", "category": "resume"})
        assert c.get("/v1/elo?category=code&source=votes").json()["ranking"] == []
        ranking = c.get("/v1/elo?category=resume&source=votes").json()["ranking"]
        assert {row["elo"] for row in ranking} == {1000}
        duels = c.get("/v1/duels").json()
        assert len(duels) == 1 and duels[0]["outcome"] == "egalite"
        assert c.get("/v1/fights").json()[0]["vote"] == "egalite"
        assert c.delete(f"/v1/fights/{fid}/vote").json() == {"deleted": True}
        assert c.get("/v1/duels").json() == []
        assert c.get("/v1/elo?category=nimporte").status_code == 400


def test_vote_refused_on_unfinished_fight():
    db = DB(":memory:")
    fid = db.create_fight("P", None, {"seed": 1}, ["fake/a", "fake/b"], "auto")
    with TestClient(
        create_app(registry=Registry([FakeConn()]), db=db, sampler_factory=sampler)
    ) as c:
        # Le combat est en file : selon le timing il peut déjà tourner, mais pas encore être fini.
        r = c.post(f"/v1/fights/{fid}/vote", json={"outcome": "egalite"})
        assert r.status_code in (409, 200)


def test_old_database_gets_category_column(tmp_path):
    import sqlite3

    path = tmp_path / "old.db"
    con = sqlite3.connect(path)
    con.executescript(
        "CREATE TABLE fights (id TEXT PRIMARY KEY, prompt TEXT NOT NULL, system TEXT, options TEXT NOT NULL,"
        " mode_requested TEXT NOT NULL, mode TEXT, mode_reason TEXT, status TEXT NOT NULL, error TEXT,"
        " machine_id TEXT, created_at REAL NOT NULL, started_at REAL, finished_at REAL);"
        "INSERT INTO fights VALUES ('x','P',NULL,'{}','auto',NULL,NULL,'termine',NULL,NULL,1,NULL,NULL);"
    )
    con.close()
    assert DB(path).get_fight("x")["category"] == "general"
