"""API HTTP de Colisée. Sert aussi l'interface web construite (web/dist) si elle est présente."""

from __future__ import annotations

import json
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from colisee_engine import __version__
from colisee_engine.advice import (
    advise,
    export_results,
    gpu_compare,
    gpu_verdict,
    import_results,
    machines_compare,
)
from colisee_engine.connectors import Chunk, ConnectorError, Done, GenOptions, Registry
from colisee_engine.db import DB
from colisee_engine.elo import (
    CATEGORIES,
    CATEGORY_LABELS,
    OUTCOMES,
    compute,
    params_billions,
    size_rank,
)
from colisee_engine.fight import Arena, FightSpec, compare
from colisee_engine.hardware import db_path, machine_profile
from colisee_engine.measure import measured_stream
from colisee_engine.packs import PackError, load_all, summary, validate


class RunRequest(BaseModel):
    model: str = Field(description="`moteur/modèle`, ex. `ollama/qwen3.5:4b`")
    prompt: str
    system: str | None = None
    temperature: float | None = None
    seed: int | None = None
    max_tokens: int | None = Field(default=None, gt=0)


def sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


class FightRequest(BaseModel):
    models: list[str] = Field(min_length=2, max_length=4)
    prompt: str
    system: str | None = None
    temperature: float | None = None
    seed: int | None = None
    max_tokens: int | None = Field(default=None, gt=0)
    mode: str = "auto"
    think: bool | None = None
    category: str = "general"


class PackRunRequest(BaseModel):
    models: list[str] = Field(min_length=2, max_length=4)
    mode: str = "auto"


def pack_run_report(db: DB, rid: str) -> dict | None:
    """État d'une série et score par modèle (moyenne des épreuves jugées, puis vitesse)."""
    run = db.get_pack_run(rid)
    if run is None:
        return None
    fights = db.pack_run_fights(rid)
    per: dict[str, dict] = {
        m: {
            "model": m,
            "points": 0.0,
            "graded": 0,
            "perfect": 0,
            "wins": 0,
            "tok_s": [],
            "arrival": [],
        }
        for m in run["models"]
    }
    rows = []
    for f in fights:
        verdict = db.get_verdict(f["id"])
        winner = None
        if verdict and verdict.get("winner_slot"):
            winner = next(e["model"] for e in f["entries"] if e["slot"] == verdict["winner_slot"])
        cells = {}
        for e in f["entries"]:
            p = per[e["model"]]
            m = e.get("metrics") or {}
            if e["status"] == "termine":
                if m.get("tok_s") is not None:
                    p["tok_s"].append(m["tok_s"])
                p["arrival"].append(m.get("gen_s") or 0.0)
            if e.get("score") is not None:
                p["points"] += e["score"]
                p["graded"] += 1
                p["perfect"] += e["score"] == 1
            if e["model"] == winner:
                p["wins"] += 1
            cells[e["model"]] = {
                "status": e["status"],
                "score": e.get("score"),
                "details": (e.get("score_detail") or {}).get("details", []),
            }
        rows.append(
            {
                "fight_id": f["id"],
                "epreuve": f.get("epreuve"),
                "prompt": f["prompt"],
                "status": f["status"],
                "juge": (f.get("juge") or {}).get("type"),
                "winner": winner,
                "cells": cells,
            }
        )
    ranking = []
    for p in per.values():
        avg = lambda xs: round(sum(xs) / len(xs), 2) if xs else None  # noqa: E731
        ranking.append(
            {
                "model": p["model"],
                "score": round(p["points"] / p["graded"], 3) if p["graded"] else None,
                "points": round(p["points"], 2),
                "graded": p["graded"],
                "perfect": p["perfect"],
                "wins": p["wins"],
                "tok_s_avg": round(avg(p["tok_s"]), 1) if p["tok_s"] else None,
                "arrival_avg": avg(p["arrival"]),
            }
        )
    ranking.sort(key=lambda r: (-(r["score"] or 0), r["arrival_avg"] or 1e9))
    done = sum(f["status"] in ("termine", "erreur", "annule", "interrompu") for f in fights)
    mid = next((f["machine_id"] for f in fights if f.get("machine_id")), None)
    machine = (db.get_machine(mid) or {}).get("profile") if mid else None
    return {
        **run,
        "machine": machine,
        "total": len(fights),
        "done": done,
        "status": "termine" if fights and done == len(fights) else "en_cours",
        "ranking": ranking,
        "epreuves": rows,
    }


class VoteRequest(BaseModel):
    outcome: str = Field(description="gagnant | egalite | tous_mauvais | delegue")
    slot: str | None = Field(default=None, description="lettre du gagnant si outcome=gagnant")
    category: str | None = None


def _reveal(db: DB, fid: str, category: str, done: dict[str, str], source: str = "votes") -> dict:
    """Noms des modèles + points ELO échangés lors de ce vote (ou de ce verdict du juge)."""
    votes = db.votes(source)
    ranking, history = compute(votes, category)
    own = db.get_verdict(fid) if source == "auto" else db.get_vote(fid)
    vote_id = own["id"] if own else None
    deltas = next((h["deltas"] for h in history if h["vote_id"] == vote_id), {})
    elo_of = {r.model: round(r.elo) for r in ranking}
    return {
        "vote": db.get_vote(fid),
        "reveal": [
            {"slot": s, "model": m, "delta": deltas.get(m, 0), "elo": elo_of.get(m)}
            for s, m in sorted(done.items())
        ],
    }


def create_app(
    static_dir: Path | None = None,
    registry: Registry | None = None,
    db: DB | None = None,
    sampler_factory=None,
) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.registry = registry or Registry.from_env()
        await app.state.registry.locate_ollama()
        if db is not None:
            app.state.db = db
        elif os.environ.get("COLISEE_DEMO") == "1":
            from colisee_engine.demo import demo_db

            app.state.db = demo_db()
        else:
            app.state.db = DB(db_path())
        app.state.arena = Arena(app.state.registry, app.state.db, sampler_factory)
        await app.state.arena.start()
        yield
        await app.state.arena.stop()
        await app.state.registry.aclose()

    app = FastAPI(title="Colisée", version=__version__, lifespan=lifespan)

    @app.get("/healthz")
    def healthz() -> dict:
        return {"status": "ok"}

    @app.get("/v1/version")
    def version() -> dict:
        return {
            "name": "colisee",
            "version": __version__,
            "link": os.environ.get("COLISEE_LINK", ""),  # lien du projet sur les cartes
            "demo": os.environ.get("COLISEE_DEMO") == "1",
        }

    @app.get("/v1/machine")
    def machine() -> dict:
        """Profil de la machine : CPU, RAM, GPU, OS."""
        return machine_profile()

    @app.get("/v1/models")
    async def models(request: Request) -> dict:
        """Moteurs configurés (en ligne ou non) et tous les modèles installés."""
        return await request.app.state.registry.discover()

    @app.post("/v1/run")
    async def run(req: RunRequest, request: Request) -> StreamingResponse:
        """Un passage d'un modèle, en SSE : `token`… puis `done` (mesures) ou `error`."""
        reg: Registry = request.app.state.registry
        backend, sep, model = req.model.partition("/")
        if not sep or backend not in reg.connectors:
            raise HTTPException(400, f"modèle attendu sous la forme moteur/modèle : {req.model}")
        conn = reg.get(backend)
        opts = GenOptions(req.temperature, req.seed, req.max_tokens)

        async def gen() -> AsyncIterator[str]:
            try:
                async for item in measured_stream(conn, model, req.prompt, opts, req.system):
                    if isinstance(item, Chunk):
                        yield sse("token", {"text": item.text, "kind": item.kind})
                    elif isinstance(item, Done):
                        yield sse(
                            "done",
                            {
                                "model": req.model,
                                **item.metrics.to_dict(),
                                "hardware": item.hardware,
                            },
                        )
            except (ConnectorError, OSError) as e:
                yield sse("error", {"model": req.model, "message": str(e)})

        return StreamingResponse(gen(), media_type="text/event-stream")

    def _fight_or_404(request: Request, fid: str, timeline: bool = False) -> dict:
        f = request.app.state.db.get_fight(fid, timeline=timeline)
        if f is None:
            raise HTTPException(404, f"combat inconnu : {fid}")
        return f

    @app.post("/v1/fights", status_code=202)
    async def create_fight(req: FightRequest, request: Request) -> dict:
        """Met un combat en file. Suivre le direct sur /v1/fights/{id}/events."""
        try:
            fid = request.app.state.arena.submit(FightSpec(**req.model_dump()))
        except ValueError as e:
            raise HTTPException(400, str(e)) from None
        return {"id": fid, "status": "en_attente"}

    @app.get("/v1/fights")
    def list_fights(request: Request, limit: int = 20) -> list[dict]:
        return request.app.state.db.list_fights(limit)

    @app.get("/v1/fights/{fid}")
    def get_fight(fid: str, request: Request, timeline: bool = False) -> dict:
        f = _fight_or_404(request, fid, timeline)
        db = request.app.state.db
        done = {e["slot"]: e["model"] for e in f["entries"] if e["status"] == "termine"}
        f["vote"] = db.get_vote(fid)
        if f["vote"] and f["vote"]["outcome"] != "delegue":
            f["reveal"] = _reveal(db, fid, f["vote"]["category"], done)["reveal"]
        f["verdict"] = db.get_verdict(fid)
        if f["verdict"] and f["verdict"]["status"] == "termine":
            f["verdict_reveal"] = _reveal(db, fid, f["category"], done, "auto")["reveal"]
        if f["machine_id"]:
            f["machine"] = (request.app.state.db.get_machine(f["machine_id"]) or {}).get("profile")
        return f

    @app.get("/v1/fights/{fid}/events")
    async def fight_events(fid: str, request: Request) -> StreamingResponse:
        """Direct du combat en SSE. Commence par un `snapshot` de l'état courant."""
        arena: Arena = request.app.state.arena
        _fight_or_404(request, fid)
        q = arena.subscribe(fid)

        async def gen() -> AsyncIterator[str]:
            try:
                snap = request.app.state.db.get_fight(fid)
                yield sse("snapshot", snap)
                if snap["status"] in ("termine", "annule", "erreur", "interrompu"):
                    return
                while True:
                    ev = await q.get()
                    if ev is None:
                        return
                    yield sse(ev.pop("event"), ev)
            finally:
                arena.unsubscribe(fid, q)

        return StreamingResponse(gen(), media_type="text/event-stream")

    @app.post("/v1/fights/{fid}/cancel")
    async def cancel_fight(fid: str, request: Request) -> dict:
        _fight_or_404(request, fid)
        ok = await request.app.state.arena.cancel(fid)
        return {"id": fid, "cancelled": ok}

    @app.post("/v1/fights/{fid}/resume")
    def resume_fight(fid: str, request: Request) -> dict:
        _fight_or_404(request, fid)
        if not request.app.state.arena.resume(fid):
            raise HTTPException(
                409, "seuls les combats annulés, interrompus ou en erreur reprennent"
            )
        return {"id": fid, "status": "en_attente"}

    @app.get("/v1/fights/{a}/compare/{b}")
    def compare_fights(a: str, b: str, request: Request) -> dict:
        rows = compare(_fight_or_404(request, a), _fight_or_404(request, b))
        return {"identical": all(r["identical"] for r in rows), "models": rows}

    @app.post("/v1/fights/{fid}/vote")
    def vote(fid: str, req: VoteRequest, request: Request) -> dict:
        """Vote à l'aveugle. Renvoie la révélation : noms des modèles et points ELO gagnés."""
        db: DB = request.app.state.db
        f = _fight_or_404(request, fid)
        done = {e["slot"]: e["model"] for e in f["entries"] if e["status"] == "termine"}
        if f["status"] not in ("termine", "erreur") or len(done) < 2:
            raise HTTPException(409, "il faut un combat fini avec au moins 2 réponses")
        if req.outcome not in (*OUTCOMES, "delegue"):
            raise HTTPException(400, f"résultat attendu : {', '.join(OUTCOMES)}, delegue")
        if req.outcome == "gagnant" and req.slot not in done:
            raise HTTPException(400, "le gagnant doit être un participant qui a répondu")
        category = req.category or f.get("category") or "general"
        if category not in CATEGORIES:
            raise HTTPException(400, f"catégorie attendue : {', '.join(CATEGORIES)}")
        slot = req.slot if req.outcome == "gagnant" else None
        db.set_vote(fid, req.outcome, slot, category)
        if req.outcome == "delegue":  # pas de vote perso : on révèle le choix de Colisée
            return {"vote": db.get_vote(fid), "reveal": []}
        return _reveal(db, fid, category, done)

    @app.delete("/v1/fights/{fid}/vote")
    def unvote(fid: str, request: Request) -> dict:
        _fight_or_404(request, fid)
        return {"deleted": request.app.state.db.delete_vote(fid)}

    @app.get("/v1/elo")
    async def elo(request: Request, category: str = "tous", source: str = "auto") -> dict:
        """Classement `auto` (rapidité : le premier arrivé gagne) ou `votes` (perso)."""
        if category != "tous" and category not in CATEGORIES:
            raise HTTPException(400, f"catégorie attendue : tous, {', '.join(CATEGORIES)}")
        if source not in ("auto", "votes"):
            raise HTTPException(400, "source attendue : auto ou votes")
        ranking, _ = compute(request.app.state.db.votes(source), category)
        found = await request.app.state.registry.discover()
        sizes = {m["ref"]: params_billions(m.get("parameter_size")) for m in found["models"]}
        expected = size_rank({r.model: sizes.get(r.model) for r in ranking})
        speed = request.app.state.db.speed_stats()
        rows = []
        for i, r in enumerate(ranking, 1):
            rows.append(
                {
                    **r.to_dict(),
                    "rank": i,
                    "params_b": sizes.get(r.model),
                    "expected_rank": expected.get(r.model),
                    **speed.get(r.model, {}),
                }
            )
        return {
            "category": category,
            "source": source,
            "categories": [{"id": c, "label": CATEGORY_LABELS[c]} for c in CATEGORIES],
            "ranking": rows,
        }

    @app.get("/v1/duels")
    def duels(request: Request, limit: int = 50, source: str = "votes") -> list[dict]:
        """Historique des votes (ou des choix de Colisée), du plus récent au plus ancien."""
        votes = request.app.state.db.votes(source)
        deltas = {}
        for c in CATEGORIES:
            for h in compute(votes, c)[1]:
                deltas[h["vote_id"]] = h["deltas"]
        return [
            {
                "fight_id": v["fight_id"],
                "prompt": v["prompt"],
                "category": v["category"],
                "outcome": v["outcome"],
                "winner": v["winner"],
                "models": v["models"],
                "deltas": deltas.get(v["id"], {}),
                "created_at": v["created_at"],
            }
            for v in reversed(votes[-limit:] if limit else votes)
        ]

    @app.get("/v1/packs")
    def packs() -> dict:
        """Packs disponibles (dépôt, COLISEE_PACKS_DIR, ~/.local/share/colisee/packs)."""
        found, errors = load_all()
        return {"packs": [summary(p) for p in found.values()], "errors": errors}

    @app.get("/v1/packs/{pid}")
    def get_pack(pid: str) -> dict:
        found, _ = load_all()
        if pid not in found:
            raise HTTPException(404, f"pack inconnu : {pid}")
        return {k: v for k, v in found[pid].items() if not k.startswith("_")}

    @app.post("/v1/packs/validate")
    def validate_pack(body: dict) -> dict:
        """Vérifie un pack (contenu YAML déjà décodé en JSON) sans l'enregistrer."""
        try:
            p = validate(body, "pack")
        except PackError as e:
            raise HTTPException(400, str(e)) from None
        return summary(p)

    @app.post("/v1/packs/{pid}/run", status_code=202)
    def run_pack(pid: str, req: PackRunRequest, request: Request) -> dict:
        """Lance toutes les épreuves du pack avec ces modèles (un combat par épreuve)."""
        found, _ = load_all()
        if pid not in found:
            raise HTTPException(404, f"pack inconnu : {pid}")
        try:
            rid = request.app.state.arena.run_pack(found[pid], req.models, req.mode)
        except ValueError as e:
            raise HTTPException(400, str(e)) from None
        return {"id": rid}

    @app.get("/v1/pack-runs")
    def pack_runs(request: Request) -> list[dict]:
        db = request.app.state.db
        out = []
        for r in db.list_pack_runs():
            rep = pack_run_report(db, r["id"])
            out.append(
                {
                    k: rep[k]
                    for k in (
                        "id",
                        "pack",
                        "titre",
                        "models",
                        "created_at",
                        "total",
                        "done",
                        "status",
                    )
                }
            )
        return out

    @app.get("/v1/pack-runs/{rid}")
    def pack_run(rid: str, request: Request) -> dict:
        rep = pack_run_report(request.app.state.db, rid)
        if rep is None:
            raise HTTPException(404, f"série inconnue : {rid}")
        return rep

    async def _advice(request: Request) -> dict:
        import psutil

        reg: Registry = request.app.state.registry
        found = await reg.discover()
        available = psutil.virtual_memory().available
        for c in reg.connectors.values():
            if hasattr(c, "loaded_bytes"):
                available += await c.loaded_bytes()
        installed = [m for m in found["models"]]
        return advise(request.app.state.db, machine_profile(), installed, available)

    @app.get("/v1/conseil")
    async def conseil(request: Request) -> dict:
        """Verdict par usage, modèles installés (tient ? débit), suggestions à télécharger."""
        return await _advice(request)

    @app.get("/v1/conseil/gpu")
    async def conseil_gpu(request: Request) -> dict:
        """Et avec un GPU ? Ce qui tiendrait en VRAM et le débit estimé, par GPU de référence."""
        a = await _advice(request)
        gpus = gpu_compare(a["models"], a["bandwidth_gbs"])
        return {"bandwidth_gbs": a["bandwidth_gbs"], "gpus": gpus, "verdict": gpu_verdict(gpus)}

    async def _payload(request: Request) -> dict:
        from colisee_engine.community import build_payload

        found = await request.app.state.registry.discover()
        return build_payload(request.app.state.db, machine_profile(), found["models"])

    @app.get("/v1/communaute/apercu")
    async def community_preview(request: Request) -> dict:
        """Exactement ce qui serait envoyé au classement communautaire (rien n'est envoyé)."""
        from colisee_engine.community import DEFAULT_URL

        return {
            "destination": os.environ.get("COLISEE_COMMUNITY_URL") or DEFAULT_URL,
            "payload": await _payload(request),
        }

    @app.post("/v1/communaute/envoyer")
    async def community_send(body: dict, request: Request) -> dict:
        """Envoie seulement avec `{"accord": true}` : accord explicite exigé à chaque fois."""
        import asyncio

        from colisee_engine.community import send

        if body.get("accord") is not True:
            raise HTTPException(400, 'accord explicite requis : {"accord": true}')
        if os.environ.get("COLISEE_DEMO") == "1":
            raise HTTPException(409, "pas d'envoi depuis le mode démo")
        payload = await _payload(request)
        if not payload["modeles"]:
            raise HTTPException(409, "rien à envoyer : lance d'abord quelques combats")
        try:
            return await asyncio.to_thread(send, payload)
        except Exception as e:
            raise HTTPException(502, f"envoi impossible : {e}") from None

    @app.get("/v1/machines")
    def machines(request: Request) -> dict:
        """Machines mesurées (dont les imports) et débit médian de chaque modèle sur chacune."""
        return machines_compare(request.app.state.db)

    @app.get("/v1/export")
    def export(request: Request) -> dict:
        return export_results(request.app.state.db)

    @app.post("/v1/import")
    def import_(body: dict, request: Request) -> dict:
        try:
            return import_results(request.app.state.db, body)
        except (ValueError, KeyError) as e:
            raise HTTPException(400, f"export invalide : {e}") from None

    if static_dir and static_dir.is_dir():
        app.mount("/", StaticFiles(directory=static_dir, html=True), name="web")

    return app
