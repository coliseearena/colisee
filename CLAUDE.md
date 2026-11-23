# Colisée — contexte projet

L'arène des modèles locaux. Fiche produit et roadmap (10 étapes, cases à cocher) :
https://claude.ai/artifact/MVtYvp8qokp2xvmDeiQWbR (onglet Colisée).

## Conventions
- Monorepo : `engine/` (Python 3.12, FastAPI, paquet `colisee_engine`), `web/` (Vite + React + Tailwind v4),
  `packs/` (YAML), `docs/`.
- Le moteur sert `web/dist` : une seule image Docker à la fin.
- Port de dev et de prod : 8098 (Samson). Ollama natif sur Samson : http://127.0.0.1:11434.
- Lint : `ruff check . && ruff format --check .` ; tests : `pytest` (depuis la racine, venv `.venv`).
- CI : `.gitea/workflows/ci.yml` (runner `gitea-runner` sur Samson).
- Dépôt : Gitea yao/colisee. Textes, commits et UI en français.

## Workflow
Enchaîner les étapes de la roadmap, tester, ne cocher dans l'artefact que ce qui est vérifié, pousser sur Gitea.
