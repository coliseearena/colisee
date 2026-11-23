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

    reg = Registry.from_env()
    conn, model = reg.resolve(a.model)
    opts = GenOptions(a.temperature, a.seed, a.max_tokens)
    try:
        async for item in conn.stream(model, a.prompt, opts):
            if isinstance(item, Chunk):
                if item.kind == "content" or a.show_reasoning:
                    sys.stdout.write(item.text)
                    sys.stdout.flush()
            elif isinstance(item, Done):
                m = item.metrics
                if a.json:
                    print(json.dumps({"model": f"{conn.name}/{model}", **m.to_dict()}))
                else:
                    print(
                        f"\n\n— {conn.name}/{model} · 1er token {_fmt(m.ttft_s, 's')}"
                        f" · {_fmt(m.tok_s, 'tok/s', 1)} ({m.tokens} tokens, {m.tokens_source})"
                        f" · chargement {_fmt(m.load_s, 's')} · total {_fmt(m.total_s, 's')}"
                        f" · serveur {_fmt(m.server_tok_s, 'tok/s', 1)}",
                        file=sys.stderr,
                    )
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
    sub.add_parser("version", help="affiche la version")
    args = parser.parse_args(argv)

    if args.cmd == "version":
        print(f"colisee {__version__}")
        return 0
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
