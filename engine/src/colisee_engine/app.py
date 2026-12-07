"""Colisée HTTP API. Also serves the built web UI (web/dist) when present."""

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
    OUTCOMES,
    compute,
    params_billions,
    size_rank,
)
from colisee_engine.fight import Arena, FightSpec, compare
from colisee_engine.hardware import db_path, machine_profile
from colisee_engine.i18n import (
    CATEGORY_ALIASES,
    MODE_ALIASES,
    OUTCOME_ALIASES,
    T,
    from_headers,
    label,
    set_lang,
)
from colisee_engine.i18n import CATEGORY_LABELS as I18N_CATEGORIES
from colisee_engine.measure import measured_stream
from colisee_engine.packs import PackError, load_all, summary, validate


class Sampling(BaseModel):
    """Generation settings, identical for every model of a fight."""

    temperature: float | None = Field(default=None, ge=0, le=2)
    seed: int | None = None
    max_tokens: int | None = Field(default=None, gt=0, le=32768)
    top_k: int | None = Field(default=None, ge=0, le=1000)
    top_p: float | None = Field(default=None, gt=0, le=1)
    repeat_penalty: float | None = Field(default=None, ge=0, le=3)
    num_ctx: int | None = Field(default=None, ge=256, le=262144)
    think: bool | None = None


class RunRequest(Sampling):
    model: str = Field(description="`engine/model`, e.g. `ollama/qwen3.5:4b`")
    prompt: str
    system: str | None = None


def site_dir() -> Path | None:
    """Documentation site: COLISEE_SITE_DIR, else `site/` next to the engine in the repository."""
    p = Path(os.environ.get("COLISEE_SITE_DIR") or Path(__file__).resolve().parents[3] / "site")
    return p if (p / "index.html").is_file() else None


def sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


class FightRequest(Sampling):
    models: list[str] = Field(min_length=2, max_length=6)
    prompt: str
    system: str | None = None
    mode: str = Field(default="auto", description="auto | relay | parallel")
    category: str = "general"


class PackRunRequest(BaseModel):
    models: list[str] = Field(min_length=2, max_length=6)
    mode: str = "auto"


def pack_run_report(db: DB, rid: str) -> dict | None:
    """Pack run status and score per model (mean over graded tasks, then speed)."""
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
    outcome: str = Field(
        description="gagnant (winner) | egalite / tie | tous_mauvais / bad | delegue"
    )
    slot: str | None = Field(default=None, description="letter of the winner when outcome=gagnant")
    category: str | None = None


def _reveal(db: DB, fid: str, category: str, done: dict[str, str], source: str = "votes") -> dict:
    """Model names + ELO points exchanged by this vote (or by Colisée's choice)."""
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

    app = FastAPI(
        title="Colisée",
        version=__version__,
        lifespan=lifespan,
        docs_url="/api-docs",
        redoc_url=None,
    )

    @app.middleware("http")
    async def language(request: Request, call_next):
        """English by default; `X-Colisee-Lang: fr` (web toggle) or Accept-Language: fr."""
        token = set_lang(from_headers(request.headers))
        try:
            return await call_next(request)
        finally:
            from colisee_engine.i18n import _lang

            _lang.reset(token)

    @app.get("/healthz")
    def healthz() -> dict:
        return {"status": "ok"}

    @app.get("/v1/version")
    def version() -> dict:
        return {
            "name": "colisee",
            "version": __version__,
            # lien du projet sur les cartes
            "link": os.environ.get("COLISEE_LINK", "https://colisee.dev"),
            "demo": os.environ.get("COLISEE_DEMO") == "1",
        }

    @app.get("/v1/machine")
    def machine() -> dict:
        """Machine profile: CPU, RAM, GPU, OS."""
        return machine_profile()

    @app.get("/v1/models")
    async def models(request: Request) -> dict:
        """Configured engines (online or not) and all installed models."""
        return await request.app.state.registry.discover()

    @app.post("/v1/run")
    async def run(req: RunRequest, request: Request) -> StreamingResponse:
        """One run of one model, as SSE: `token`… then `done` (metrics) or `error`."""
        reg: Registry = request.app.state.registry
        backend, sep, model = req.model.partition("/")
        if not sep or backend not in reg.connectors:
            raise HTTPException(
                400,
                T(
                    f"model expected as engine/model: {req.model}",
                    f"modèle attendu sous la forme moteur/modèle : {req.model}",
                ),
            )
        conn = reg.get(backend)
        opts = GenOptions(
            req.temperature, req.seed, req.max_tokens, req.think,
            top_k=req.top_k, top_p=req.top_p, repeat_penalty=req.repeat_penalty, num_ctx=req.num_ctx,
        )  # fmt: skip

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
            raise HTTPException(404, T(f"unknown fight: {fid}", f"combat inconnu : {fid}"))
        return f

    @app.post("/v1/fights", status_code=202)
    async def create_fight(req: FightRequest, request: Request) -> dict:
        """Queue a fight. Follow it live on /v1/fights/{id}/events."""
        try:
            d = req.model_dump()
            d["mode"] = MODE_ALIASES.get(d["mode"], d["mode"])
            d["category"] = CATEGORY_ALIASES.get(d["category"], d["category"])
            fid = request.app.state.arena.submit(FightSpec(**d))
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
        """Live fight as SSE. Starts with a `snapshot` of the current state."""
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
        """Blind vote. Returns the reveal: model names and ELO points won."""
        db: DB = request.app.state.db
        f = _fight_or_404(request, fid)
        done = {e["slot"]: e["model"] for e in f["entries"] if e["status"] == "termine"}
        if f["status"] not in ("termine", "erreur") or len(done) < 2:
            raise HTTPException(
                409,
                T(
                    "needs a finished fight with at least 2 answers",
                    "il faut un combat fini avec au moins 2 réponses",
                ),
            )
        req.outcome = OUTCOME_ALIASES.get(req.outcome, req.outcome)
        if req.category:
            req.category = CATEGORY_ALIASES.get(req.category, req.category)
        if req.outcome not in (*OUTCOMES, "delegue"):
            raise HTTPException(
                400,
                T(
                    "outcome expected: gagnant, egalite (tie), tous_mauvais (bad), delegue",
                    "résultat attendu : gagnant, egalite, tous_mauvais, delegue",
                ),
            )
        if req.outcome == "gagnant" and req.slot not in done:
            raise HTTPException(
                400,
                T(
                    "the winner must be a model that answered",
                    "le gagnant doit être un participant qui a répondu",
                ),
            )
        category = req.category or f.get("category") or "general"
        if category not in CATEGORIES:
            raise HTTPException(
                400,
                T(
                    f"category expected: {', '.join(CATEGORIES)}",
                    f"catégorie attendue : {', '.join(CATEGORIES)}",
                ),
            )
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
        """Ranking `auto` (speed, and score on graded tasks) or `votes` (yours)."""
        if category != "tous" and category not in CATEGORIES:
            raise HTTPException(
                400,
                T(
                    f"category expected: tous, {', '.join(CATEGORIES)}",
                    f"catégorie attendue : tous, {', '.join(CATEGORIES)}",
                ),
            )
        if source not in ("auto", "votes"):
            raise HTTPException(
                400, T("source expected: auto or votes", "source attendue : auto ou votes")
            )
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
            "categories": [{"id": c, "label": label(I18N_CATEGORIES, c)} for c in CATEGORIES],
            "ranking": rows,
        }

    @app.get("/v1/duels")
    def duels(request: Request, limit: int = 50, source: str = "votes") -> list[dict]:
        """History of votes (or of Colisée's choices), newest first."""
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
        """Available packs (repository, COLISEE_PACKS_DIR, ~/.local/share/colisee/packs)."""
        found, errors = load_all()
        return {"packs": [summary(p) for p in found.values()], "errors": errors}

    @app.get("/v1/packs/{pid}")
    def get_pack(pid: str) -> dict:
        found, _ = load_all()
        if pid not in found:
            raise HTTPException(404, T(f"unknown pack: {pid}", f"pack inconnu : {pid}"))
        return {k: v for k, v in found[pid].items() if not k.startswith("_")}

    @app.post("/v1/packs/validate")
    def validate_pack(body: dict) -> dict:
        """Validate a pack (YAML content as JSON) without saving it."""
        try:
            p = validate(body, "pack")
        except PackError as e:
            raise HTTPException(400, str(e)) from None
        return summary(p)

    @app.post("/v1/packs/{pid}/run", status_code=202)
    def run_pack(pid: str, req: PackRunRequest, request: Request) -> dict:
        """Run every task of the pack with these models (one fight per task)."""
        found, _ = load_all()
        if pid not in found:
            raise HTTPException(404, T(f"unknown pack: {pid}", f"pack inconnu : {pid}"))
        try:
            mode = MODE_ALIASES.get(req.mode, req.mode)
            rid = request.app.state.arena.run_pack(found[pid], req.models, mode)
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
            raise HTTPException(404, T(f"unknown pack run: {rid}", f"série inconnue : {rid}"))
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
        """Verdict per use case, installed models (fits? speed), models worth downloading."""
        return await _advice(request)

    @app.get("/v1/conseil/gpu")
    async def conseil_gpu(request: Request) -> dict:
        """What would a GPU change? What fits in VRAM and the estimated speed, per reference GPU."""
        a = await _advice(request)
        gpus = gpu_compare(a["models"], a["bandwidth_gbs"])
        return {"bandwidth_gbs": a["bandwidth_gbs"], "gpus": gpus, "verdict": gpu_verdict(gpus)}

    async def _payload(request: Request) -> dict:
        from colisee_engine.community import build_payload

        found = await request.app.state.registry.discover()
        return build_payload(request.app.state.db, machine_profile(), found["models"])

    @app.get("/v1/communaute/apercu")
    async def community_preview(request: Request) -> dict:
        """Exactly what would be sent to the community leaderboard (nothing is sent)."""
        from colisee_engine.community import DEFAULT_URL

        return {
            "destination": os.environ.get("COLISEE_COMMUNITY_URL") or DEFAULT_URL,
            "payload": await _payload(request),
        }

    @app.post("/v1/communaute/envoyer")
    async def community_send(body: dict, request: Request) -> dict:
        """Sends only with `{"consent": true}`: explicit consent is required every time."""
        import asyncio

        from colisee_engine.community import send

        if body.get("consent") is not True and body.get("accord") is not True:
            raise HTTPException(
                400,
                T(
                    'explicit consent required: {"consent": true}',
                    'accord explicite requis : {"consent": true}',
                ),
            )
        if os.environ.get("COLISEE_DEMO") == "1":
            raise HTTPException(
                409, T("no sending from demo mode", "pas d'envoi depuis le mode démo")
            )
        payload = await _payload(request)
        if not payload["modeles"]:
            raise HTTPException(
                409,
                T(
                    "nothing to send: run a few fights first",
                    "rien à envoyer : lance d'abord quelques combats",
                ),
            )
        try:
            return await asyncio.to_thread(send, payload)
        except Exception as e:
            raise HTTPException(502, T(f"sending failed: {e}", f"envoi impossible : {e}")) from None

    class PullRequest(BaseModel):
        backend: str = "ollama"
        name: str = Field(min_length=1, max_length=200, pattern=r"^[\w.:/\-]+$")

    def _ollama(request: Request, backend: str):
        conn = request.app.state.registry.connectors.get(backend)
        if conn is None or not hasattr(conn, "pull"):
            raise HTTPException(
                400,
                T(
                    "downloads and deletions are only possible with an Ollama engine",
                    "téléchargement et suppression : seulement avec un moteur Ollama",
                ),
            )
        return conn

    @app.get("/v1/models/library")
    def model_library() -> list[dict]:
        """Well-known models to download (built-in catalogue, mid-2026: check ollama.com/library)."""
        from colisee_engine.catalog import CATALOGUE

        return CATALOGUE

    @app.post("/v1/models/pull")
    async def pull_model(req: PullRequest, request: Request) -> StreamingResponse:
        """Download a model through Ollama, as SSE: `progress` events then `done` or `error`."""
        if os.environ.get("COLISEE_DEMO") == "1":
            raise HTTPException(409, T("not available in demo mode", "indisponible en mode démo"))
        conn = _ollama(request, req.backend)

        async def gen() -> AsyncIterator[str]:
            try:
                async for ev in conn.pull(req.name):
                    yield sse("progress", ev)
                yield sse("done", {"name": req.name})
            except (ConnectorError, OSError) as e:
                yield sse("error", {"message": str(e)})

        return StreamingResponse(gen(), media_type="text/event-stream")

    class DeleteRequest(PullRequest):
        confirm: bool = False

    @app.post("/v1/models/delete")
    async def delete_model(req: DeleteRequest, request: Request) -> dict:
        """Delete a model from Ollama. Requires `{"confirm": true}`: this frees disk space for good."""
        if os.environ.get("COLISEE_DEMO") == "1":
            raise HTTPException(409, T("not available in demo mode", "indisponible en mode démo"))
        if not req.confirm:
            raise HTTPException(
                400,
                T(
                    'confirmation required: {"confirm": true}',
                    'confirmation requise : {"confirm": true}',
                ),
            )
        conn = _ollama(request, req.backend)
        try:
            await conn.delete(req.name)
        except ConnectorError as e:
            raise HTTPException(502, str(e)) from None
        return {"deleted": req.name}

    @app.get("/v1/machines")
    def machines(request: Request) -> dict:
        """Measured machines (imports included) and median speed of each model on each."""
        return machines_compare(request.app.state.db)

    @app.get("/v1/export")
    def export(request: Request) -> dict:
        return export_results(request.app.state.db)

    @app.post("/v1/import")
    def import_(body: dict, request: Request) -> dict:
        try:
            return import_results(request.app.state.db, body)
        except (ValueError, KeyError) as e:
            raise HTTPException(400, T(f"invalid export: {e}", f"export invalide : {e}")) from None

    site = site_dir()
    if site:  # documentation (même page que le site public)
        app.mount("/docs", StaticFiles(directory=site, html=True), name="docs")
    if static_dir and static_dir.is_dir():
        app.mount("/", StaticFiles(directory=static_dir, html=True), name="web")

    return app
