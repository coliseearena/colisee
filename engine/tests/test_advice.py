import pytest
from fastapi.testclient import TestClient

from colisee_engine import advice
from colisee_engine.advice import (
    active_params,
    advise,
    bytes_per_token_gb,
    calibrate_bandwidth,
    estimate_size_gb,
    export_results,
    fit,
    gpu_compare,
    gpu_verdict,
    import_results,
    machines_compare,
    quant_bits,
)
from colisee_engine.app import create_app
from colisee_engine.connectors import Registry
from colisee_engine.db import DB

from .test_fight import FakeConn, sampler

GB = 1024**3
CPU = {
    "id": "cpu",
    "cpu": "Ryzen",
    "ram_total": 32 * GB,
    "dedicated_gpu": False,
    "vram_total": 0,
    "gpus": [],
}


def test_size_estimates_match_measured_models_on_samson():
    # Mesures Ollama sur Samson : qwen3.5:4b 2,87 Go ; ministral-3:3b 2,36 Go (± 15 %).
    assert estimate_size_gb(4.2, "Q4_K_M") == pytest.approx(2.87, rel=0.15)
    assert estimate_size_gb(3.8, "Q4_K_M") == pytest.approx(2.36, rel=0.15)
    assert (
        quant_bits("Q4_K - Medium") == 4.85
        and quant_bits("Q8_0") == 8.5
        and quant_bits(None) == 4.85
    )


def test_moe_active_params_and_bytes_per_token():
    assert active_params("qwen3:30b-a3b", 30.5) == 3.0
    assert active_params("granite4:7b-a1b-h", 6.9) == 1.0
    assert active_params("gpt-oss:20b", 20.9) == 3.6
    assert active_params("qwen3.5:4b", 4.2) == 4.2
    assert bytes_per_token_gb(10, 10, 10) == 10  # dense : tout le modèle par token
    assert bytes_per_token_gb(10, 30, 3) == pytest.approx(10 * 3 / 30 * 1.8)


def test_bandwidth_calibration_on_samson_measurements():
    # qwen 13,7 tok/s × 2,87 Go ; ministral 18,4 × 2,36 → ~40 Go/s (mesuré : 40,7)
    bw = calibrate_bandwidth([(13.7, 2.87), (18.4, 2.36)])
    assert 38 < bw < 44
    assert calibrate_bandwidth([]) is None


def test_fit_cpu_and_gpu():
    assert fit(3, CPU, 20)["mode"] == "cpu" and fit(3, CPU, 20)["fits"]
    assert not fit(30, CPU, 20)["fits"]
    gpu = {**CPU, "dedicated_gpu": True, "vram_total": 12 * GB}
    assert fit(8, gpu, 20)["mode"] == "gpu" and fit(16, gpu, 20)["mode"] == "partiel"


class FakeDB:
    """advise() sans combats : tout est estimé."""

    def __init__(self):
        self.db = DB(":memory:")

    def __getattr__(self, k):
        return getattr(self.db, k)


def test_advise_without_measurements_uses_estimates_and_suggests_fitting_models():
    installed = [
        {
            "ref": "o/qwen3.5:4b",
            "name": "qwen3.5:4b",
            "parameter_size": "4.2B",
            "quantization": "Q4_K_M",
        }
    ]
    a = advise(DB(":memory:"), CPU, installed, 8 * GB)
    assert a["bandwidth_gbs"] is None and a["models"][0]["size_source"] == "estimated"
    assert all(s["size_gb"] <= 8 * 0.8 for s in a["suggestions"])  # tient dans 80 % de la RAM libre
    assert all(v["keep"] is None for v in a["verdicts"])


def test_gpu_compare_unlocks_bigger_models_and_verdict():
    models = [{"ref": "o/m:4b", "size_gb": 2.9, "params_b": 4.2, "tok_s": 13.7}]
    gpus = gpu_compare(models, 40.0)
    g24 = next(g for g in gpus if g["vram_go"] == 24)
    assert g24["biggest"] == "qwen3:30b-a3b" and g24["median_speedup"] > 10
    g12 = next(g for g in gpus if g["id"] == "rtx-3060-12")
    assert not any(m["fits"] for m in g12["models"] if m["ref"] == "gemma3:27b")
    tiers = gpu_verdict(gpus)
    assert [t["vram_go"] for t in tiers] == [12, 16, 24, 32]
    assert tiers[2]["gpu"] == "NVIDIA RTX 4090"  # le plus véloce des 24 Go


def test_verdicts_from_packs_and_fast_alternative():
    db = DB(":memory:")
    for model, score, tok in (
        ("o/lent", 1.0, 10.0),
        ("o/vif", 0.95, 30.0),
        ("o/faible", 0.5, 50.0),
    ):
        fid = db.create_fight("P", None, {}, [model, "o/x"], "auto", "code")
        db.update_entry(fid, "A", status="termine", score=score, metrics={"tok_s": tok, "gen_s": 1})
        db.update_fight(fid, status="termine", mode="relais")
    installed = [
        {"ref": f"o/{n}", "name": n, "parameter_size": "4B", "quantization": "Q4_K_M"}
        for n in ("lent", "vif", "faible")
    ]
    a = advise(db, CPU, installed, 16 * GB)
    code = next(v for v in a["verdicts"] if v["usage"] == "code")
    assert code["keep"] == "o/lent" and code["source"] == "packs"
    assert code["fast"]["model"] == "o/vif" and code["fast"]["speedup"] == 3.0
    assert a["bandwidth_gbs"] is not None


def test_export_import_and_machine_compare(tmp_path):
    a, b = DB(":memory:"), DB(":memory:")
    for db, mid, tok in ((a, "samson", 13.7), (b, "moses", 4.1)):
        db.upsert_machine({"id": mid, "cpu": mid})
        fid = db.create_fight("P", None, {"seed": 1}, ["o/qwen", "o/x"], "auto")
        db.update_entry(fid, "A", status="termine", metrics={"tok_s": tok})
        db.update_fight(fid, status="termine", mode="relais", machine_id=mid)
    data = export_results(b)
    assert import_results(a, data) == {"machines": 1, "fights": 1}
    assert import_results(a, data) == {"machines": 0, "fights": 0}  # pas de doublon
    cmp = machines_compare(a)
    assert {m["id"] for m in cmp["machines"]} == {"samson", "moses"}
    assert cmp["models"][0] == {"model": "o/qwen", "tok_s": {"samson": 13.7, "moses": 4.1}}
    with pytest.raises(ValueError):
        import_results(a, {"format": "autre"})


def test_api_conseil_and_gpu(monkeypatch):
    monkeypatch.setattr(advice, "CATALOGUE", advice.CATALOGUE[:3])
    with TestClient(
        create_app(registry=Registry([FakeConn()]), db=DB(":memory:"), sampler_factory=sampler)
    ) as c:
        d = c.get("/v1/conseil").json()
        assert {"verdicts", "models", "suggestions", "machine", "bandwidth_gbs"} <= d.keys()
        g = c.get("/v1/conseil/gpu").json()
        assert len(g["gpus"]) == 7 and g["verdict"]
        assert c.get("/v1/machines").json()["machines"] == []
        exp = c.get("/v1/export").json()
        assert exp["format"] == "colisee-export/1"
        assert c.post("/v1/import", json={"format": "x"}).status_code == 400
