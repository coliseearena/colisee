import asyncio
import json

import pytest
from fastapi.testclient import TestClient

from colisee_engine import fight as fight_mod
from colisee_engine.app import create_app
from colisee_engine.connectors import Chunk, ConnectorError, Done, Metrics, ModelInfo, Registry
from colisee_engine.db import DB
from colisee_engine.fight import Arena, FightSpec, compare, ollama_max_loaded, plan_mode
from colisee_engine.hardware import Sampler

GB = 1024**3
PROFILE = {"id": "machine-test", "dedicated_gpu": True, "cpu": "test"}


class FakeConn:
    """Moteur factice déterministe : la réponse dépend du modèle, du prompt et de la seed."""

    kind = "openai"
    base_url = "http://fake"

    def __init__(self, name="fake", delay=0.005, fail=(), slow=(), speeds=None):
        self.name, self.delay, self.fail, self.slow = name, delay, set(fail), set(slow)
        self.speeds = speeds or {}  # modèle → durée de génération annoncée (s)
        self.calls: list[str] = []
        self.active = 0
        self.max_active = 0

    async def ping(self):
        return True

    async def list_models(self):
        return [
            ModelInfo(self.name, n, size_bytes=50 * 1024**2) for n in ("a", "b", "c", "d", "big")
        ]

    async def stream(self, model, prompt, opts=None, system=None):
        self.calls.append(model)
        self.active += 1
        self.max_active = max(self.max_active, self.active)
        try:
            if model in self.fail:
                raise ConnectorError(f"{model} en panne")
            words = f"{model} répond à {prompt} seed={opts.seed}".split()
            for w in words:
                await asyncio.sleep(10 if model in self.slow else self.delay)
                yield Chunk(w + " ")
            gen = self.speeds.get(model, 1.0)
            metrics = Metrics(
                tokens=len(words), finish_reason="stop", gen_s=gen, tok_s=len(words) / gen
            )
            yield Done(metrics, "".join(w + " " for w in words))
        finally:
            self.active -= 1

    async def placement(self, model):
        return None

    async def aclose(self):
        pass


@pytest.fixture(autouse=True)
def _fake_machine(monkeypatch):
    monkeypatch.setattr(fight_mod, "machine_profile", lambda: dict(PROFILE))


def sampler():
    return Sampler(interval=0.01, gpu_reader=lambda: [])


def run(coro):
    return asyncio.run(asyncio.wait_for(coro, 10))


async def with_arena(fn, conn=None, db=None):
    conn = conn or FakeConn()
    arena = Arena(Registry([conn]), db or DB(":memory:"), sampler)
    await arena.start()
    try:
        return await fn(arena, conn)
    finally:
        await arena.stop()  # ne doit jamais bloquer (régression : le worker avalait l'annulation)


def spec(*models, **kw):
    return FightSpec(models=[f"fake/{m}" for m in models], prompt="P", **kw)


# --- Choix du mode -------------------------------------------------------------------------------


def test_plan_mode_rules():
    sizes = {"o/a": 2 * GB, "o/b": 3 * GB, "o/x": None}
    kinds = {"o": "ollama"}
    ok = plan_mode("auto", ["o/a", "o/b"], sizes, kinds, 20 * GB, 4)
    assert ok[0] == "parallele"
    assert plan_mode("auto", ["o/a", "o/b"], sizes, kinds, 5 * GB, 4)[0] == "relais"  # mémoire
    assert plan_mode("auto", ["o/a", "o/b"], sizes, kinds, 20 * GB, 1)[0] == "relais"  # limite
    assert plan_mode("auto", ["o/a", "o/x"], sizes, kinds, 20 * GB, 4)[0] == "relais"  # inconnue
    assert plan_mode("relais", ["o/a", "o/b"], sizes, kinds, 20 * GB, 4) == ("relais", "requested")
    cpu = plan_mode("auto", ["o/a", "o/b"], sizes, kinds, 20 * GB, 4, gpu_dedicated=False)
    assert cpu[0] == "relais" and "CPU only" in cpu[1]
    forced = plan_mode("parallele", ["o/a", "o/b"], sizes, kinds, 1 * GB, 1, gpu_dedicated=False)
    assert forced[0] == "parallele" and forced[1].startswith("forced")


def test_ollama_max_loaded(monkeypatch):
    class R:
        def __init__(self, out):
            self.returncode, self.stdout = 0, out

    monkeypatch.delenv("COLISEE_OLLAMA_MAX_LOADED", raising=False)
    monkeypatch.setattr(fight_mod.shutil, "which", lambda _: "/bin/systemctl")
    out = "Environment=OLLAMA_HOST=127.0.0.1:11434 OLLAMA_MAX_LOADED_MODELS=4 OLLAMA_VULKAN=0\n"
    assert ollama_max_loaded(lambda *a, **k: R(out)) == 4
    assert ollama_max_loaded(lambda *a, **k: R("Environment=OLLAMA_HOST=x\n")) == 3  # défaut
    assert ollama_max_loaded(lambda *a, **k: R("Environment=\n")) == 1  # inconnu
    monkeypatch.setenv("COLISEE_OLLAMA_MAX_LOADED", "2")
    assert ollama_max_loaded() == 2


def test_spec_validation():
    with pytest.raises(ValueError):
        spec("a").validate()
    with pytest.raises(ValueError):
        spec("a", "a").validate()
    with pytest.raises(ValueError):
        FightSpec(models=[f"fake/m{i}" for i in range(7)], prompt="P").validate()  # 6 max
    with pytest.raises(ValueError):
        spec("a", "b", mode="turbo").validate()
    o = spec("a", "b").options()
    assert (o.temperature, o.seed, o.max_tokens) == (0.0, 42, 512)  # mêmes valeurs pour tous


# --- Combats -------------------------------------------------------------------------------------


def test_parallel_fight_runs_all_at_once_and_is_reproducible():
    async def go(arena, conn):
        a = arena.submit(spec("a", "b", "c", "d"))
        b = arena.submit(spec("a", "b", "c", "d"))
        fa, fb = await arena.wait(a), await arena.wait(b)
        return fa, fb, conn.max_active

    fa, fb, max_active = run(with_arena(go))
    assert fa["status"] == fb["status"] == "termine" and fa["mode"] == "parallele"
    assert max_active == 4
    assert all(r["identical"] for r in compare(fa, fb))
    assert fa["machine_id"] == "machine-test"
    assert [e["slot"] for e in fa["entries"]] == list("ABCD")


def test_relay_fight_runs_one_by_one(monkeypatch):
    monkeypatch.setitem(PROFILE, "dedicated_gpu", False)

    async def go(arena, conn):
        f = await arena.wait(arena.submit(spec("a", "b", "c")))
        return f, conn.max_active, conn.calls

    f, max_active, calls = run(with_arena(go))
    assert f["mode"] == "relais" and "CPU only" in f["mode_reason"]
    assert max_active == 1 and calls == ["a", "b", "c"]


def test_different_seed_changes_answers():
    async def go(arena, conn):
        a = await arena.wait(arena.submit(spec("a", "b", seed=1)))
        b = await arena.wait(arena.submit(spec("a", "b", seed=2)))
        return compare(a, b)

    assert not any(r["identical"] for r in run(with_arena(go)))


def test_timeline_and_metrics_are_stored():
    db = DB(":memory:")

    async def go(arena, conn):
        return (await arena.wait(arena.submit(spec("a", "b")))) and arena.db.get_fight(
            arena.db.list_fights(1)[0]["id"], timeline=True
        )

    f = run(with_arena(go, db=db))
    e = f["entries"][0]
    assert e["metrics"]["tokens"] == len(e["timeline"]) and e["hardware"]["samples"] >= 1
    assert all(len(t) == 3 for t in e["timeline"])
    assert [t[0] for t in e["timeline"]] == sorted(t[0] for t in e["timeline"])


def test_one_failing_model_does_not_stop_the_others():
    async def go(arena, conn):
        return await arena.wait(arena.submit(spec("a", "big", "c")))

    f = run(with_arena(go, FakeConn(fail={"big"})))
    by = {e["model"]: e for e in f["entries"]}
    assert f["status"] == "erreur"
    assert by["fake/big"]["status"] == "erreur" and "en panne" in by["fake/big"]["error"]
    assert by["fake/a"]["status"] == by["fake/c"]["status"] == "termine"


def test_unknown_model_is_an_error():
    async def go(arena, conn):
        return await arena.wait(arena.submit(spec("a", "nope")))

    f = run(with_arena(go))
    assert f["status"] == "erreur" and "not found" in f["error"]


def test_queue_runs_fights_in_order():
    async def go(arena, conn):
        ids = [arena.submit(spec("a", "b")) for _ in range(3)]
        done = [await arena.wait(i) for i in ids]
        return [d["started_at"] for d in done], [d["finished_at"] for d in done]

    starts, ends = run(with_arena(go))
    assert starts[1] >= ends[0] and starts[2] >= ends[1]


def test_cancel_queued_and_running_then_resume_keeps_finished_entries(monkeypatch):
    monkeypatch.setitem(PROFILE, "dedicated_gpu", False)  # relais : A finit, B reste bloqué

    async def go(arena, conn):
        running = arena.submit(spec("a", "big"))
        queued = arena.submit(spec("c", "d"))
        while (arena.db.get_fight(running)["entries"][1]["status"]) != "en_cours":
            await asyncio.sleep(0.01)
        assert await arena.cancel(queued)
        assert await arena.cancel(running)
        f = arena.db.get_fight(running)
        assert f["status"] == "annule"
        assert [e["status"] for e in f["entries"]] == ["termine", "annule"]
        assert arena.db.get_fight(queued)["status"] == "annule"
        conn.slow.clear()
        calls_before = list(conn.calls)
        assert arena.resume(running)
        f = await arena.wait(running)
        return f, conn.calls[len(calls_before) :]

    f, new_calls = run(with_arena(go, FakeConn(slow={"big"})))
    assert f["status"] == "termine" and new_calls == ["big"]  # A n'est pas rejoué


def test_restart_marks_running_fights_interrupted_and_resume(tmp_path):
    path = tmp_path / "c.db"
    db = DB(path)
    fid = db.create_fight(
        "P", None, {"temperature": 0, "seed": 42, "max_tokens": 9}, ["fake/a", "fake/b"], "auto"
    )
    db.update_fight(fid, status="en_cours")
    db.update_entry(fid, "A", status="en_cours")
    db.close()

    async def go(arena, conn):
        assert arena.db.get_fight(fid)["status"] == "interrompu"
        assert arena.resume(fid)
        return await arena.wait(fid)

    f = run(with_arena(go, db=DB(path)))
    assert f["status"] == "termine"


def test_resume_refuses_finished_fight():
    async def go(arena, conn):
        fid = arena.submit(spec("a", "b"))
        await arena.wait(fid)
        return arena.resume(fid), await arena.cancel(fid)

    assert run(with_arena(go)) == (False, False)


def test_stop_during_running_fight_does_not_hang():
    async def go(arena, conn):
        arena.submit(spec("a", "big"))
        await asyncio.sleep(0.05)

    run(with_arena(go, FakeConn(slow={"big"})))  # wait_for(10 s) échoue si stop() bloque


# --- API -----------------------------------------------------------------------------------------


def events(text):
    out = []
    for block in text.strip().split("\n\n"):
        lines = dict(line.split(": ", 1) for line in block.splitlines())
        out.append((lines["event"], json.loads(lines["data"])))
    return out


def test_api_fight_lifecycle():
    reg = Registry([FakeConn()])
    with TestClient(create_app(registry=reg, db=DB(":memory:"), sampler_factory=sampler)) as c:
        assert c.post("/v1/fights", json={"models": ["fake/a"], "prompt": "P"}).status_code == 422
        assert c.post("/v1/fights", json={"models": ["x", "y"], "prompt": "P"}).status_code == 400
        fid = c.post("/v1/fights", json={"models": ["fake/a", "fake/b"], "prompt": "P"}).json()[
            "id"
        ]
        ev = events(c.get(f"/v1/fights/{fid}/events").text)
        names = [e[0] for e in ev]
        assert names[0] == "snapshot"
        if ev[0][1]["status"] != "termine":  # suivi en direct
            assert "token" in names and names[-1] == "fight.status"
            assert ev[-1][1]["status"] == "termine"
        f = c.get(f"/v1/fights/{fid}").json()
        assert f["status"] == "termine" and f["machine"]["id"] == "machine-test"
        assert "timeline" not in f["entries"][0]
        assert "timeline" in c.get(f"/v1/fights/{fid}?timeline=true").json()["entries"][0]
        fid2 = c.post("/v1/fights", json={"models": ["fake/a", "fake/b"], "prompt": "P"}).json()[
            "id"
        ]
        c.get(f"/v1/fights/{fid2}/events")
        assert c.get(f"/v1/fights/{fid}/compare/{fid2}").json()["identical"] is True
        assert c.post(f"/v1/fights/{fid}/resume").status_code == 409
        assert c.get("/v1/fights/inconnu").status_code == 404
        assert len(c.get("/v1/fights").json()) == 2


def test_six_models_and_sampling_options_reach_the_engine():
    seen = []

    class Spy(FakeConn):
        async def stream(self, model, prompt, opts=None, system=None):
            seen.append(opts)
            async for x in super().stream(model, prompt, opts, system):
                yield x

    async def go(arena, conn):
        fid = arena.submit(
            spec(
                "a",
                "b",
                "c",
                "d",
                "big",
                "x",
                top_k=20,
                top_p=0.9,
                repeat_penalty=1.1,
                num_ctx=8192,
            )
        )
        return await arena.wait(fid)

    conn = Spy()

    async def lm():
        return [ModelInfo("fake", n, size_bytes=1) for n in ("a", "b", "c", "d", "big", "x")]

    conn.list_models = lm
    f = run(with_arena(go, conn))
    assert [e["slot"] for e in f["entries"]] == list("ABCDEF") and f["status"] == "termine"
    assert all(
        o.top_k == 20 and o.top_p == 0.9 and o.repeat_penalty == 1.1 and o.num_ctx == 8192
        for o in seen
    )


def test_api_accepts_english_aliases_and_language_header():
    reg = Registry([FakeConn()])
    with TestClient(create_app(registry=reg, db=DB(":memory:"), sampler_factory=sampler)) as c:
        r = c.post(
            "/v1/fights",
            json={
                "models": ["fake/a", "fake/b"],
                "prompt": "P",
                "mode": "relay",
                "category": "summary",
            },
        )
        fid = r.json()["id"]
        c.get(f"/v1/fights/{fid}/events")
        f = c.get(f"/v1/fights/{fid}").json()
        assert f["mode_requested"] == "relais" and f["category"] == "resume"
        assert (
            c.post(f"/v1/fights/{fid}/vote", json={"outcome": "tie"}).json()["vote"]["outcome"]
            == "egalite"
        )
        assert "unknown fight" in c.get("/v1/fights/nope").json()["detail"]
        assert (
            "combat inconnu"
            in c.get("/v1/fights/nope", headers={"X-Colisee-Lang": "fr"}).json()["detail"]
        )
        assert (
            c.post("/v1/fights", json={"models": ["fake/a"] * 7, "prompt": "P"}).status_code == 422
        )
