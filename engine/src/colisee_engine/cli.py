"""Ligne de commande : `colisee serve`, `colisee models`, `colisee run`, `colisee version`."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

from colisee_engine import __version__


def _fmt(v: float | None, unit: str, nd: int = 2) -> str:
    return "—" if v is None else f"{v:.{nd}f} {unit}"


def _gb(v: int | None) -> str:
    return "—" if v is None else f"{v / 1024**3:.2f} Go"


def _gpu_part(hw: dict) -> str:
    if not hw.get("gpu_present"):
        return "pas de GPU détecté"
    if hw.get("gpu_dedicated"):
        return f"pic VRAM {_gb(hw.get('vram_peak'))} (+{_gb(hw.get('vram_delta_peak'))})"
    return f"iGPU seul, pas de VRAM dédiée (GTT pic {_gb(hw.get('gtt_peak'))})"


def _hw_line(hw: dict | None) -> str:
    if not hw:
        return "matériel : —"
    pl = hw.get("placement") or {}
    where = {"gpu": "100 % GPU", "partiel": "PARTIEL, déborde en RAM", "cpu": "100 % CPU"}.get(
        pl.get("mode"), "placement inconnu"
    )
    parts = [
        f"{where}",
        f"modèle {_gb(pl.get('size'))} dont VRAM {_gb(pl.get('size_vram'))}" if pl else None,
        _gpu_part(hw),
        f"mémoire moteur {_gb(hw.get('engine_rss_peak'))}",
        f"RAM +{_gb(hw.get('ram_delta_peak'))}",
        f"CPU moy. {hw.get('cpu_avg_pct') or 0:.0f} % / pic {hw.get('cpu_peak_pct') or 0:.0f} %",
    ]
    return " · ".join(p for p in parts if p)


def _machine(save: bool) -> int:
    from colisee_engine.hardware import machine_profile, save_profile

    prof = machine_profile()
    print(json.dumps(prof, ensure_ascii=False, indent=2))
    if save:
        print(f"enregistré : {save_profile(prof)}", file=sys.stderr)
    return 0


def _table(f: dict) -> str:
    lines = [
        f"combat {f['id']} · {f['status']} · mode {f.get('mode') or '—'}"
        + (f" ({f['mode_reason']})" if f.get("mode_reason") else ""),
        f"{'':2} {'modèle':<28} {'statut':<9} {'tokens':>6} {'1er tok':>8} {'tok/s':>6} "
        f"{'fin':<7} empreinte",
    ]
    for e in f["entries"]:
        m = e.get("metrics") or {}
        lines.append(
            f"{e['slot']:2} {e['model']:<28} {e['status']:<9} {m.get('tokens', '—'):>6} "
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
                    f"{chr(13) if tty else ''}{ev['slot']} terminé : {m['tokens']} tokens, "
                    f"{_fmt(m.get('tok_s'), 'tok/s', 1)}{' ' * 20 if tty else ''}{end}"
                )
                if tty:
                    sys.stderr.write("\n")
            elif kind == "entry.error":
                print(f"\n{ev['slot']} en erreur : {ev['error']}", file=sys.stderr)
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
        mode=a.mode,
        think=False if a.no_think else None,
        category=a.cat,
    )

    async def go(arena, db):
        try:
            fid = arena.submit(spec)
        except ValueError as e:
            print(f"erreur : {e}", file=sys.stderr)
            return 2
        return await _follow(arena, fid)

    return await _arena(go)


async def _resume(fid: str) -> int:
    async def go(arena, db):
        if not arena.resume(fid):
            print("rien à reprendre (combat inconnu, en cours ou déjà terminé)", file=sys.stderr)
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
        print(f"{f['id']}  {f['status']:<10} {f.get('mode') or '—':<9} {f['models']}  « {prompt} »")
    return 0


def _show(fid: str, as_json: bool) -> int:
    f = _db().get_fight(fid)
    if f is None:
        print(f"combat inconnu : {fid}", file=sys.stderr)
        return 1
    print(json.dumps(f, ensure_ascii=False, indent=2) if as_json else _table(f))
    return 0


def _compare(a: str, b: str) -> int:
    from colisee_engine.fight import compare

    db = _db()
    fa, fb = db.get_fight(a), db.get_fight(b)
    if not fa or not fb:
        print("combat inconnu", file=sys.stderr)
        return 1
    rows = compare(fa, fb)
    for r in rows:
        print(
            f"{'identique' if r['identical'] else 'DIFFÉRENT':<10} {r['model']:<28}"
            f" {r['a']} {r['b']}"
        )
    same = all(r["identical"] for r in rows)
    print("→ combats identiques" if same else "→ les combats diffèrent")
    return 0 if same else 1


def _vote(fid: str, choice: str, category: str | None) -> int:
    from colisee_engine.elo import CATEGORIES, compute

    db = _db()
    f = db.get_fight(fid)
    if f is None:
        print(f"combat inconnu : {fid}", file=sys.stderr)
        return 1
    done = {e["slot"]: e["model"] for e in f["entries"] if e["status"] == "termine"}
    if len(done) < 2:
        print("il faut au moins 2 réponses terminées", file=sys.stderr)
        return 1
    c = choice.lower()
    outcome = {"egalite": "egalite", "=": "egalite", "mauvais": "tous_mauvais"}.get(c, "gagnant")
    slot = choice.upper() if outcome == "gagnant" else None
    if outcome == "gagnant" and slot not in done:
        print(f"choix attendu : {', '.join(done)}, egalite ou mauvais", file=sys.stderr)
        return 2
    category = category or f.get("category") or "general"
    if category not in CATEGORIES:
        print(f"catégorie attendue : {', '.join(CATEGORIES)}", file=sys.stderr)
        return 2
    db.set_vote(fid, outcome, slot, category)
    ranking, history = compute(db.votes(), category)
    vid = db.get_vote(fid)["id"]
    deltas = next(h["deltas"] for h in history if h["vote_id"] == vid)
    elo = {r.model: round(r.elo) for r in ranking}
    print(f"révélation ({category}) :")
    for s_, m in sorted(done.items()):
        mark = "👑" if s_ == slot else "  "
        print(f"{mark} {s_}  {m:<30} {deltas.get(m, 0):+6.1f}  → {elo.get(m)}")
    return 0


def _elo(category: str, source: str) -> int:
    from colisee_engine.elo import compute

    ranking, _ = compute(_db().votes(source), category)
    print("Classement Colisée (juge)" if source == "auto" else "Ton classement (votes)")
    if not ranking:
        print("rien pour l'instant" if source == "auto" else "aucun vote : colisee vote <id> <A|…>")
        return 0
    print(f"{'#':>2} {'modèle':<30} {'ELO':>5} {'duels':>5}  V/N/D   mauvais")
    for i, r in enumerate(ranking, 1):
        print(
            f"{i:>2} {r.model:<30} {round(r.elo):>5} {r.duels:>5}  "
            f"{r.wins}/{r.ties}/{r.losses}   {r.bad}"
        )
    return 0


def _duels(limit: int) -> int:
    votes = _db().votes()
    for v in reversed(votes[-limit:]):
        res = f"👑 {v['winner']}" if v["outcome"] == "gagnant" else v["outcome"].replace("_", " ")
        print(f"{v['fight_id']}  {v['category']:<9} {res:<36} « {v['prompt'][:40]} »")
    return 0


async def _judge(ids: list[str], all_: bool) -> int:
    from colisee_engine.connectors import Registry
    from colisee_engine.judge import judge_fight

    db, reg = _db(), Registry.from_env()
    targets = db.fights_without_verdict() if all_ else ids
    code = 0
    try:
        for fid in targets:
            f = db.get_fight(fid)
            if f is None:
                print(f"{fid} : combat inconnu", file=sys.stderr)
                code = 1
                continue
            db.set_verdict(fid, "en_cours")
            try:
                v = await judge_fight(reg, f)
            except Exception as e:
                db.set_verdict(fid, "erreur", error=str(e))
                print(f"{fid} : erreur du juge : {e}", file=sys.stderr)
                code = 1
                continue
            db.set_verdict(fid, "termine", error=None, **v)
            models = {e["slot"]: e["model"] for e in f["entries"]}
            res = f"👑 {models[v['winner_slot']]}" if v["winner_slot"] else v["outcome"]
            notes = " ".join(f"{models[s_]}={n:g}" for s_, n in v["scores"].items())
            print(f"{fid} [{v['judge']}] {res} · {notes}\n   {v['reason']}")
    finally:
        await reg.aclose()
    return code


async def _models(as_json: bool) -> int:
    from colisee_engine.connectors import Registry

    reg = Registry.from_env()
    try:
        found = await reg.discover()
    finally:
        await reg.aclose()
    if as_json:
        print(json.dumps(found, ensure_ascii=False, indent=2))
        return 0
    for b in found["backends"]:
        state = "en ligne" if b["online"] else "hors ligne"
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
    opts = GenOptions(a.temperature, a.seed, a.max_tokens)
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
                        f"\n\n— {conn.name}/{model} · 1er token {_fmt(m.ttft_s, 's')}"
                        f" · {_fmt(m.tok_s, 'tok/s', 1)} ({m.tokens} tokens, {m.tokens_source})"
                        f" · chargement {_fmt(m.load_s, 's')} · total {_fmt(m.total_s, 's')}"
                        f" · serveur {_fmt(m.server_tok_s, 'tok/s', 1)}",
                        file=sys.stderr,
                    )
                    print(f"— {_hw_line(item.hardware)}", file=sys.stderr)
    except ConnectorError as e:
        print(f"erreur : {e}", file=sys.stderr)
        return 1
    finally:
        await reg.aclose()
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="colisee", description="L'arène des modèles locaux.")
    sub = parser.add_subparsers(dest="cmd", required=True)
    serve = sub.add_parser("serve", help="lance l'API et l'interface web")
    serve.add_argument("--host", default=os.environ.get("COLISEE_HOST", "127.0.0.1"))
    serve.add_argument("--port", type=int, default=int(os.environ.get("COLISEE_PORT", "8098")))
    serve.add_argument("--web", type=Path, default=os.environ.get("COLISEE_WEB_DIR"))
    models = sub.add_parser("models", help="liste les moteurs et les modèles installés")
    models.add_argument("--json", action="store_true")
    run = sub.add_parser("run", help="fait passer un prompt à un modèle, en streaming")
    run.add_argument("-m", "--model", required=True, help="moteur/modèle, ex. ollama/qwen3.5:4b")
    run.add_argument("prompt")
    run.add_argument("--temperature", type=float)
    run.add_argument("--seed", type=int)
    run.add_argument("--max-tokens", type=int)
    run.add_argument("--show-reasoning", action="store_true", help="affiche aussi la réflexion")
    run.add_argument("--json", action="store_true", help="mesures finales en JSON")
    machine = sub.add_parser("machine", help="profil matériel de la machine")
    machine.add_argument(
        "--save", action="store_true", help="l'enregistre dans le dossier de données"
    )
    fight = sub.add_parser("fight", help="fait s'affronter 2 à 4 modèles sur un même prompt")
    fight.add_argument("-m", "--model", action="append", required=True, help="répéter 2 à 4 fois")
    fight.add_argument("prompt")
    fight.add_argument("--system")
    fight.add_argument("--cat", default="general", help="general, code, resume, francais, outils")
    fight.add_argument("--mode", default="auto", choices=["auto", "parallele", "relais"])
    fight.add_argument("--temperature", type=float, help="défaut 0")
    fight.add_argument("--seed", type=int, help="défaut 42")
    fight.add_argument("--max-tokens", type=int, help="défaut 512")
    fight.add_argument(
        "--no-think", action="store_true", help="désactive la réflexion (modèles qui pensent)"
    )
    fights = sub.add_parser("fights", help="derniers combats")
    fights.add_argument("-n", type=int, default=20)
    show = sub.add_parser("show", help="détail d'un combat")
    show.add_argument("id")
    show.add_argument("--json", action="store_true")
    resume = sub.add_parser("resume", help="reprend un combat annulé ou interrompu")
    resume.add_argument("id")
    cmp_ = sub.add_parser("compare", help="vérifie que deux combats ont donné les mêmes réponses")
    cmp_.add_argument("a")
    cmp_.add_argument("b")
    vote = sub.add_parser("vote", help="vote pour la meilleure réponse d'un combat")
    vote.add_argument("id")
    vote.add_argument("choice", help="A, B, C, D, egalite ou mauvais")
    vote.add_argument("--cat", help="general, code, resume, francais, outils")
    elo = sub.add_parser("elo", help="classement ELO (Colisée ou perso)")
    elo.add_argument("--cat", default="tous")
    elo.add_argument("--source", default="auto", choices=["auto", "votes"])
    jg = sub.add_parser("judge", help="fait juger des combats par le juge de Colisée")
    jg.add_argument("ids", nargs="*")
    jg.add_argument("--all", action="store_true", help="tous les combats pas encore jugés")
    duels = sub.add_parser("duels", help="historique des votes")
    duels.add_argument("-n", type=int, default=20)
    sub.add_parser("version", help="affiche la version")
    args = parser.parse_args(argv)

    if args.cmd == "version":
        print(f"colisee {__version__}")
        return 0
    if args.cmd == "fight":
        try:
            return asyncio.run(_fight(args))
        except KeyboardInterrupt:
            print("\ncombat annulé", file=sys.stderr)
            return 130
    if args.cmd == "vote":
        return _vote(args.id, args.choice, args.cat)
    if args.cmd == "elo":
        return _elo(args.cat, args.source)
    if args.cmd == "judge":
        return asyncio.run(_judge(args.ids, args.all))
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

    import uvicorn

    from colisee_engine.app import create_app

    uvicorn.run(create_app(args.web), host=args.host, port=args.port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
