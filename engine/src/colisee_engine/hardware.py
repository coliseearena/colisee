"""Capteurs matériel : profil de la machine et échantillonnage pendant un passage.

Fonctionne sans GPU dédié. Sources, par ordre de préférence :
- NVIDIA : `nvidia-smi` (mémoire et charge par GPU) ;
- AMD : sysfs du pilote amdgpu (`mem_info_vram_used`, `mem_info_gtt_used`, `gpu_busy_percent`),
  sans rocm-smi. Sur un iGPU (680M…), la « VRAM » réservée est petite
  et le GTT est pris sur la RAM ;
- CPU et RAM : psutil, plus la mémoire (RSS) des processus des moteurs (ollama, llama-server…).
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import os
import platform
import shutil
import subprocess
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

import psutil

DRM = Path(os.environ.get("COLISEE_DRM_ROOT", "/sys/class/drm"))
ENGINE_PROCS = ("llama-server", "ollama", "ollama_llama_server", "lms", "llama-cli", "vllm")
GB = 1024**3


# --- GPU -------------------------------------------------------------------------------------


@dataclass
class GpuReading:
    name: str
    vendor: str  # nvidia | amd
    vram_total: int | None = None
    vram_used: int | None = None
    gtt_used: int | None = None  # AMD : mémoire GPU prise sur la RAM système
    util_pct: float | None = None
    integrated: bool = False


def _read_int(p: Path) -> int | None:
    try:
        return int(p.read_text().strip())
    except (OSError, ValueError):
        return None


def amd_gpus(root: Path = DRM) -> list[GpuReading]:
    out = []
    for card in sorted(root.glob("card[0-9]*")):
        dev = card / "device"
        if "-" in card.name or not (dev / "mem_info_vram_total").exists():
            continue
        total = _read_int(dev / "mem_info_vram_total")
        out.append(
            GpuReading(
                name=_amd_name(dev),
                vendor="amd",
                vram_total=total,
                vram_used=_read_int(dev / "mem_info_vram_used"),
                gtt_used=_read_int(dev / "mem_info_gtt_used"),
                util_pct=_read_int(dev / "gpu_busy_percent"),
                # Un iGPU n'a que quelques centaines de Mo réservés (UMA).
                integrated=bool(total is not None and total <= 2 * GB),
            )
        )
    return out


def _amd_name(dev: Path) -> str:
    try:
        pid = (dev / "device").read_text().strip()
    except OSError:
        pid = "?"
    return f"AMD GPU {pid}"


def nvidia_gpus(run=subprocess.run) -> list[GpuReading]:
    if not shutil.which("nvidia-smi"):
        return []
    try:
        r = run(
            [
                "nvidia-smi",
                "--query-gpu=name,memory.total,memory.used,utilization.gpu",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=3,
        )
    except (OSError, subprocess.TimeoutExpired):
        return []
    if r.returncode != 0:
        return []
    return parse_nvidia(r.stdout)


def parse_nvidia(text: str) -> list[GpuReading]:
    out = []
    for line in text.strip().splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 4:
            continue
        name, total, used, util = parts[:4]

        def num(s: str) -> float | None:
            try:
                return float(s)
            except ValueError:
                return None

        mib = 1024**2
        out.append(
            GpuReading(
                name=name,
                vendor="nvidia",
                vram_total=int(num(total) * mib) if num(total) is not None else None,
                vram_used=int(num(used) * mib) if num(used) is not None else None,
                util_pct=num(util),
            )
        )
    return out


def read_gpus() -> list[GpuReading]:
    return nvidia_gpus() + amd_gpus()


# --- Profil machine ---------------------------------------------------------------------------


def _cpu_model() -> str:
    try:
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.startswith("model name"):
                return line.split(":", 1)[1].strip()
    except OSError:
        pass
    return platform.processor() or platform.machine()


def _gpu_marketing_names() -> list[str]:
    """Noms lisibles via lspci quand il existe (« Radeon 680M »)."""
    if not shutil.which("lspci"):
        return []
    try:
        r = subprocess.run(["lspci"], capture_output=True, text=True, timeout=3)
    except (OSError, subprocess.TimeoutExpired):
        return []
    return [
        line.split(": ", 1)[1]
        for line in r.stdout.splitlines()
        if any(k in line for k in ("VGA compatible", "3D controller", "Display controller"))
    ]


def machine_profile() -> dict:
    vm = psutil.virtual_memory()
    gpus = read_gpus()
    names = _gpu_marketing_names()
    gpu_list = []
    for i, g in enumerate(gpus):
        d = {
            "name": g.name,
            "vendor": g.vendor,
            "vram_total": g.vram_total,
            "integrated": g.integrated,
        }
        if g.vendor == "amd" and names:
            amd = [n for n in names if "AMD" in n or "ATI" in n]
            if amd:
                d["name"] = amd[min(i, len(amd) - 1)]
        gpu_list.append(d)
    dedicated = [g for g in gpu_list if not g["integrated"]]
    profile = {
        "cpu": _cpu_model(),
        "cores_physical": psutil.cpu_count(logical=False),
        "cores_logical": psutil.cpu_count(logical=True),
        "ram_total": vm.total,
        "swap_total": psutil.swap_memory().total,
        "os": f"{platform.system()} {platform.release()}",
        "distro": _distro(),
        "gpus": gpu_list,
        "dedicated_gpu": bool(dedicated),
        "vram_total": sum(g["vram_total"] or 0 for g in dedicated),
    }
    key = json.dumps(
        [profile["cpu"], profile["ram_total"] // GB, [g["name"] for g in gpu_list]]
    ).encode()
    profile["id"] = hashlib.sha256(key).hexdigest()[:12]
    return profile


def _distro() -> str | None:
    try:
        for line in Path("/etc/os-release").read_text().splitlines():
            if line.startswith("PRETTY_NAME="):
                return line.split("=", 1)[1].strip('"')
    except OSError:
        pass
    return None


def data_dir() -> Path:
    base = os.environ.get("COLISEE_DATA_DIR") or Path.home() / ".local/share/colisee"
    return Path(base)


def db_path() -> Path:
    return Path(os.environ.get("COLISEE_DB") or data_dir() / "colisee.db")


def save_profile(profile: dict | None = None) -> Path:
    profile = profile or machine_profile()
    path = data_dir() / "machine.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(profile, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


# --- Échantillonnage pendant un passage -------------------------------------------------------


def engine_rss() -> int:
    """Mémoire résidente totale des processus de moteurs (modèle chargé compris)."""
    total = 0
    for p in psutil.process_iter(["name"]):
        try:
            if (p.info["name"] or "") in ENGINE_PROCS:
                total += p.memory_info().rss
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return total


@dataclass
class HardwareStats:
    samples: int = 0
    duration_s: float = 0.0
    cpu_avg_pct: float | None = None
    cpu_peak_pct: float | None = None
    ram_used_peak: int | None = None  # RAM système utilisée, au pic
    ram_delta_peak: int | None = None  # pic − valeur au départ
    swap_delta_peak: int | None = None
    engine_rss_peak: int | None = None  # mémoire des processus du moteur, au pic
    vram_peak: int | None = None  # GPU dédiés (ou VRAM réservée de l'iGPU)
    vram_delta_peak: int | None = None
    gtt_peak: int | None = None  # AMD : mémoire GPU prise sur la RAM
    gpu_util_peak: float | None = None
    gpu_present: bool = False
    gpu_dedicated: bool = False  # False = iGPU seul : pas de VRAM à proprement parler
    # Placement annoncé par le moteur (Ollama /api/ps) : où vit le modèle.
    placement: dict | None = None

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Sampler:
    """`async with Sampler() as s:` … échantillonne en tâche de fond ; `s.stats` à la sortie."""

    interval: float = 0.25
    gpu_reader: object = field(default=read_gpus)
    stats: HardwareStats = field(default_factory=HardwareStats)
    _task: asyncio.Task | None = None
    _cpu: list[float] = field(default_factory=list)

    def _sample(self, base: dict) -> None:
        s = self.stats
        vm, sw = psutil.virtual_memory(), psutil.swap_memory()
        cpu = psutil.cpu_percent(interval=None)
        self._cpu.append(cpu)
        s.cpu_peak_pct = max(s.cpu_peak_pct or 0, cpu)
        s.ram_used_peak = max(s.ram_used_peak or 0, vm.used)
        s.ram_delta_peak = max(s.ram_delta_peak or 0, vm.used - base["ram"])
        s.swap_delta_peak = max(s.swap_delta_peak or 0, sw.used - base["swap"])
        s.engine_rss_peak = max(s.engine_rss_peak or 0, engine_rss())
        gpus = self.gpu_reader()
        if gpus:
            s.gpu_present = True
            s.gpu_dedicated = s.gpu_dedicated or any(not g.integrated for g in gpus)
            vram = sum(g.vram_used or 0 for g in gpus)
            gtt = sum(g.gtt_used or 0 for g in gpus)
            util = max((g.util_pct or 0) for g in gpus)
            s.vram_peak = max(s.vram_peak or 0, vram)
            s.vram_delta_peak = max(s.vram_delta_peak or 0, vram - base["vram"])
            s.gtt_peak = (
                max(s.gtt_peak or 0, gtt)
                if any(g.gtt_used is not None for g in gpus)
                else s.gtt_peak
            )
            s.gpu_util_peak = max(s.gpu_util_peak or 0, util)
        s.samples += 1

    async def _loop(self, base: dict) -> None:
        while True:
            await asyncio.to_thread(self._sample, base)
            await asyncio.sleep(self.interval)

    async def __aenter__(self) -> Sampler:
        psutil.cpu_percent(interval=None)  # amorce : la 1re mesure de psutil vaut 0
        gpus = self.gpu_reader()
        base = {
            "ram": psutil.virtual_memory().used,
            "swap": psutil.swap_memory().used,
            "vram": sum(g.vram_used or 0 for g in gpus),
        }
        self._t0 = time.perf_counter()
        self._task = asyncio.create_task(self._loop(base))
        self._base = base
        return self

    async def __aexit__(self, *exc) -> None:
        if self._task:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
        await asyncio.to_thread(self._sample, self._base)  # une dernière mesure, en fin de passage
        self.stats.duration_s = time.perf_counter() - self._t0
        if self._cpu:
            self.stats.cpu_avg_pct = sum(self._cpu) / len(self._cpu)


def placement_from_ps(ps: dict, model: str) -> dict | None:
    """Ollama /api/ps → où vit le modèle : `gpu`, `partiel` (déborde en RAM) ou `cpu`."""
    for m in ps.get("models", []):
        if m.get("name") == model or m.get("model") == model:
            size, vram = m.get("size") or 0, m.get("size_vram") or 0
            if size and vram >= size:
                mode = "gpu"
            elif vram > 0:
                mode = "partiel"
            else:
                mode = "cpu"
            return {
                "mode": mode,
                "size": size,
                "size_vram": vram,
                "gpu_share": round(vram / size, 3) if size else None,
                "spills_to_ram": mode == "partiel",
                "context_length": m.get("context_length"),
            }
    return None
