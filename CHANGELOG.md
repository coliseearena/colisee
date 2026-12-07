# Changelog

## 1.1.1 — 2026-12-07

- **Community leaderboard on colisee.dev**: results are sent to `https://colisee.dev` by default
  (`/leaderboard` for the page, `/api/v1/*` for the API); the old `colisee.guardianiq.cloud`
  address is gone.
- The documentation site (`site/`) is actually shipped: the v1.1.0 tag missed it because of an
  inherited `.gitignore` rule.
- Share cards link to `https://colisee.dev` by default (`COLISEE_LINK` overrides it, empty hides it).
- Published image: `ghcr.io/coliseearena/colisee` (amd64 + arm64), built by GitHub Actions on every tag;
  the source is public at https://github.com/coliseearena/colisee.
- Docs and READMEs say "up to 6 models" everywhere (fights already allowed 6 since 1.1.0).

## 1.1.0 — 2026-11-24

- **English first**, French on demand: web UI toggle (EN/FR), `COLISEE_LANG=fr` for the CLI,
  `X-Colisee-Lang` / `Accept-Language` for the API. English command names (`advice`, `share`,
  `community`, `--mode relay`…) with the French ones kept as aliases.
- **New look**: light (default), dark and custom themes with your accent colour; self-hosted Inter
  and JetBrains Mono; centred layout; reworked for phones.
- **Fight settings** in the UI, CLI and API: top-k, top-p, repeat penalty, context size, reasoning,
  mode, plus temperature, seed and max tokens; remembered between fights. Fights of up to 6 models.
- **Models page**: download Ollama models with live progress, delete them after confirmation.
- **English packs**: `python-code`, `json-extraction`, `summary`, `tool-calling`; packs accept
  English keys (`title`, `tasks`, `grader`, `criteria`…).
- **Documentation site** (`site/`, served at `/docs/`): presentation, demo video, tour of the app,
  every command with examples, settings, packs, API, privacy, FAQ. The community collector serves it
  as its home page and moves the leaderboard to `/leaderboard`.
- Share cards follow the current theme.


## 1.0.0 — 2026-11-23

First complete version (notes in French).

- **Moteurs** : Ollama et toute API compatible OpenAI (LM Studio, llama.cpp server, vLLM), découverte
  automatique, streaming unifié (contenu et réflexion), Ollama de l'hôte trouvé seul depuis Docker.
- **Mesures** : 1er token, tok/s, chargement ; capteurs CPU, RAM, GPU (nvidia-smi, sysfs amdgpu),
  placement GPU / partiel / CPU ; profil machine.
- **Combats** : 2 à 4 modèles, réglages imposés (température 0, seed 42), mode relais ou parallèle
  (relais d'office sans GPU dédié), file, annulation, reprise, résultats reproductibles.
- **Arène web** : course en direct puis rejouée côte à côte à vitesse réelle, jauges, couronne,
  plein écran, mobile.
- **Vote à l'aveugle** (facultatif) et deux classements : Colisée (vitesse, et score quand une
  épreuve est jugée) et le tien (ELO par catégorie).
- **Packs d'épreuves** : code-python, extraction-json, francais, resume, outils ; juges
  déterministes (tests en bac à sable Docker, schéma JSON, critères) ; format YAML ouvert.
- **Conseil** : quel modèle garder pour quel usage, ce qui tient en mémoire, quoi télécharger,
  simulation de GPU, comparaison de machines (export/import).
- **Partage** : carte PNG 1200×675 ; envoi anonyme au classement communautaire par matériel, sur
  accord explicite, avec aperçu complet de ce qui part.
- **Installation** : image Docker, mode démo avec de vrais combats enregistrés, docs (démarrage,
  packs, API).
