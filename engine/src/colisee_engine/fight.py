"""Moteur de combat : 2 à 4 modèles, même prompt, mêmes paramètres, en parallèle ou en relais.

- Équité : température, seed et longueur max sont imposées à tous (valeurs par défaut fixes,
  pour que deux combats identiques donnent les mêmes réponses).
- Mode « auto » : parallèle si la machine a un GPU dédié, que tous les modèles tiennent ensemble en
  mémoire et dans la limite de modèles chargés du moteur ; sinon relais (un modèle après l'autre).
  Sur CPU seul, plusieurs llama-server se disputent les cœurs : mesuré sur Ryzen 6800H, 3 modèles en
  parallèle tombent de 15-35 à 0,4-1,6 tok/s. En parallèle, le débit est celui de la course.
- File : un combat à la fois (la machine est la ressource). Annulation et reprise : on ne rejoue
  que les participants qui n'ont pas terminé.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import os
import shutil
import subprocess
import time
from collections import defaultdict
from dataclasses import asdict, dataclass

import psutil

from colisee_engine.connectors import Chunk, Done, GenOptions, Registry
from colisee_engine.db import DB
from colisee_engine.elo import CATEGORIES
from colisee_engine.hardware import machine_profile
from colisee_engine.i18n import T
from colisee_engine.measure import measured_stream
from colisee_engine.speed import speed_verdict

DEFAULTS = GenOptions(temperature=0.0, seed=42, max_tokens=512)
MODES = ("auto", "parallele", "relais")
SLOTS = "ABCDEF"
OLLAMA_DEFAULT_MAX_LOADED = 3  # valeur d'Ollama quand OLLAMA_MAX_LOADED_MODELS n'est pas défini
MEMORY_MARGIN = 1.2  # contexte, KV cache et marge de sécurité


@dataclass(frozen=True)
class FightSpec:
    models: list[str]
    prompt: str
    system: str | None = None
    temperature: float | None = None
    seed: int | None = None
    max_tokens: int | None = None
    mode: str = "auto"
    think: bool | None = None
    category: str = "general"
    top_k: int | None = None
    top_p: float | None = None
    repeat_penalty: float | None = None
    num_ctx: int | None = None
    # Renseignés pour une épreuve de pack :
    pack_run_id: str | None = None
    epreuve: str | None = None
    juge: dict | None = None

    def options(self) -> GenOptions:
        return GenOptions(
            DEFAULTS.temperature if self.temperature is None else self.temperature,
            DEFAULTS.seed if self.seed is None else self.seed,
            DEFAULTS.max_tokens if self.max_tokens is None else self.max_tokens,
            self.think,
            top_k=self.top_k,
            top_p=self.top_p,
            repeat_penalty=self.repeat_penalty,
            num_ctx=self.num_ctx,
        )

    def validate(self) -> None:
        if not 2 <= len(self.models) <= len(SLOTS):
            raise ValueError(
                T(
                    f"a fight needs 2 to {len(SLOTS)} models",
                    f"un combat oppose 2 à {len(SLOTS)} modèles",
                )
            )
        if len(set(self.models)) != len(self.models):
            raise ValueError(
                T("a model cannot fight itself", "un modèle ne peut pas s'affronter lui-même")
            )
        if self.mode not in MODES:
            raise ValueError(
                T(
                    f"unknown mode: {self.mode} (auto, relay, parallel)",
                    f"mode inconnu : {self.mode} (auto, relais, parallele)",
                )
            )
        if not self.prompt.strip():
            raise ValueError(T("empty prompt", "prompt vide"))
        if self.category not in CATEGORIES:
            raise ValueError(
                T(f"unknown category: {self.category}", f"catégorie inconnue : {self.category}")
            )


# --- Choix du mode ----------------------------------------------------------------------------


def ollama_max_loaded(run=subprocess.run) -> int:
    """Limite de modèles chargés d'Ollama : COLISEE_OLLAMA_MAX_LOADED, sinon systemd, sinon 1."""
    if v := os.environ.get("COLISEE_OLLAMA_MAX_LOADED"):
        return int(v)
    if shutil.which("systemctl"):
        try:
            r = run(
                ["systemctl", "show", "ollama", "-p", "Environment"],
                capture_output=True,
                text=True,
                timeout=3,
            )
            if r.returncode == 0 and r.stdout.strip() != "Environment=":
                for tok in r.stdout.replace("Environment=", " ").split():
                    if tok.startswith("OLLAMA_MAX_LOADED_MODELS="):
                        return int(tok.split("=", 1)[1])
                if "OLLAMA_" in r.stdout:
                    return OLLAMA_DEFAULT_MAX_LOADED
        except (OSError, subprocess.TimeoutExpired, ValueError):
            pass
    return 1  # inconnu : prudence


def plan_mode(
    requested: str,
    models: list[str],
    sizes: dict[str, int | None],
    kinds: dict[str, str],
    available_bytes: int,
    max_loaded: int,
    gpu_dedicated: bool = True,
) -> tuple[str, str]:
    """→ (mode, raison). `sizes` et `kinds` sont indexés par `moteur/modèle` et par moteur."""
    if requested == "relais":
        return "relais", T("requested", "demandé")
    if not gpu_dedicated:
        reason = T(
            "CPU only: in parallel the models fight over the cores",
            "CPU seul : en parallèle, les modèles se disputent les cœurs",
        )
        if requested == "auto":
            return "relais", reason
        return "parallele", T(
            f"forced; {reason}, much slower", f"forcé ; {reason}, débit très dégradé"
        )
    per_backend: dict[str, int] = defaultdict(int)
    for m in models:
        per_backend[m.split("/", 1)[0]] += 1
    for backend, n in per_backend.items():
        if kinds.get(backend) == "ollama" and n > max_loaded:
            reason = T(
                f"{n} models on {backend}, limit OLLAMA_MAX_LOADED_MODELS={max_loaded}",
                f"{n} modèles sur {backend}, limite OLLAMA_MAX_LOADED_MODELS={max_loaded}",
            )
            return ("relais", reason) if requested == "auto" else ("parallele", _forced(reason))
    known = [sizes.get(m) for m in models]
    if any(s is None for s in known):
        reason = T("size of at least one model unknown", "taille d'au moins un modèle inconnue")
        return ("relais", reason) if requested == "auto" else ("parallele", _forced(reason))
    need = int(sum(known) * MEMORY_MARGIN)  # type: ignore[arg-type]
    gb = 1024**3
    if need > available_bytes:
        reason = T(
            f"needs ≈ {need / gb:.1f} GB, {available_bytes / gb:.1f} GB available",
            f"besoin ≈ {need / gb:.1f} Go, disponible {available_bytes / gb:.1f} Go",
        )
        return ("relais", reason) if requested == "auto" else ("parallele", _forced(reason))
    return "parallele", T(
        f"fits in memory (≈ {need / gb:.1f} of {available_bytes / gb:.1f} GB)",
        f"tient en mémoire (≈ {need / gb:.1f} Go sur {available_bytes / gb:.1f} Go)",
    )


def _forced(reason: str) -> str:
    return T(f"forced; {reason}", f"forcé ; {reason}")


def text_hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:16]


# --- Arène ------------------------------------------------------------------------------------


class Arena:
    """File de combats, exécution, diffusion d'événements en direct, annulation et reprise."""

    def __init__(self, registry: Registry, db: DB, sampler_factory=None) -> None:
        self.registry = registry
        self.db = db
        self.sampler_factory = sampler_factory
        self.queue: asyncio.Queue[str] = asyncio.Queue()
        self.subscribers: dict[str, set[asyncio.Queue]] = defaultdict(set)
        self.running: dict[str, asyncio.Task] = {}
        self._cancelled: set[str] = set()
        self._worker: asyncio.Task | None = None
        self._profile: dict | None = None

    # cycle de vie
    async def start(self, recover: bool = True) -> list[str]:
        """`recover` : reprendre la main sur la base (serveur). La CLI ne gère que ses combats."""
        interrupted = self.db.mark_interrupted() if recover else []
        if recover:
            from colisee_engine.graders import cleanup_sandboxes

            await asyncio.to_thread(cleanup_sandboxes)
        if recover:
            for fid in self.db.fights_with_status("en_attente"):
                self.queue.put_nowait(fid)
            # Choix de Colisée (le plus rapide) pour tous les combats finis : instantané.
            for fid in self.db.fights_with_status("termine", "erreur"):
                self._speed_verdict(fid)
        self._worker = asyncio.create_task(self._work())
        return interrupted

    async def stop(self) -> None:
        if self._worker:
            self._worker.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._worker
        for t in list(self.running.values()):
            t.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await t

    # actions
    def submit(self, spec: FightSpec) -> str:
        spec.validate()
        for m in spec.models:
            backend, sep, _ = m.partition("/")
            if not sep or backend not in self.registry.connectors:
                raise ValueError(
                    T(
                        f"model expected as engine/model: {m}",
                        f"modèle attendu sous la forme moteur/modèle : {m}",
                    )
                )
        fid = self.db.create_fight(
            spec.prompt,
            spec.system,
            asdict(spec.options()),
            spec.models,
            spec.mode,
            spec.category,
            spec.pack_run_id,
            spec.epreuve,
            spec.juge,
        )
        self.queue.put_nowait(fid)
        self._publish(fid, "fight.status", {"status": "en_attente"})
        return fid

    async def cancel(self, fid: str) -> bool:
        f = self.db.get_fight(fid)
        if f is None or f["status"] in ("termine", "annule"):
            return False
        self._cancelled.add(fid)
        if task := self.running.get(fid):
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
        else:
            self.db.update_fight(fid, status="annule", finished_at=time.time())
            self._publish(fid, "fight.status", {"status": "annule"}, final=True)
        return True

    def resume(self, fid: str) -> bool:
        """Remet en file un combat annulé, interrompu ou en erreur ; les terminés sont gardés."""
        f = self.db.get_fight(fid)
        if f is None or f["status"] not in ("annule", "interrompu", "erreur"):
            return False
        for e in f["entries"]:
            if e["status"] != "termine":
                self.db.update_entry(fid, e["slot"], status="en_attente", error=None)
        self._cancelled.discard(fid)
        self.db.update_fight(fid, status="en_attente", error=None, finished_at=None)
        self.queue.put_nowait(fid)
        self._publish(fid, "fight.status", {"status": "en_attente"})
        return True

    def subscribe(self, fid: str) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue()
        self.subscribers[fid].add(q)
        return q

    def unsubscribe(self, fid: str, q: asyncio.Queue) -> None:
        self.subscribers[fid].discard(q)

    async def wait(self, fid: str) -> dict:
        q = self.subscribe(fid)
        try:
            while self.db.get_fight(fid)["status"] not in ("termine", "annule", "erreur"):
                ev = await q.get()
                if ev is None:
                    break
        finally:
            self.unsubscribe(fid, q)
        return self.db.get_fight(fid)

    # interne
    def _publish(self, fid: str, event: str, data: dict, final: bool = False) -> None:
        for q in list(self.subscribers.get(fid, ())):
            q.put_nowait({"event": event, "fight": fid, **data})
            if final:
                q.put_nowait(None)

    async def _work(self) -> None:
        while True:
            fid = await self.queue.get()
            f = self.db.get_fight(fid)
            if f is None or f["status"] != "en_attente" or fid in self._cancelled:
                continue
            task = asyncio.create_task(self._run(fid))
            self.running[fid] = task
            try:
                # `wait` n'annule pas `task` si le worker est annulé (arrêt de l'arène) et ne
                # relève pas ses exceptions : l'annulation d'un combat reste locale au combat.
                await asyncio.wait({task})
            finally:
                if task.done():
                    self.running.pop(fid, None)
            if self.db.get_fight(fid)["status"] in ("termine", "erreur"):
                await asyncio.to_thread(self._grade, fid)  # tests en bac à sable : hors boucle
                self._speed_verdict(fid)
                self._publish(fid, "fight.graded", {}, final=True)

    def run_pack(self, pack: dict, models: list[str], mode: str = "auto") -> str:
        """Met en file une épreuve par combat ; renvoie l'id de la série."""
        opts = pack.get("options") or {}
        specs = [
            FightSpec(
                models=models,
                prompt=e["prompt"],
                system=e.get("systeme", pack.get("systeme")),
                temperature=opts.get("temperature"),
                seed=opts.get("seed"),
                max_tokens=e.get("max_tokens", opts.get("max_tokens")),
                think=opts.get("think"),
                mode=mode,
                category=pack["categorie"],
                epreuve=e["id"],
                juge=e.get("juge"),
            )
            for e in pack["epreuves"]
        ]
        for s in specs:
            s.validate()
        rid = self.db.create_pack_run(pack["pack"], pack["titre"], models)
        for s in specs:
            self.submit(FightSpec(**{**s.__dict__, "pack_run_id": rid}))
        return rid

    def _grade(self, fid: str) -> None:
        from colisee_engine.graders import grade

        f = self.db.get_fight(fid)
        if not f.get("juge"):
            return
        for e in f["entries"]:
            if e["status"] != "termine":
                continue
            try:
                g = grade(e["text"] or "", f["juge"])
            except Exception as err:  # un juge en panne ne casse pas le combat
                g = {"score": 0.0, "details": [{"ok": False, "check": "grader", "info": str(err)}]}
            self.db.update_entry(fid, e["slot"], score=g["score"], score_detail=g)

    def _speed_verdict(self, fid: str) -> None:
        v = speed_verdict(self.db.get_fight(fid))
        if v:
            self.db.set_verdict(fid, "termine", error=None, **v)

    def _machine_profile(self) -> dict:
        if self._profile is None:
            self._profile = machine_profile()
            self.db.upsert_machine(self._profile)
        return self._profile

    def _machine(self) -> str:
        return self._machine_profile()["id"]

    async def _plan(self, f: dict) -> tuple[str, str]:
        models = [e["model"] for e in f["entries"]]
        found = await self.registry.discover()
        sizes = {m["ref"]: m.get("size_bytes") for m in found["models"]}
        kinds = {b["name"]: b["kind"] for b in found["backends"]}
        missing = [m for m in models if m not in sizes]
        if missing:
            raise LookupError(
                T(
                    f"model not found: {', '.join(missing)}",
                    f"modèle introuvable : {', '.join(missing)}",
                )
            )
        # Les modèles déjà chargés dans Ollama sont récupérables (il les décharge au besoin).
        available = psutil.virtual_memory().available
        for c in self.registry.connectors.values():
            if hasattr(c, "loaded_bytes"):
                available += await c.loaded_bytes()
        if any(k == "ollama" for k in kinds.values()):
            max_loaded = await asyncio.to_thread(ollama_max_loaded)
        else:
            max_loaded = 4
        profile = await asyncio.to_thread(self._machine_profile)
        return plan_mode(
            f["mode_requested"],
            models,
            sizes,
            kinds,
            available,
            max_loaded,
            gpu_dedicated=profile["dedicated_gpu"],
        )

    async def _run(self, fid: str) -> None:
        f = self.db.get_fight(fid)
        opts = GenOptions(**f["options"])
        self.db.update_fight(
            fid, status="en_cours", started_at=f["started_at"] or time.time(), error=None
        )
        try:
            mode, reason = await self._plan(f)
            machine = self._machine()
            self.db.update_fight(fid, mode=mode, mode_reason=reason, machine_id=machine)
            self._publish(
                fid, "fight.status", {"status": "en_cours", "mode": mode, "reason": reason}
            )
            todo = [e for e in f["entries"] if e["status"] != "termine"]
            if mode == "parallele":
                await asyncio.gather(*(self._entry(fid, f, e, opts) for e in todo))
            else:
                for e in todo:
                    await self._entry(fid, f, e, opts)
        except asyncio.CancelledError:
            self._finish_cancelled(fid)
            raise
        except Exception as e:  # erreur de planification ou de moteur
            self.db.update_fight(fid, status="erreur", error=str(e), finished_at=time.time())
            self._publish(fid, "fight.status", {"status": "erreur", "error": str(e)}, final=True)
            return
        entries = self.db.get_fight(fid)["entries"]
        status = "termine" if all(e["status"] == "termine" for e in entries) else "erreur"
        self.db.update_fight(fid, status=status, finished_at=time.time())
        self._publish(fid, "fight.status", {"status": status}, final=True)

    def _finish_cancelled(self, fid: str) -> None:
        for e in self.db.get_fight(fid)["entries"]:
            if e["status"] in ("en_cours", "en_attente"):
                self.db.update_entry(fid, e["slot"], status="annule")
        self.db.update_fight(fid, status="annule", finished_at=time.time())
        self._publish(fid, "fight.status", {"status": "annule"}, final=True)

    async def _entry(self, fid: str, f: dict, e: dict, opts: GenOptions) -> None:
        slot, ref = e["slot"], e["model"]
        conn, model = self.registry.resolve(ref)
        t0 = time.perf_counter()
        self.db.update_entry(fid, slot, status="en_cours", started_at=time.time())
        self._publish(fid, "entry.start", {"slot": slot, "model": ref})
        timeline: list[list] = []
        sampler = self.sampler_factory() if self.sampler_factory else None
        try:
            async for item in measured_stream(conn, model, f["prompt"], opts, f["system"], sampler):
                if isinstance(item, Chunk):
                    t = round((time.perf_counter() - t0) * 1000)
                    timeline.append([t, item.kind, item.text])
                    self._publish(
                        fid, "token", {"slot": slot, "t": t, "kind": item.kind, "text": item.text}
                    )
                elif isinstance(item, Done):
                    self.db.update_entry(
                        fid,
                        slot,
                        status="termine",
                        text=item.text,
                        reasoning=item.reasoning,
                        text_hash=text_hash(item.reasoning + "\x00" + item.text),
                        metrics=item.metrics.to_dict(),
                        hardware=item.hardware,
                        timeline=timeline,
                        finished_at=time.time(),
                    )
                    self._publish(
                        fid,
                        "entry.done",
                        {
                            "slot": slot,
                            "metrics": item.metrics.to_dict(),
                            "hardware": item.hardware,
                        },
                    )
        except asyncio.CancelledError:
            self.db.update_entry(fid, slot, status="annule", timeline=timeline)
            raise
        except Exception as err:  # un participant en erreur n'arrête pas les autres
            self.db.update_entry(
                fid,
                slot,
                status="erreur",
                error=str(err),
                timeline=timeline,
                finished_at=time.time(),
            )
            self._publish(fid, "entry.error", {"slot": slot, "error": str(err)})


def compare(a: dict, b: dict) -> list[dict]:
    """Compare deux combats modèle par modèle : réponses identiques ou non."""
    by_model = {e["model"]: e for e in b["entries"]}
    out = []
    for e in a["entries"]:
        other = by_model.get(e["model"])
        out.append(
            {
                "model": e["model"],
                "a": e["text_hash"],
                "b": other and other["text_hash"],
                "identical": bool(
                    other and e["text_hash"] and e["text_hash"] == other["text_hash"]
                ),
            }
        )
    return out
