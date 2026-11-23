import asyncio

import httpx
from fastapi.testclient import TestClient

from colisee_engine import hardware
from colisee_engine.app import create_app
from colisee_engine.cli import _hw_line
from colisee_engine.connectors import Chunk, Done, Metrics, OllamaConnector, Registry
from colisee_engine.hardware import (
    GpuReading,
    Sampler,
    amd_gpus,
    machine_profile,
    parse_nvidia,
    placement_from_ps,
    save_profile,
)
from colisee_engine.measure import measured_stream

GB = 1024**3


def fake_card(root, name, vram_total, vram_used, gtt_used, busy):
    dev = root / name / "device"
    dev.mkdir(parents=True)
    for k, v in {
        "mem_info_vram_total": vram_total,
        "mem_info_vram_used": vram_used,
        "mem_info_gtt_used": gtt_used,
        "gpu_busy_percent": busy,
        "device": "0x1681",
    }.items():
        (dev / k).write_text(f"{v}\n")
    (root / f"{name}-HDMI-A-1").mkdir()  # connecteur : à ignorer


def test_amd_sysfs_igpu_and_dgpu(tmp_path):
    fake_card(tmp_path, "card0", 512 * 1024**2, 16 * 1024**2, 14 * 1024**2, 3)
    fake_card(tmp_path, "card1", 16 * GB, 9 * GB, 0, 87)
    igpu, dgpu = amd_gpus(tmp_path)
    assert igpu.integrated and not dgpu.integrated
    assert dgpu.vram_used == 9 * GB and dgpu.util_pct == 87
    assert igpu.gtt_used == 14 * 1024**2


def test_no_gpu_at_all(tmp_path):
    assert amd_gpus(tmp_path) == []


def test_parse_nvidia():
    (g,) = parse_nvidia("NVIDIA GeForce RTX 3060, 12288, 7012, 95\n")
    assert g.vendor == "nvidia" and g.vram_total == 12288 * 1024**2 and g.util_pct == 95
    assert parse_nvidia("garbage\n") == []
    (na,) = parse_nvidia("Tesla, [N/A], 100, [N/A]")
    assert na.vram_total is None and na.util_pct is None


def test_placement_modes():
    ps = {
        "models": [
            {"name": "full", "size": 10, "size_vram": 10, "context_length": 4096},
            {"name": "half", "size": 10, "size_vram": 4},
            {"name": "cpu", "size": 10, "size_vram": 0},
        ]
    }
    assert placement_from_ps(ps, "full")["mode"] == "gpu"
    half = placement_from_ps(ps, "half")
    assert half["mode"] == "partiel" and half["spills_to_ram"] and half["gpu_share"] == 0.4
    assert placement_from_ps(ps, "cpu")["mode"] == "cpu"
    assert placement_from_ps(ps, "absent") is None


def test_machine_profile_works_and_saves(tmp_path, monkeypatch):
    monkeypatch.setattr(hardware, "read_gpus", lambda: [])
    prof = machine_profile()
    assert prof["ram_total"] > 0 and prof["cores_logical"] >= 1
    assert prof["dedicated_gpu"] is False and prof["vram_total"] == 0 and len(prof["id"]) == 12
    monkeypatch.setenv("COLISEE_DATA_DIR", str(tmp_path))
    assert save_profile(prof).read_text(encoding="utf-8").startswith("{")


def test_sampler_tracks_vram_peak():
    readings = iter([2, 2, 6, 9, 4] + [4] * 100)

    def gpu():
        return [GpuReading("dGPU", "nvidia", 12 * GB, next(readings) * GB, util_pct=50)]

    async def go():
        s = Sampler(interval=0.01, gpu_reader=gpu)
        async with s:
            await asyncio.sleep(0.1)
        return s.stats

    st = asyncio.run(go())
    assert st.samples >= 3 and st.gpu_present and st.gpu_dedicated
    assert st.vram_peak == 9 * GB and st.vram_delta_peak == 7 * GB
    assert st.cpu_avg_pct is not None and st.ram_used_peak > 0


class FakeConn:
    name = "fake"

    async def stream(self, model, prompt, opts=None, system=None):
        yield Chunk("a")
        await asyncio.sleep(0.03)
        yield Done(Metrics(tokens=1))

    async def placement(self, model):
        return {"mode": "partiel", "size": 10 * GB, "size_vram": 6 * GB}


def test_measured_stream_attaches_hardware():
    async def go():
        s = Sampler(interval=0.01, gpu_reader=lambda: [])
        return [x async for x in measured_stream(FakeConn(), "m", "p", sampler=s)]

    items = asyncio.run(go())
    assert isinstance(items[0], Chunk)
    hw = items[-1].hardware
    assert hw["placement"]["mode"] == "partiel" and hw["gpu_present"] is False
    assert "PARTIEL" in _hw_line(hw) and "pas de GPU" in _hw_line(hw)


def test_hw_line_igpu_only():
    line = _hw_line(
        {"gpu_present": True, "gpu_dedicated": False, "gtt_peak": GB, "placement": None}
    )
    assert "iGPU seul" in line


def test_api_machine_and_run_include_hardware():
    def h(req):
        if req.url.path == "/api/ps":
            return httpx.Response(200, json={"models": [{"name": "m", "size": 5, "size_vram": 0}]})
        return httpx.Response(200, text='{"message":{"content":"x"},"done":true,"eval_count":1}\n')

    reg = Registry([OllamaConnector("http://o", transport=httpx.MockTransport(h))])
    with TestClient(create_app(registry=reg)) as c:
        assert "cpu" in c.get("/v1/machine").json()
        r = c.post("/v1/run", json={"model": "ollama/m", "prompt": "p"})
    assert '"placement": {"mode": "cpu"' in r.text
