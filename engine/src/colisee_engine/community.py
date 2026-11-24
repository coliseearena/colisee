"""Classement communautaire : envoi anonyme des résultats (accord explicite) et collecteur public.

Ce qui part, et rien d'autre (voir `build_payload`, affiché en entier avant tout envoi) :
- un identifiant d'installation tiré au hasard (pas dérivé de la machine), pour remplacer ton
  envoi précédent au lieu de compter double ;
- la machine en grandes lignes : modèle de CPU, nombre de cœurs, RAM arrondie, GPU, VRAM, OS ;
- par modèle : nom, quantization, taille, débit médian mesuré (combats en relais), nombre de passages ;
- par pack : score moyen de chaque modèle.
Jamais : prompts, réponses, votes, noms d'hôte, chemins, adresse IP (le collecteur ne la stocke pas).
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import statistics
import threading
import time
import uuid
from collections import defaultdict, deque
from html import escape
from pathlib import Path

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from colisee_engine import __version__
from colisee_engine.elo import params_billions
from colisee_engine.hardware import data_dir

FORMAT = "colisee-communaute/1"
DEFAULT_URL = "https://colisee.guardianiq.cloud"
GB = 1024**3


# --- côté client ------------------------------------------------------------------------------


def installation_id() -> str:
    path = data_dir() / "installation_id"
    if path.exists():
        return path.read_text().strip()
    path.parent.mkdir(parents=True, exist_ok=True)
    iid = uuid.uuid4().hex
    path.write_text(iid)
    return iid


def _ram_class(total_bytes: int) -> int:
    """RAM arrondie à la classe commerciale la plus proche (8, 16, 32, 64… Go)."""
    gb = total_bytes / GB
    classes = [4, 8, 12, 16, 24, 32, 48, 64, 96, 128, 192, 256, 512]
    return min(classes, key=lambda c: abs(c - gb))


def build_payload(db, machine: dict, installed: list[dict]) -> dict:
    from colisee_engine.advice import measured_models

    info = {m["ref"]: m for m in installed}
    models = []
    for ref, mm in measured_models(db).items():
        if not mm["tok_s"]:
            continue
        i = info.get(ref, {})
        models.append(
            {
                "modele": ref.split("/", 1)[-1],
                "moteur": ref.split("/", 1)[0][:20],
                "params_b": params_billions(i.get("parameter_size")),
                "quant": i.get("quantization"),
                "taille_go": mm["size_gb"],
                "tok_s": mm["tok_s"],
                "passages": mm["runs"],
            }
        )
    packs = []
    for r in db._x(
        "SELECT r.pack, e.model, AVG(e.score) AS score, COUNT(*) AS n FROM entries e"
        " JOIN fights f ON f.id=e.fight_id JOIN pack_runs r ON r.id=f.pack_run_id"
        " WHERE e.score IS NOT NULL GROUP BY r.pack, e.model"
    ).fetchall():
        packs.append(
            {
                "pack": r["pack"],
                "modele": r["model"].split("/", 1)[-1],
                "score": round(r["score"], 3),
                "epreuves": r["n"],
            }
        )
    dedicated = [g for g in machine.get("gpus", []) if not g.get("integrated")]
    return {
        "format": FORMAT,
        "installation": installation_id(),
        "version": __version__,
        "machine": {
            "cpu": re.sub(r"\s+with .*$", "", machine.get("cpu") or "?"),
            "coeurs": machine.get("cores_logical"),
            "ram_go": _ram_class(machine.get("ram_total") or 0),
            "gpus": [g["name"] for g in dedicated],
            "vram_go": round((machine.get("vram_total") or 0) / GB),
            "gpu_dedie": bool(machine.get("dedicated_gpu")),
            "os": (machine.get("os") or "?").split()[0],
        },
        "modeles": sorted(models, key=lambda m: m["modele"]),
        "packs": sorted(packs, key=lambda p: (p["pack"], p["modele"])),
    }


def send(payload: dict, url: str | None = None) -> dict:
    url = (url or os.environ.get("COLISEE_COMMUNITY_URL") or DEFAULT_URL).rstrip("/")
    r = httpx.post(f"{url}/api/v1/resultats", json=payload, timeout=15)
    if r.status_code >= 400:
        raise RuntimeError(f"{r.status_code} : {r.text[:200]}")
    (data_dir() / "dernier_envoi.json").write_text(
        json.dumps({"date": time.time(), "url": url}), encoding="utf-8"
    )
    return r.json()


# --- côté collecteur --------------------------------------------------------------------------


class Machine(BaseModel):
    cpu: str = Field(max_length=120)
    coeurs: int | None = Field(default=None, ge=1, le=1024)
    ram_go: int = Field(ge=1, le=4096)
    gpus: list[str] = Field(default_factory=list, max_length=8)
    vram_go: int = Field(default=0, ge=0, le=2048)
    gpu_dedie: bool = False
    os: str = Field(max_length=20)


class Modele(BaseModel):
    modele: str = Field(max_length=100, pattern=r"^[\w.:/\-+]+$")
    moteur: str = Field(max_length=20)
    params_b: float | None = Field(default=None, ge=0, le=5000)
    quant: str | None = Field(default=None, max_length=30)
    taille_go: float | None = Field(default=None, ge=0, le=2048)
    tok_s: float = Field(gt=0, le=100000)
    passages: int = Field(ge=1, le=1_000_000)


class Pack(BaseModel):
    pack: str = Field(max_length=60, pattern=r"^[\w\-]+$")
    modele: str = Field(max_length=100)
    score: float = Field(ge=0, le=1)
    epreuves: int = Field(ge=1, le=100000)


class Envoi(BaseModel):
    format: str
    installation: str = Field(pattern=r"^[0-9a-f]{32}$")
    version: str = Field(max_length=20)
    machine: Machine
    modeles: list[Modele] = Field(max_length=100)
    packs: list[Pack] = Field(default_factory=list, max_length=500)


def hardware_class(m: dict) -> str:
    if m.get("gpu_dedie") and m.get("gpus"):
        return f"{m['gpus'][0]} · {m.get('vram_go', '?')} Go VRAM"
    return f"CPU seul · {m.get('ram_go', '?')} Go RAM"


class CommunityDB:
    def __init__(self, path: str | Path) -> None:
        self._c = sqlite3.connect(str(path), check_same_thread=False, isolation_level=None)
        self._c.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        with self._lock:
            self._c.execute("PRAGMA journal_mode=WAL")
            self._c.execute(
                "CREATE TABLE IF NOT EXISTS envois (installation TEXT PRIMARY KEY,"
                " recu REAL NOT NULL, version TEXT, payload TEXT NOT NULL)"
            )

    def upsert(self, e: Envoi) -> None:
        with self._lock:
            self._c.execute(
                "INSERT INTO envois(installation, recu, version, payload) VALUES (?,?,?,?)"
                " ON CONFLICT(installation) DO UPDATE SET recu=excluded.recu,"
                " version=excluded.version, payload=excluded.payload",
                (e.installation, time.time(), e.version, e.model_dump_json()),
            )

    def all(self) -> list[dict]:
        with self._lock:
            rows = self._c.execute("SELECT payload FROM envois").fetchall()
        return [json.loads(r["payload"]) for r in rows]


def leaderboard(envois: list[dict]) -> dict:
    """Par classe matérielle : débit médian de chaque modèle (+ score moyen aux packs)."""
    tok: dict[tuple[str, str, str], list[float]] = defaultdict(list)
    machines: dict[str, set] = defaultdict(set)
    scores: dict[tuple[str, str], list[float]] = defaultdict(list)
    for e in envois:
        cls = hardware_class(e["machine"])
        machines[cls].add(e["installation"])
        for m in e["modeles"]:
            tok[(cls, m["modele"], m.get("quant") or "?")].append(m["tok_s"])
        for p in e.get("packs", []):
            scores[(p["modele"], p["pack"])].append(p["score"])
    classes: dict[str, list[dict]] = defaultdict(list)
    for (cls, model, quant), v in tok.items():
        classes[cls].append(
            {
                "modele": model,
                "quant": quant,
                "tok_s": round(statistics.median(v), 1),
                "machines": len(v),
            }
        )
    pack_avg = {k: round(sum(v) / len(v), 3) for k, v in scores.items()}
    return {
        "envois": len(envois),
        "classes": [
            {
                "classe": cls,
                "machines": len(machines[cls]),
                "modeles": sorted(rows, key=lambda r: -r["tok_s"]),
            }
            for cls, rows in sorted(classes.items(), key=lambda kv: -len(machines[kv[0]]))
        ],
        "packs": [
            {"modele": m, "pack": p, "score": s, "machines": len(scores[(m, p)])}
            for (m, p), s in sorted(pack_avg.items(), key=lambda kv: (kv[0][1], -kv[1]))
        ],
    }


PAGE = """<!doctype html><html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Colisée — classement communautaire des modèles locaux</title>
<meta name="description" content="Débit réel des modèles locaux (Ollama, llama.cpp, LM Studio) par carte graphique et par quantité de RAM, mesuré par la communauté Colisée.">
<style>
:root{{--fond:#15100c;--carte:#1d1611;--encre:#f0e7dd;--sourd:#ab9c8e;--ligne:#3a2f26;--brique:#ef7a4c;--or:#d8b55a}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--fond);color:var(--encre);font:16px/1.55 system-ui,-apple-system,"Segoe UI",sans-serif}}
main{{max-width:1000px;margin:0 auto;padding:32px 20px 64px;display:flex;flex-direction:column;gap:28px}}
h1{{font-size:42px;font-weight:900;margin:0;letter-spacing:-.01em}}h1 small{{display:block;font-size:18px;color:var(--brique);font-weight:600}}
h2{{font-size:20px;margin:0 0 8px}}.sourd{{color:var(--sourd)}}code{{font-family:ui-monospace,Menlo,monospace;font-size:14px}}
table{{width:100%;border-collapse:separate;border-spacing:0 4px}}th{{text-align:left;font:500 11px ui-monospace,monospace;letter-spacing:.08em;text-transform:uppercase;color:var(--sourd);padding:0 12px}}
td{{background:var(--carte);padding:10px 12px}}td:first-child{{border-radius:6px 0 0 6px}}td:last-child{{border-radius:0 6px 6px 0}}
.num{{text-align:right;font-family:ui-monospace,monospace}}.or{{color:var(--or);font-weight:700}}
section{{display:flex;flex-direction:column;gap:6px}}.vide{{background:var(--carte);border:1px dashed var(--ligne);border-radius:8px;padding:20px}}
footer{{color:var(--sourd);font-size:14px;border-top:1px solid var(--ligne);padding-top:16px}}
</style></head><body><main>
<header><p><a href="/" style="color:var(--brique)">← Colisée</a></p><h1>Colisée<small>Classement communautaire des modèles locaux</small></h1>
<p class="sourd">Débit réel mesuré sur les machines de la communauté, par carte graphique et par quantité de RAM.
{envois} envoi(s). Mesures en relais (un modèle à la fois), température 0.</p></header>
{corps}
<footer>Données envoyées volontairement et anonymement depuis Colisée : machine en grandes lignes et
mesures, jamais les prompts, les réponses ni l'adresse IP. <a href="/api/v1/classement" style="color:var(--brique)">JSON</a>.</footer>
</main></body></html>"""


def render_page(board: dict) -> str:
    if not board["classes"]:
        corps = (
            '<p class="vide">Pas encore de résultats. Dans Colisée : page <b>Conseil</b> →'
            " <b>Partager anonymement mes résultats</b>.</p>"
        )
    else:
        parts = []
        for c in board["classes"]:
            rows = "".join(
                f"<tr><td>{escape(r['modele'])}</td><td class='sourd'>{escape(r['quant'])}</td>"
                f"<td class='num or'>{r['tok_s']}</td><td class='num'>{r['machines']}</td></tr>"
                for r in c["modeles"]
            )
            parts.append(
                f"<section><h2>{escape(c['classe'])} <span class='sourd'>· {c['machines']} machine(s)</span></h2>"
                "<table><thead><tr><th>Modèle</th><th>Quantization</th><th class='num'>tok/s médian</th>"
                f"<th class='num'>Mesures</th></tr></thead><tbody>{rows}</tbody></table></section>"
            )
        if board["packs"]:
            rows = "".join(
                f"<tr><td>{escape(p['pack'])}</td><td>{escape(p['modele'])}</td>"
                f"<td class='num or'>{round(p['score'] * 100)} %</td><td class='num'>{p['machines']}</td></tr>"
                for p in board["packs"]
            )
            parts.append(
                "<section><h2>Scores aux packs d'épreuves</h2><table><thead><tr><th>Pack</th><th>Modèle</th>"
                f"<th class='num'>Score moyen</th><th class='num'>Machines</th></tr></thead><tbody>{rows}</tbody></table></section>"
            )
        corps = "".join(parts)
    return PAGE.format(envois=board["envois"], corps=corps)


class RateLimit:
    """N envois par heure et par adresse, en mémoire seulement (l'adresse n'est jamais écrite)."""

    def __init__(self, per_hour: int = 10) -> None:
        self.per_hour, self.hits = per_hour, defaultdict(deque)

    def allow(self, key: str) -> bool:
        now, q = time.time(), self.hits[key]
        while q and now - q[0] > 3600:
            q.popleft()
        if len(q) >= self.per_hour:
            return False
        q.append(now)
        return True


def create_community_app(db_path: str | Path) -> FastAPI:
    app = FastAPI(title="Colisée — communauté", version=__version__, docs_url=None, redoc_url=None)
    store = CommunityDB(db_path)
    limit = RateLimit(int(os.environ.get("COLISEE_COMMUNITY_RATE", "10")))

    @app.get("/healthz")
    def healthz() -> dict:
        return {"status": "ok"}

    @app.post("/api/v1/resultats")
    async def receive(request: Request) -> dict:
        if int(request.headers.get("content-length") or 0) > 64 * 1024:
            raise HTTPException(413, "envoi trop gros")
        ip = (request.headers.get("x-forwarded-for") or request.client.host or "?").split(",")[0]
        if not limit.allow(ip.strip()):
            raise HTTPException(429, "trop d'envois, réessaie dans une heure")
        body = await request.body()
        if len(body) > 64 * 1024:
            raise HTTPException(413, "envoi trop gros")
        try:
            e = Envoi.model_validate_json(body)
        except ValueError as err:
            raise HTTPException(422, f"envoi invalide : {str(err)[:300]}") from None
        if e.format != FORMAT:
            raise HTTPException(422, "format inconnu")
        store.upsert(e)
        return {"ok": True, "message": "merci ! ton envoi remplace le précédent s'il y en avait un"}

    @app.get("/api/v1/classement")
    def board() -> dict:
        return leaderboard(store.all())

    @app.get("/leaderboard", response_class=HTMLResponse)
    def page() -> str:
        return render_page(leaderboard(store.all()))

    from colisee_engine.app import site_dir

    site = site_dir()
    if site:  # page d'accueil du domaine : la documentation
        from fastapi.staticfiles import StaticFiles

        app.mount("/", StaticFiles(directory=site, html=True), name="site")
    else:

        @app.get("/", response_class=HTMLResponse)
        def home() -> str:
            return render_page(leaderboard(store.all()))

    return app
