"""Point d'entrée en ligne de commande : `colisee serve`, `colisee version`."""

import argparse
import os
from pathlib import Path

from colisee_engine import __version__


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="colisee", description="L'arène des modèles locaux.")
    sub = parser.add_subparsers(dest="cmd", required=True)
    serve = sub.add_parser("serve", help="lance l'API et l'interface web")
    serve.add_argument("--host", default=os.environ.get("COLISEE_HOST", "127.0.0.1"))
    serve.add_argument("--port", type=int, default=int(os.environ.get("COLISEE_PORT", "8098")))
    serve.add_argument("--web", type=Path, default=os.environ.get("COLISEE_WEB_DIR"))
    sub.add_parser("version", help="affiche la version")
    args = parser.parse_args(argv)

    if args.cmd == "version":
        print(f"colisee {__version__}")
        return 0

    import uvicorn

    from colisee_engine.app import create_app

    uvicorn.run(create_app(args.web), host=args.host, port=args.port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
