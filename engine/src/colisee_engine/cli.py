"""Command line: `colisee serve`, `colisee fight`, `colisee pack run`, `colisee advice`…

English by default, French with `COLISEE_LANG=fr`.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

from colisee_engine import __version__
from colisee_engine.i18n import (
    CATEGORY_ALIASES,
    MODE_ALIASES,
    OUTCOME_ALIASES,
    STATUS_LABELS,
    T,
    label,
)


def _fmt(v: float | None, unit: str, nd: int = 2) -> str:
    return "—" if v is None else f"{v:.{nd}f} {unit}"


def _gb(v: int | None) -> str:
    return "—" if v is None else T(f"{v / 1024**3:.2f} GB", f"{v / 1024**3:.2f} Go")


def _gpu_part(hw: dict) -> str:
    if not hw.get("gpu_present"):
        return T("no GPU detected", "pas de GPU détecté")
    if hw.get("gpu_dedicated"):
        return (
            T("VRAM peak", "pic VRAM")
            + f" {_gb(hw.get('vram_peak'))} (+{_gb(hw.get('vram_delta_peak'))})"
        )
    return (
        T("iGPU only, no dedicated VRAM (GTT peak", "iGPU seul, pas de VRAM dédiée (GTT pic")
        + f" {_gb(hw.get('gtt_peak'))})"
    )


def _hw_line(hw: dict | None) -> str:
    if not hw:
        return T("hardware: —", "matériel : —")
    pl = hw.get("placement") or {}
    where = {
        "gpu": "100 % GPU",
        "partiel": T("PARTIAL, spills to RAM", "PARTIEL, déborde en RAM"),
        "cpu": "100 % CPU",
    }.get(pl.get("mode"), T("unknown placement", "placement inconnu"))
    parts = [
        f"{where}",
        T(
            f"model {_gb(pl.get('size'))}, VRAM {_gb(pl.get('size_vram'))}",
            f"modèle {_gb(pl.get('size'))} dont VRAM {_gb(pl.get('size_vram'))}",
        )
        if pl
        else None,
        _gpu_part(hw),
        T("engine memory", "mémoire moteur") + f" {_gb(hw.get('engine_rss_peak'))}",
        f"RAM +{_gb(hw.get('ram_delta_peak'))}",
        T("CPU avg", "CPU moy.")
        + f" {hw.get('cpu_avg_pct') or 0:.0f} % / "
        + T("peak", "pic")
        + f" {hw.get('cpu_peak_pct') or 0:.0f} %",
    ]
    return " · ".join(p for p in parts if p)


def _machine(save: bool) -> int:
    from colisee_engine.hardware import machine_profile, save_profile

    prof = machine_profile()
    print(json.dumps(prof, ensure_ascii=False, indent=2))
    if save:
        print(T("saved: ", "enregistré : ") + str(save_profile(prof)), file=sys.stderr)
    return 0


def _table(f: dict) -> str:
    lines = [
        T("fight", "combat")
        + f" {f['id']} · {label(STATUS_LABELS, f['status'])} · mode {f.get('mode') or '—'}"
        + (f" ({f['mode_reason']})" if f.get("mode_reason") else ""),
        f"{'':2} {T('model', 'modèle'):<28} {T('status', 'statut'):<9} {'tokens':>6} {T('1st tok', '1er tok'):>8} {'tok/s':>6} "
        f"{T('end', 'fin'):<7} {T('hash', 'empreinte')}",
    ]
    for e in f["entries"]:
        m = e.get("metrics") or {}
        lines.append(
            f"{e['slot']:2} {e['model']:<28} {label(STATUS_LABELS, e['status']):<9} {m.get('tokens', '—'):>6} "
            f"{_fmt(m.get('ttft_s'), 's'):>8} {_fmt(m.get('tok_s'), '', 1):>6} "
            f"{(m.get('finish_reason') or '—'):<7} {e.get('text_hash') or e.get('error') or '—'}"
        )
    return "\n".join(lines)


async def _arena(fn):
    from colisee_engine.connectors import Registry
    from colisee_engine.db import DB
    from colisee_engine.fight import Arena
    from colisee_engine.hardware import db_path

    reg, db = Registry.from_env(), DB(db_path())
    await reg.locate_ollama()
    arena = Arena(reg, db)
    await arena.start(recover=False)
    try:
        return await fn(arena, db)
    finally:
        await arena.stop()
        await reg.aclose()
        db.close()


async def _follow(arena, fid: str) -> int:
    """Avancement (tokens par participant), rafraîchi 4×/s au plus, puis tableau final.

    Hors terminal (pipe, fichier), une ligne par participant terminé seulement. Ctrl+C annule.
    """
    import time

    q = arena.subscribe(fid)
    counts: dict[str, int] = {}
    tty, last = sys.stderr.isatty(), 0.0
    try:
        while True:
            ev = await q.get()
            if ev is None:
                break
            kind = ev["event"]
            if kind == "fight.status" and ev.get("mode"):
                print(f"mode {ev['mode']} : {ev['reason']}", file=sys.stderr)
            elif kind == "token":
                counts[ev["slot"]] = counts.get(ev["slot"], 0) + 1
                if tty and time.monotonic() - last > 0.25:
                    last = time.monotonic()
                    bar = "  ".join(f"{s}:{n:>4}" for s, n in sorted(counts.items()))
                    sys.stderr.write(f"\r{bar}")
                    sys.stderr.flush()
            elif kind == "entry.done":
                m = ev["metrics"]
                end = "\n" if not tty else ""
                sys.stderr.write(
                    f"{chr(13) if tty else ''}{ev['slot']} "
                    + T("done", "terminé")
                    + f": {m['tokens']} tokens, "
                    f"{_fmt(m.get('tok_s'), 'tok/s', 1)}{' ' * 20 if tty else ''}{end}"
                )
                if tty:
                    sys.stderr.write("\n")
            elif kind == "entry.error":
                print(
                    f"\n{ev['slot']} " + T("error", "en erreur") + f": {ev['error']}",
                    file=sys.stderr,
                )
    except asyncio.CancelledError:
        await arena.cancel(fid)
        raise
    finally:
        arena.unsubscribe(fid, q)
    f = arena.db.get_fight(fid)
    print(_table(f))
    return 0 if f["status"] == "termine" else 1


async def _fight(a: argparse.Namespace) -> int:
    from colisee_engine.fight import FightSpec

    spec = FightSpec(
        models=a.model,
        prompt=a.prompt,
        system=a.system,
        temperature=a.temperature,
        seed=a.seed,
        max_tokens=a.max_tokens,
        mode=MODE_ALIASES.get(a.mode, a.mode),
        think=False if a.no_think else None,
        category=CATEGORY_ALIASES.get(a.cat, a.cat),
        top_k=a.top_k,
        top_p=a.top_p,
        repeat_penalty=a.repeat_penalty,
        num_ctx=a.num_ctx,
    )

    async def go(arena, db):
        try:
            fid = arena.submit(spec)
        except ValueError as e:
            print(T("error: ", "erreur : ") + str(e), file=sys.stderr)
            return 2
        return await _follow(arena, fid)

    return await _arena(go)


async def _resume(fid: str) -> int:
    async def go(arena, db):
        if not arena.resume(fid):
            print(
                T(
                    "nothing to resume (unknown, running or already finished fight)",
                    "rien à reprendre (combat inconnu, en cours ou déjà terminé)",
                ),
                file=sys.stderr,
            )
            return 1
        return await _follow(arena, fid)

    return await _arena(go)


def _db():
    from colisee_engine.db import DB
    from colisee_engine.hardware import db_path

    return DB(db_path())


def _fights(limit: int) -> int:
    for f in _db().list_fights(limit):
        prompt = f["prompt"].replace("\n", " ")[:40]
        print(
            f"{f['id']}  {label(STATUS_LABELS, f['status']):<11} {f.get('mode') or '—':<9} {f['models']}  “{prompt}”"
        )
    return 0


def _show(fid: str, as_json: bool) -> int:
    f = _db().get_fight(fid)
    if f is None:
        print(T("unknown fight: ", "combat inconnu : ") + fid, file=sys.stderr)
        return 1
    print(json.dumps(f, ensure_ascii=False, indent=2) if as_json else _table(f))
    return 0


def _compare(a: str, b: str) -> int:
    from colisee_engine.fight import compare

    db = _db()
    fa, fb = db.get_fight(a), db.get_fight(b)
    if not fa or not fb:
        print(T("unknown fight", "combat inconnu"), file=sys.stderr)
        return 1
    rows = compare(fa, fb)
    for r in rows:
        print(
            f"{T('same', 'identique') if r['identical'] else T('DIFFERENT', 'DIFFÉRENT'):<10} {r['model']:<28}"
            f" {r['a']} {r['b']}"
        )
    same = all(r["identical"] for r in rows)
    print(
        T("→ identical fights", "→ combats identiques")
        if same
        else T("→ the fights differ", "→ les combats diffèrent")
    )
    return 0 if same else 1


def _vote(fid: str, choice: str, category: str | None) -> int:
    from colisee_engine.elo import CATEGORIES, compute

    db = _db()
    f = db.get_fight(fid)
    if f is None:
        print(T("unknown fight: ", "combat inconnu : ") + fid, file=sys.stderr)
        return 1
    done = {e["slot"]: e["model"] for e in f["entries"] if e["status"] == "termine"}
    if len(done) < 2:
        print(
            T("at least 2 finished answers needed", "il faut au moins 2 réponses terminées"),
            file=sys.stderr,
        )
        return 1
    c = choice.lower()
    outcome = OUTCOME_ALIASES.get(c, "gagnant")
    slot = choice.upper() if outcome == "gagnant" else None
    if outcome == "gagnant" and slot not in done:
        print(
            T(
                f"expected: {', '.join(done)}, tie or bad",
                f"choix attendu : {', '.join(done)}, egalite ou mauvais",
            ),
            file=sys.stderr,
        )
        return 2
    category = CATEGORY_ALIASES.get(category or "", category) or f.get("category") or "general"
    if category not in CATEGORIES:
        print(
            T(
                "category expected: general, code, summary, french, tools",
                "catégorie attendue : general, code, resume, francais, outils",
            ),
            file=sys.stderr,
        )
        return 2
    db.set_vote(fid, outcome, slot, category)
    ranking, history = compute(db.votes(), category)
    vid = db.get_vote(fid)["id"]
    deltas = next(h["deltas"] for h in history if h["vote_id"] == vid)
    elo = {r.model: round(r.elo) for r in ranking}
    print(T(f"reveal ({category}):", f"révélation ({category}) :"))
    for s_, m in sorted(done.items()):
        mark = "👑" if s_ == slot else "  "
        print(f"{mark} {s_}  {m:<30} {deltas.get(m, 0):+6.1f}  → {elo.get(m)}")
    return 0


def _elo(category: str, source: str) -> int:
    from colisee_engine.elo import compute

    ranking, _ = compute(_db().votes(source), category)
    print(
        T(
            "Colisée ranking (speed, and score on graded tasks)",
            "Classement Colisée (rapidité, et score aux épreuves jugées)",
        )
        if source == "auto"
        else T("Your ranking (votes)", "Ton classement (votes)")
    )
    if not ranking:
        print(
            T("no finished fight", "aucun combat fini")
            if source == "auto"
            else T("no vote yet: colisee vote <id> <A|…>", "aucun vote : colisee vote <id> <A|…>")
        )
        return 0
    print(
        f"{'#':>2} {T('model', 'modèle'):<30} {'ELO':>5} {'duels':>5}  "
        + T("W/T/L   bad", "V/N/D   mauvais")
    )
    for i, r in enumerate(ranking, 1):
        print(
            f"{i:>2} {r.model:<30} {round(r.elo):>5} {r.duels:>5}  "
            f"{r.wins}/{r.ties}/{r.losses}   {r.bad}"
        )
    return 0


def _duels(limit: int) -> int:
    votes = _db().votes()
    for v in reversed(votes[-limit:]):
        res = (
            f"👑 {v['winner']}"
            if v["outcome"] == "gagnant"
            else {"egalite": T("tie", "égalité"), "tous_mauvais": T("all bad", "tous mauvais")}.get(
                v["outcome"], v["outcome"]
            )
        )
        print(f"{v['fight_id']}  {v['category']:<9} {res:<36} “{v['prompt'][:40]}”")
    return 0


def _cell(model: str, c: dict) -> str:
    score = "—" if c["score"] is None else f"{c['score']:.0%}"
    return f"{model.split('/')[-1]}={score}"


def _packs() -> int:
    from colisee_engine.packs import load_all, summary

    found, errors = load_all()
    for p in found.values():
        s_ = summary(p)
        print(
            f"{s_['id']:<18} {s_['epreuves']:>2} " + T("tasks", "épreuves") + "  "
            f"[{', '.join(s_['juges'])}]  {s_['titre']}  ({s_.get('lang', '?')})"
        )
    for e in errors:
        print(f"⚠ {e}", file=sys.stderr)
    return 1 if errors else 0


def _pack_check(path: str) -> int:
    """Validate a pack file and check that every `reference` scores 100 % with its grader."""
    from colisee_engine.graders import grade
    from colisee_engine.packs import PackError, load_file

    try:
        p = load_file(Path(path))
    except PackError as e:
        print(f"✗ {e}", file=sys.stderr)
        return 1
    code = 0
    for e in p["epreuves"]:
        if not e.get("juge"):
            print(
                f"  {e['id']:<16} " + T("no grader (speed only)", "sans juge (rapidité seulement)")
            )
        elif not e.get("reference"):
            print(
                f"  {e['id']:<16} "
                + T(
                    f"grader {e['juge']['type']}, no reference answer",
                    f"juge {e['juge']['type']}, pas de réponse de référence",
                )
            )
        else:
            g = grade(e["reference"], e["juge"])
            ok = g["score"] == 1
            code |= not ok
            print(
                f"{'  ' if ok else '✗ '}{e['id']:<16} "
                + T("reference", "référence")
                + f" {g['score']:.0%}"
            )
            for d in g["details"]:
                if not d["ok"]:
                    print(f"      ✗ {d['check']} {d['info']}")
    print(f"{'✓' if not code else '✗'} {p['pack']}: {len(p['epreuves'])} " + T("tasks", "épreuves"))
    return code


async def _pack_run(pid: str, models: list[str], mode: str) -> int:
    from colisee_engine.app import pack_run_report
    from colisee_engine.packs import load_all

    found, _ = load_all()
    if pid not in found:
        print(
            T(f"unknown pack: {pid} (see: colisee packs)", f"pack inconnu : {pid} (colisee packs)"),
            file=sys.stderr,
        )
        return 1

    async def go(arena, db):
        try:
            rid = arena.run_pack(found[pid], models, mode)
        except ValueError as e:
            print(T("error: ", "erreur : ") + str(e), file=sys.stderr)
            return 2
        rep = pack_run_report(db, rid)
        print(
            T(
                f"run {rid}: {rep['total']} tasks × {len(models)} models",
                f"série {rid} : {rep['total']} épreuves × {len(models)} modèles",
            ),
            file=sys.stderr,
        )
        for f in db.pack_run_fights(rid):
            await arena.wait(f["id"])
            while db.get_verdict(f["id"]) is None and db.get_fight(f["id"])["status"] == "termine":
                await asyncio.sleep(0.2)
            r = next(x for x in pack_run_report(db, rid)["epreuves"] if x["fight_id"] == f["id"])
            cells = "  ".join(_cell(m, c) for m, c in r["cells"].items())
            print(f"  {r['epreuve']:<14} {cells}", file=sys.stderr)
        rep = pack_run_report(db, rid)
        print(
            f"\n{rep['titre']} — "
            + T(f"score per model (run {rid})", f"score par modèle (série {rid})")
        )
        print(
            f"{'#':>2} {T('model', 'modèle'):<30} {'score':>6} {T('perfect', 'parfaites'):>9} {T('finish', 'arrivée'):>8} {'tok/s':>6}"
        )
        for i, r in enumerate(rep["ranking"], 1):
            sc = "—" if r["score"] is None else f"{r['score']:.0%}"
            arr = "—" if r["arrival_avg"] is None else f"{r['arrival_avg']:.1f} s"
            print(
                f"{i:>2} {r['model']:<30} {sc:>6} {r['perfect']:>4}/{r['graded']:<4} "
                f"{arr:>8} {r['tok_s_avg'] or '—':>6}"
            )
        return 0

    return await _arena(go)


async def _conseil(gpu: bool) -> int:
    import psutil

    from colisee_engine.advice import advise, gpu_compare, gpu_verdict
    from colisee_engine.connectors import Registry
    from colisee_engine.hardware import machine_profile

    reg = Registry.from_env()
    try:
        found = await reg.discover()
        available = psutil.virtual_memory().available
        for c in reg.connectors.values():
            if hasattr(c, "loaded_bytes"):
                available += await c.loaded_bytes()
    finally:
        await reg.aclose()
    a = advise(_db(), machine_profile(), found["models"], available)
    short = lambda r: r.split("/", 1)[-1] if r else "—"  # noqa: E731
    print(
        T(
            f"Machine: {a['machine']['cpu']} · {a['available_gb']} GB available · effective bandwidth {a['bandwidth_gbs'] or '?'} GB/s",
            f"Machine : {a['machine']['cpu']} · {a['available_gb']} Go disponibles · bande passante effective {a['bandwidth_gbs'] or '?'} Go/s",
        )
    )
    print(T("\nVerdict per use case", "\nVerdict par usage"))
    for v in a["verdicts"]:
        line = f"  {v['label']:<18} → {short(v['keep']) if v['keep'] else T('no data yet', 'pas encore de données')}"
        if v["keep"]:
            line += f"  ({v['why']})"
        print(line)
        if v.get("fast"):
            f = v["fast"]
            print(
                f"  {'':<18}   "
                + T("faster", "plus rapide")
                + f": {short(f['model'])}, {f['score']:.0%}, ×{f['speedup']}"
            )
    print(T("\nYour models", "\nTes modèles"))
    for m in a["models"]:
        where = m.get("fit", {}).get("label", "")
        print(f"  {short(m['ref']):<22} {m['size_gb'] or '?':>5} GB ({m['size_source']})"
              f"  {m['tok_s'] or '?':>5} tok/s ({m['tok_s_source']})  {where}")  # fmt: skip
    print(T("\nWorth trying (fits on your machine)", "\nÀ essayer (tient sur ta machine)"))
    for s_ in a["suggestions"]:
        print(f"  {s_['tag']:<22} {s_['size_gb']:>5} GB  ~{s_['tok_s_est'] or '?':>5} tok/s"
              f"  {', '.join(s_['usages'])}   → {s_['pull']}")  # fmt: skip
    if gpu:
        print(
            T(
                "\nWhat about a GPU? (estimates: VRAM, speed ×, biggest model that fits)",
                "\nEt avec un GPU ? (estimations : VRAM, débit ×, plus gros modèle qui tient)",
            )
        )
        gpus = gpu_compare(a["models"], a["bandwidth_gbs"])
        for g in gpus:
            print(
                f"  {g['nom']:<28} {g['vram_go']:>2} GB  ×{g['median_speedup'] or '?':<5}"
                + T(
                    f" {g['fits']:>2} models in VRAM, up to {short(g['biggest'])}",
                    f" {g['fits']:>2} modèles en VRAM, jusqu'à {short(g['biggest'])}",
                )
            )
        print(T("\nIf you buy a GPU (estimates)", "\nSi tu achètes un GPU (estimations)"))
        for v in gpu_verdict(gpus):
            print(f"  · {v['text']}")
    return 0


def _export(path: str) -> int:
    from colisee_engine.advice import export_results

    data = export_results(_db())
    Path(path).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    print(
        T(
            f"{len(data['fights'])} fights, {len(data['machines'])} machine(s) → {path}",
            f"{len(data['fights'])} combats, {len(data['machines'])} machine(s) → {path}",
        )
    )
    return 0


def _import(path: str) -> int:
    from colisee_engine.advice import import_results

    added = import_results(_db(), json.loads(Path(path).read_text(encoding="utf-8")))
    print(
        T(
            f"imported: {added['fights']} fights, {added['machines']} machine(s)",
            f"importé : {added['fights']} combats, {added['machines']} machine(s)",
        )
    )
    return 0


async def _partager(envoyer: bool, url: str | None) -> int:
    from colisee_engine.community import DEFAULT_URL, build_payload, send
    from colisee_engine.connectors import Registry
    from colisee_engine.hardware import machine_profile

    reg = Registry.from_env()
    try:
        await reg.locate_ollama()
        found = await reg.discover()
    finally:
        await reg.aclose()
    payload = build_payload(_db(), machine_profile(), found["models"])
    dest = url or os.environ.get("COLISEE_COMMUNITY_URL") or DEFAULT_URL
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    if not envoyer:
        print(
            T(
                f"\n(preview only) To send it to {dest}: colisee share --send",
                f"\n(aperçu seulement) Pour l'envoyer à {dest} : colisee share --send",
            ),
            file=sys.stderr,
        )
        return 0
    if not payload["modeles"]:
        print(
            T(
                "nothing to send: run a few fights first",
                "rien à envoyer : lance d'abord quelques combats",
            ),
            file=sys.stderr,
        )
        return 1
    print(send(payload, dest).get("message", T("sent", "envoyé")), file=sys.stderr)
    return 0


async def _models(as_json: bool) -> int:
    from colisee_engine.connectors import Registry

    reg = Registry.from_env()
    try:
        await reg.locate_ollama()
        found = await reg.discover()
    finally:
        await reg.aclose()
    if as_json:
        print(json.dumps(found, ensure_ascii=False, indent=2))
        return 0
    for b in found["backends"]:
        state = T("online", "en ligne") if b["online"] else T("offline", "hors ligne")
        print(f"[{b['name']}] {b['kind']} {b['url']} — {state}")
        for m in b.get("models", []):
            extra = " ".join(x for x in (m["parameter_size"], m["quantization"]) if x)
            print(f"  {m['ref']:<40} {extra}")
    return 0 if any(b["online"] for b in found["backends"]) else 1


async def _run(a: argparse.Namespace) -> int:
    from colisee_engine.connectors import Chunk, ConnectorError, Done, GenOptions, Registry
    from colisee_engine.measure import measured_stream

    reg = Registry.from_env()
    conn, model = reg.resolve(a.model)
    opts = GenOptions(
        a.temperature, a.seed, a.max_tokens, False if a.no_think else None,
        top_k=a.top_k, top_p=a.top_p, repeat_penalty=a.repeat_penalty, num_ctx=a.num_ctx,
    )  # fmt: skip
    try:
        async for item in measured_stream(conn, model, a.prompt, opts):
            if isinstance(item, Chunk):
                if item.kind == "content" or a.show_reasoning:
                    sys.stdout.write(item.text)
                    sys.stdout.flush()
            elif isinstance(item, Done):
                m = item.metrics
                if a.json:
                    out = {
                        "model": f"{conn.name}/{model}",
                        **m.to_dict(),
                        "hardware": item.hardware,
                    }
                    print(json.dumps(out))
                else:
                    print(
                        f"\n\n— {conn.name}/{model} · "
                        + T("1st token", "1er token")
                        + f" {_fmt(m.ttft_s, 's')}"
                        f" · {_fmt(m.tok_s, 'tok/s', 1)} ({m.tokens} tokens, {m.tokens_source})"
                        f" · "
                        + T("load", "chargement")
                        + f" {_fmt(m.load_s, 's')} · total {_fmt(m.total_s, 's')}"
                        f" · " + T("server", "serveur") + f" {_fmt(m.server_tok_s, 'tok/s', 1)}",
                        file=sys.stderr,
                    )
                    print(f"— {_hw_line(item.hardware)}", file=sys.stderr)
    except ConnectorError as e:
        print(T("error: ", "erreur : ") + str(e), file=sys.stderr)
        return 1
    finally:
        await reg.aclose()
    return 0


def _sampling(p: argparse.ArgumentParser) -> None:
    """Generation settings shared by `run` and `fight` (identical for every model of a fight)."""
    g = p.add_argument_group("sampling")
    g.add_argument("--temperature", type=float, help="default 0 in fights")
    g.add_argument("--seed", type=int, help="default 42 in fights")
    g.add_argument("--max-tokens", type=int, help="default 512 in fights")
    g.add_argument("--top-k", type=int)
    g.add_argument("--top-p", type=float)
    g.add_argument("--repeat-penalty", type=float)
    g.add_argument("--num-ctx", type=int, help="context size (Ollama)")
    g.add_argument("--no-think", action="store_true", help="disable reasoning (thinking models)")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="colisee",
        description=T("The arena for local models. Docs: colisee <command> -h",
                      "L'arène des modèles locaux. Aide : colisee <commande> -h"),
    )  # fmt: skip
    parser.add_argument("--version", action="version", version=f"colisee {__version__}")
    sub = parser.add_subparsers(dest="cmd", required=True, metavar="<command>")

    serve = sub.add_parser("serve", help="start the API and the web UI")
    serve.add_argument("--host", default=os.environ.get("COLISEE_HOST", "127.0.0.1"))
    serve.add_argument("--port", type=int, default=int(os.environ.get("COLISEE_PORT", "8098")))
    serve.add_argument("--web", type=Path, default=os.environ.get("COLISEE_WEB_DIR"))
    serve.add_argument(
        "--demo", action="store_true", help="demo mode: recorded fights, no engine needed"
    )

    models = sub.add_parser("models", help="list engines and installed models")
    models.add_argument("--json", action="store_true")

    run = sub.add_parser("run", help="send one prompt to one model, streamed, with metrics")
    run.add_argument("-m", "--model", required=True, help="engine/model, e.g. ollama/qwen3.5:4b")
    run.add_argument("prompt")
    _sampling(run)
    run.add_argument("--show-reasoning", action="store_true", help="also print the reasoning")
    run.add_argument("--json", action="store_true", help="final metrics as JSON")

    machine = sub.add_parser("machine", help="hardware profile of this machine")
    machine.add_argument("--save", action="store_true", help="save it in the data folder")

    fight = sub.add_parser("fight", help="2 to 6 models answer the same prompt")
    fight.add_argument("-m", "--model", action="append", required=True, help="repeat 2 to 6 times")
    fight.add_argument("prompt")
    fight.add_argument("--system", help="system prompt")
    fight.add_argument("--cat", default="general", help="general, code, summary, french, tools")
    fight.add_argument("--mode", default="auto", help="auto, relay, parallel")
    _sampling(fight)

    fights = sub.add_parser("fights", help="latest fights")
    fights.add_argument("-n", type=int, default=20)
    show = sub.add_parser("show", help="details of a fight")
    show.add_argument("id")
    show.add_argument("--json", action="store_true")
    resume = sub.add_parser("resume", help="resume a cancelled or interrupted fight")
    resume.add_argument("id")
    cmp_ = sub.add_parser("compare", help="check that two fights gave identical answers")
    cmp_.add_argument("a")
    cmp_.add_argument("b")

    vote = sub.add_parser("vote", help="vote for the best answer of a fight (blind)")
    vote.add_argument("id")
    vote.add_argument("choice", help="A…F, tie or bad")
    vote.add_argument("--cat", help="general, code, summary, french, tools")
    elo = sub.add_parser("elo", help="rankings: Colisée (auto) or yours (votes)")
    elo.add_argument(
        "--cat", default="tous", help="tous (all), general, code, summary, french, tools"
    )
    elo.add_argument("--source", default="auto", choices=["auto", "votes"])
    duels = sub.add_parser("duels", help="history of your votes")
    duels.add_argument("-n", type=int, default=20)

    sub.add_parser("packs", help="list test packs")
    pack = sub.add_parser("pack", help="run or check a test pack")
    psub = pack.add_subparsers(dest="pack_cmd", required=True, metavar="<run|check>")
    prun = psub.add_parser("run", help="run every task of a pack")
    prun.add_argument("id")
    prun.add_argument("-m", "--model", action="append", required=True, help="repeat 2 to 6 times")
    prun.add_argument("--mode", default="auto", help="auto, relay, parallel")
    pcheck = psub.add_parser("check", help="validate a pack file and its reference answers")
    pcheck.add_argument("file")

    adv = sub.add_parser(
        "advice", aliases=["conseil"], help="which model to keep for what, what to download"
    )
    adv.add_argument("--gpu", action="store_true", help="what would a GPU change? (estimates)")
    exp = sub.add_parser("export", help="export your results (to compare two machines)")
    exp.add_argument("file")
    imp = sub.add_parser("import", help="import results from another machine")
    imp.add_argument("file")
    share = sub.add_parser(
        "share",
        aliases=["partager"],
        help="preview (and send) anonymous results to the community leaderboard",
    )
    share.add_argument(
        "--send",
        "--envoyer",
        dest="send",
        action="store_true",
        help="really send (explicit consent)",
    )
    share.add_argument("--url", help="collector (default COLISEE_COMMUNITY_URL or the public one)")
    com = sub.add_parser(
        "community", aliases=["communaute"], help="run the community collector and public page"
    )
    com.add_argument("--host", default="127.0.0.1")
    com.add_argument("--port", type=int, default=8000)
    com.add_argument("--db", default=os.environ.get("COLISEE_COMMUNITY_DB"))
    dex = sub.add_parser("demo-export", help="(dev) export fights for demo mode")
    dex.add_argument("ids", nargs="*", help="fight ids")
    dex.add_argument("--serie", action="append", default=[], help="pack run id")
    sub.add_parser("version", help="print the version")
    args = parser.parse_args(argv)
    args.cmd = {"conseil": "advice", "partager": "share", "communaute": "community"}.get(
        args.cmd, args.cmd
    )

    if args.cmd == "version":
        print(f"colisee {__version__}")
        return 0
    if args.cmd == "fight":
        try:
            return asyncio.run(_fight(args))
        except KeyboardInterrupt:
            print(T("\nfight cancelled", "\ncombat annulé"), file=sys.stderr)
            return 130
    if args.cmd == "share":
        return asyncio.run(_partager(args.send, args.url))
    if args.cmd == "community":
        import uvicorn

        from colisee_engine.community import create_community_app
        from colisee_engine.hardware import data_dir

        db = args.db or str(data_dir() / "communaute.db")
        Path(db).parent.mkdir(parents=True, exist_ok=True)
        uvicorn.run(create_community_app(db), host=args.host, port=args.port, proxy_headers=True)
        return 0
    if args.cmd == "demo-export":
        from colisee_engine.demo import export_demo

        print(json.dumps(export_demo(_db(), args.ids, args.serie), ensure_ascii=False))
        return 0
    if args.cmd == "advice":
        return asyncio.run(_conseil(args.gpu))
    if args.cmd == "export":
        return _export(args.file)
    if args.cmd == "import":
        return _import(args.file)
    if args.cmd == "packs":
        return _packs()
    if args.cmd == "pack":
        if args.pack_cmd == "check":
            return _pack_check(args.file)
        return asyncio.run(_pack_run(args.id, args.model, MODE_ALIASES.get(args.mode, args.mode)))
    if args.cmd == "vote":
        return _vote(args.id, args.choice, args.cat)
    if args.cmd == "elo":
        return _elo(args.cat, args.source)
    if args.cmd == "duels":
        return _duels(args.n)
    if args.cmd == "resume":
        return asyncio.run(_resume(args.id))
    if args.cmd == "fights":
        return _fights(args.n)
    if args.cmd == "show":
        return _show(args.id, args.json)
    if args.cmd == "compare":
        return _compare(args.a, args.b)
    if args.cmd == "machine":
        return _machine(args.save)
    if args.cmd == "models":
        return asyncio.run(_models(args.json))
    if args.cmd == "run":
        return asyncio.run(_run(args))

    if args.demo:
        os.environ["COLISEE_DEMO"] = "1"

    import uvicorn

    from colisee_engine.app import create_app

    uvicorn.run(create_app(args.web), host=args.host, port=args.port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
