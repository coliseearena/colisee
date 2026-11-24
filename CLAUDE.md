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
- Dépôt : Gitea yao/colisee. ENGLISH FIRST (UI, CLI, API, docs, commits) avec bascule FR : tout texte visible
  passe par `T(en, fr)` (Python, `i18n.py`) ou `t(en, fr)` / `tr()` (web, `i18n.tsx`).
- Thèmes : variables CSS `--c-*` (light / dark / custom) ; classes Tailwind `bg-surface`, `text-muted`, `text-accent`…
- Docs : `site/` (statique, bilingue, servie sur `/docs/` et en page d'accueil du collecteur).
- Service Samson : `systemctl --user restart colisee` après un build du web.

## Workflow
Enchaîner les étapes de la roadmap, tester, ne cocher dans l'artefact que ce qui est vérifié, pousser sur Gitea.
