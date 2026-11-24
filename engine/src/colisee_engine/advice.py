"""Verdict et conseil : quel modèle garder pour quoi, ce qui tient en mémoire, quoi télécharger,
et ce qu'un GPU changerait. Les mesures réelles priment toujours sur les estimations.

Estimations :
- Mémoire ≈ paramètres × bits/8 (quantization) + 0,35 Go (contexte 4k et tampons).
- Débit de génération ≈ bande passante mémoire ÷ octets lus par token. Pour un modèle dense, tout
  le modèle est lu à chaque token ; pour un MoE, environ les paramètres actifs × 1,8 (attention et
  couches partagées), facteur calé sur gpt-oss et granite mesurés sur Samson.
- Bande passante effective de la machine : calibrée sur ses propres combats (médiane), en relais.
"""

from __future__ import annotations

import re
import statistics

from colisee_engine.catalog import CATALOGUE, GPU_EFFICIENCY, GPUS, QUANT_BITS, USAGES
from colisee_engine.elo import compute, params_billions
from colisee_engine.i18n import T

GB = 1024**3
OVERHEAD_GB = 0.35
MOE_FACTOR = 1.8
RAM_MARGIN = 0.8  # on ne propose que ce qui tient dans 80 % de la mémoire disponible


def quant_bits(quant: str | None) -> float:
    if not quant:
        return 4.85
    q = quant.upper().replace(" ", "_").replace("-", "_")
    for k, v in QUANT_BITS.items():
        if k in q:
            return v
    if "Q4" in q:
        return 4.85
    return 4.85


def active_params(name: str, params_b: float | None, explicit: float | None = None) -> float | None:
    """MoE : « qwen3:30b-a3b » → 3, « granite4:7b-a1b-h » → 1, gpt-oss connu. Dense : params_b."""
    if explicit:
        return explicit
    m = re.search(r"-a(\d+(?:\.\d+)?)b", name.lower())
    if m:
        return float(m.group(1))
    if "gpt-oss" in name.lower() and params_b:
        return 3.6 if params_b < 50 else 5.1
    return params_b


def estimate_size_gb(params_b: float, quant: str | None) -> float:
    return params_b * quant_bits(quant) / 8 * (1e9 / GB) + OVERHEAD_GB


def bytes_per_token_gb(size_gb: float, params_b: float | None, active_b: float | None) -> float:
    if params_b and active_b and active_b < params_b:
        return size_gb * active_b / params_b * MOE_FACTOR
    return size_gb


def calibrate_bandwidth(samples: list[tuple[float, float]]) -> float | None:
    """samples : (tok/s mesuré, Go lus par token) → bande passante effective (Go/s), médiane."""
    vals = [t * g for t, g in samples if t and g]
    return round(statistics.median(vals), 1) if vals else None


def fit(size_gb: float, machine: dict, available_gb: float) -> dict:
    vram = (machine.get("vram_total") or 0) / GB if machine.get("dedicated_gpu") else 0
    if vram and size_gb <= vram * 0.95:
        mode, label = "gpu", "100 % GPU"
    elif vram:
        mode, label = (
            "partiel",
            T(f"spills to RAM ({vram:.0f} GB VRAM)", f"déborde en RAM ({vram:.0f} Go de VRAM)"),
        )
    else:
        mode, label = "cpu", T("in RAM (no dedicated GPU)", "en RAM (pas de GPU dédié)")
    fits = size_gb <= available_gb * RAM_MARGIN + (vram if mode != "cpu" else 0)
    return {"mode": mode, "label": label, "fits": fits}


# --- données mesurées ------------------------------------------------------------------------


def measured_models(db) -> dict[str, dict]:
    """Par modèle : débit médian et taille en mémoire mesurés (combats en relais uniquement)."""
    import json

    acc: dict[str, dict] = {}
    for r in db._x(
        "SELECT e.model, e.metrics, e.hardware FROM entries e JOIN fights f ON f.id=e.fight_id"
        " WHERE e.status='termine' AND COALESCE(f.mode,'') != 'parallele'"
    ).fetchall():
        m = json.loads(r["metrics"] or "{}")
        h = json.loads(r["hardware"] or "{}")
        a = acc.setdefault(r["model"], {"tok_s": [], "size": []})
        if m.get("tok_s"):
            a["tok_s"].append(m["tok_s"])
        if (h.get("placement") or {}).get("size"):
            a["size"].append(h["placement"]["size"] / GB)
    return {
        k: {
            "tok_s": round(statistics.median(v["tok_s"]), 1) if v["tok_s"] else None,
            "size_gb": round(statistics.median(v["size"]), 2) if v["size"] else None,
            "runs": len(v["tok_s"]),
        }
        for k, v in acc.items()
    }


def pack_scores(db) -> dict[str, dict[str, dict]]:
    """catégorie → modèle → {score moyen, épreuves} sur toutes les épreuves jugées."""
    out: dict[str, dict[str, dict]] = {}
    for r in db._x(
        "SELECT f.category, e.model, e.score FROM entries e JOIN fights f ON f.id=e.fight_id"
        " WHERE e.score IS NOT NULL"
    ).fetchall():
        d = out.setdefault(r["category"], {}).setdefault(r["model"], {"sum": 0.0, "n": 0})
        d["sum"] += r["score"]
        d["n"] += 1
    return {
        c: {m: {"score": round(v["sum"] / v["n"], 3), "epreuves": v["n"]} for m, v in ms.items()}
        for c, ms in out.items()
    }


# --- le conseil ------------------------------------------------------------------------------


def usage_verdicts(db, models: dict[str, dict]) -> list[dict]:
    """Pour chaque usage : le modèle à garder, la source de la décision et les chiffres."""
    scores = pack_scores(db)
    votes_by_cat = {c: compute(db.votes("votes"), c)[0] for c in USAGES}
    speed_by_cat = {c: compute(db.votes("auto"), c)[0] for c in USAGES}
    out = []
    for cat, pair in USAGES.items():
        v = {"usage": cat, "label": T(*pair), "keep": None, "source": None, "why": "", "fast": None}
        sc = scores.get(cat, {})
        if sc:
            best = sorted(
                sc.items(),
                key=lambda kv: (-kv[1]["score"], -(models.get(kv[0], {}).get("tok_s") or 0)),
            )
            name, s = best[0]
            v.update(keep=name, source="packs", score=s["score"], epreuves=s["epreuves"])
            v["why"] = T(
                f"{s['score']:.0%} on graded tasks ({s['epreuves']} tasks)",
                f"{s['score']:.0%} aux épreuves jugées ({s['epreuves']} épreuves)",
            )
            v["ranking"] = [
                {"model": m, "score": d["score"], "tok_s": models.get(m, {}).get("tok_s")}
                for m, d in best
            ]
        elif votes_by_cat[cat]:
            r = votes_by_cat[cat][0]
            v.update(
                keep=r.model,
                source="votes",
                why=T(
                    f"ELO {round(r.elo)} over {r.duels} voted duels",
                    f"ELO {round(r.elo)} sur {r.duels} duels votés",
                ),
            )
        elif speed_by_cat[cat]:
            r = speed_by_cat[cat][0]
            v.update(
                keep=r.model,
                source="vitesse",
                why=T(
                    "fastest in your fights (quality not measured)",
                    "le plus rapide de tes combats (qualité non mesurée)",
                ),
            )
        # Alternative rapide : parmi les modèles à ≥ 90 % du meilleur score, le plus rapide.
        if v.get("ranking"):
            top = v["ranking"][0]["score"]
            ok = [x for x in v["ranking"] if x["score"] >= top * 0.9 and x["tok_s"]]
            fastest = max(ok, key=lambda x: x["tok_s"]) if ok else None
            if fastest and fastest["model"] != v["keep"]:
                v["fast"] = {
                    "model": fastest["model"],
                    "score": fastest["score"],
                    "tok_s": fastest["tok_s"],
                    "speedup": round(
                        fastest["tok_s"]
                        / (models.get(v["keep"], {}).get("tok_s") or fastest["tok_s"]),
                        1,
                    ),
                }
        out.append(v)
    return out


def advise(db, machine: dict, installed: list[dict], available_bytes: int) -> dict:
    measured = measured_models(db)
    available_gb = available_bytes / GB
    # Bande passante effective calibrée sur les mesures de cette machine.
    samples = []
    by_ref = {m["ref"]: m for m in installed}
    for ref, mm in measured.items():
        info = by_ref.get(ref)
        if not (info and mm["tok_s"]):
            continue
        p = params_billions(info.get("parameter_size"))
        # Taille mesurée par Ollama, sinon estimée (moteurs compatibles OpenAI).
        size = mm["size_gb"] or (estimate_size_gb(p, info.get("quantization")) if p else None)
        if size:
            samples.append(
                (mm["tok_s"], bytes_per_token_gb(size, p, active_params(info["name"], p)))
            )
    bw = calibrate_bandwidth(samples)

    models = []
    for m in installed:
        p = params_billions(m.get("parameter_size"))
        mm = measured.get(m["ref"], {})
        size = mm.get("size_gb") or (estimate_size_gb(p, m.get("quantization")) if p else None)
        act = active_params(m["name"], p)
        est = round(bw / bytes_per_token_gb(size, p, act), 1) if bw and size else None
        models.append(
            {
                "ref": m["ref"],
                "params_b": p,
                "active_b": act if act != p else None,
                "quant": m.get("quantization"),
                "size_gb": round(size, 2) if size else None,
                "size_source": "measured" if mm.get("size_gb") else "estimated",
                "tok_s": mm.get("tok_s") or est,
                "tok_s_source": "measured" if mm.get("tok_s") else "estimated",
                "runs": mm.get("runs", 0),
                **({"fit": fit(size, machine, available_gb + size)} if size else {}),
            }
        )
    by_model = {m["ref"]: m for m in models}
    verdicts = usage_verdicts(db, by_model)
    installed_names = {m["name"] for m in installed}

    suggestions = []
    for c in CATALOGUE:
        if c["tag"] in installed_names:
            continue
        size = estimate_size_gb(c["params_b"], c["quant"])
        act = active_params(c["tag"], c["params_b"], c.get("active_b"))
        f = fit(size, machine, available_gb)
        if not f["fits"]:
            continue
        est = round(bw / bytes_per_token_gb(size, c["params_b"], act), 1) if bw else None
        suggestions.append(
            {
                **c,
                "size_gb": round(size, 1),
                "tok_s_est": est,
                "fit": f,
                "pull": f"ollama pull {c['tag']}",
            }
        )
    # Les plus utiles d'abord : couvre un usage où tu n'as pas encore de bon modèle, puis débit.
    weak = {v["usage"] for v in verdicts if v["source"] != "packs" or (v.get("score") or 0) < 0.9}
    suggestions.sort(key=lambda s: (-len(weak & set(s["usages"])), -(s["tok_s_est"] or 0)))

    return {
        "machine": machine,
        "available_gb": round(available_gb, 1),
        "bandwidth_gbs": bw,
        "verdicts": verdicts,
        "models": sorted(models, key=lambda m: -(m["tok_s"] or 0)),
        "suggestions": suggestions[:8],
    }


def gpu_compare(models: list[dict], current_bw: float | None) -> list[dict]:
    """Pour chaque GPU de référence : ce qui tient à 100 % en VRAM et le débit estimé.

    Porte sur tes modèles installés et sur tout le catalogue, y compris ce qui ne tient pas
    aujourd'hui dans ta RAM : c'est justement ce qu'un GPU pourrait débloquer.
    """
    pool = [
        {
            "ref": m["ref"],
            "size_gb": m["size_gb"],
            "params_b": m["params_b"],
            "active_b": m.get("active_b") or m["params_b"],
            "tok_s_now": m["tok_s"],
            "installed": True,
        }
        for m in models
        if m.get("size_gb")
    ]
    names = {m["ref"].split("/", 1)[-1] for m in pool}
    for c in CATALOGUE:
        if c["tag"] in names:
            continue
        size = estimate_size_gb(c["params_b"], c["quant"])
        act = active_params(c["tag"], c["params_b"], c.get("active_b"))
        per_tok = bytes_per_token_gb(size, c["params_b"], act)
        pool.append(
            {
                "ref": c["tag"],
                "size_gb": round(size, 1),
                "params_b": c["params_b"],
                "active_b": act,
                "tok_s_now": round(current_bw / per_tok, 1) if current_bw else None,
                "installed": False,
            }
        )
    out = []
    for g in GPUS:
        bw = g["bw_gbs"] * GPU_EFFICIENCY
        rows = []
        for m in pool:
            fits = m["size_gb"] <= g["vram_go"] * 0.95
            est = round(bw / bytes_per_token_gb(m["size_gb"], m["params_b"], m["active_b"]), 1)
            rows.append(
                {
                    **m,
                    "fits": fits,
                    "tok_s_gpu": est if fits else None,
                    "speedup": round(est / m["tok_s_now"], 1) if fits and m["tok_s_now"] else None,
                }
            )
        fitting = [r for r in rows if r["fits"]]
        biggest = max(fitting, key=lambda r: r["params_b"] or 0, default=None)
        speedups = [r["speedup"] for r in rows if r["speedup"] and r["installed"]]
        out.append(
            {
                **g,
                "bw_effective": round(bw),
                "vs_now": round(bw / current_bw, 1) if current_bw else None,
                "median_speedup": round(statistics.median(speedups), 1) if speedups else None,
                "fits": len(fitting),
                "biggest": biggest["ref"] if biggest else None,
                "models": rows,
            }
        )
    return out


def machines_compare(db) -> dict:
    """Machines réellement mesurées (base locale + imports) : débit médian par modèle et machine."""
    import json

    machines = {
        r["id"]: json.loads(r["profile"])
        for r in db._x("SELECT id, profile FROM machines").fetchall()
    }
    acc: dict[tuple[str, str], list[float]] = {}
    for r in db._x(
        "SELECT f.machine_id, e.model, e.metrics FROM entries e JOIN fights f ON f.id=e.fight_id"
        " WHERE e.status='termine' AND f.machine_id IS NOT NULL"
        " AND COALESCE(f.mode,'') != 'parallele'"
    ).fetchall():
        t = json.loads(r["metrics"] or "{}").get("tok_s")
        if t:
            acc.setdefault((r["machine_id"], r["model"]), []).append(t)
    table: dict[str, dict[str, float]] = {}
    for (mid, model), v in acc.items():
        table.setdefault(model, {})[mid] = round(statistics.median(v), 1)
    return {
        "machines": [
            {"id": k, "cpu": p.get("cpu"), "ram_total": p.get("ram_total"),
             "gpus": [g.get("name") for g in p.get("gpus", [])],
             "dedicated_gpu": p.get("dedicated_gpu")}
            for k, p in machines.items()
        ],
        "models": [{"model": m, "tok_s": per} for m, per in sorted(table.items())],
    }  # fmt: skip


def export_results(db) -> dict:
    """Machines, combats finis et participants (sans timelines), à importer ailleurs."""
    import json

    fights = [
        dict(r)
        for r in db._x(
            "SELECT id, prompt, system, options, mode_requested, mode, status, machine_id,"
            " created_at, category, pack_run_id, epreuve FROM fights"
            " WHERE status IN ('termine','erreur')"
        ).fetchall()
    ]
    ids = [f["id"] for f in fights]
    entries = [
        dict(r)
        for r in db._x(
            "SELECT fight_id, slot, model, status, text_hash, metrics, hardware, score FROM entries"
        ).fetchall()
        if r["fight_id"] in set(ids)
    ]
    machines = [dict(r) for r in db._x("SELECT * FROM machines").fetchall()]
    for coll in (fights, entries, machines):
        for row in coll:
            for k in ("options", "metrics", "hardware", "profile"):
                if isinstance(row.get(k), str):
                    row[k] = json.loads(row[k])
    return {
        "format": "colisee-export/1",
        "machines": machines,
        "fights": fights,
        "entries": entries,
    }


def import_results(db, data: dict) -> dict:
    """Ajoute les machines et combats d'un export (ceux déjà présents sont ignorés)."""
    import json

    if data.get("format") != "colisee-export/1":
        raise ValueError("format d'export inconnu")
    added = {"machines": 0, "fights": 0}
    for m in data["machines"]:
        if not db.get_machine(m["id"]):
            db.upsert_machine(m["profile"])
            added["machines"] += 1
    known = {r["id"] for r in db._x("SELECT id FROM fights").fetchall()}
    by_fight: dict[str, list] = {}
    for e in data["entries"]:
        by_fight.setdefault(e["fight_id"], []).append(e)
    for f in data["fights"]:
        if f["id"] in known:
            continue
        db._x(
            "INSERT INTO fights(id, prompt, system, options, mode_requested, mode, status,"
            " machine_id, created_at, category, pack_run_id, epreuve)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (f["id"], f["prompt"], f["system"], json.dumps(f["options"]), f["mode_requested"],
             f["mode"], f["status"], f["machine_id"], f["created_at"],
             f.get("category") or "general", None, f.get("epreuve")),
        )  # fmt: skip
        for e in by_fight.get(f["id"], []):
            db._x(
                "INSERT INTO entries(fight_id, slot, model, status, text_hash, metrics, hardware,"
                " score) VALUES (?,?,?,?,?,?,?,?)",
                (e["fight_id"], e["slot"], e["model"], e["status"], e["text_hash"],
                 json.dumps(e["metrics"]), json.dumps(e["hardware"]), e.get("score")),
            )  # fmt: skip
        added["fights"] += 1
    return added


def gpu_verdict(gpus: list[dict]) -> list[dict]:
    """Par palier de VRAM : la carte la plus véloce, ce qu'elle apporte, en une phrase."""
    tiers: dict[int, dict] = {}
    for g in gpus:
        best = tiers.get(g["vram_go"])
        if best is None or g["bw_gbs"] > best["bw_gbs"]:
            tiers[g["vram_go"]] = g
    out = []
    for vram, g in sorted(tiers.items()):
        new = [m["ref"] for m in g["models"] if m["fits"] and not m["installed"]]
        out.append(
            {
                "vram_go": vram,
                "gpu": g["nom"],
                "speedup": g["median_speedup"],
                "biggest": g["biggest"],
                "text": (
                    T(
                        f"{vram} GB ({g['nom']}): your models ×{g['median_speedup'] or '?'} faster, "
                        f"up to {g['biggest']} in VRAM ({len(new)} catalogue models)",
                        f"{vram} Go ({g['nom']}) : tes modèles ×{g['median_speedup'] or '?'} plus "
                        f"rapides, jusqu'à {g['biggest']} en VRAM ({len(new)} modèles du catalogue)",
                    )
                ),
            }
        )
    return out
