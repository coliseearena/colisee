# Colisée

**The arena for local models.** Give a task to 2 to 6 local models and watch them race side by side
on your own machine. Real tests grade the answers, you can vote blind, and Colisée tells you which
model to keep for what — with the numbers to back it. 100 % local. [Français](README.fr.md) · [colisee.dev](https://colisee.dev)

![Colisée: three local models race on the same task, names hidden, then the winner is crowned](site/assets/arena.gif)

```bash
docker run -d --name colisee --network host -v colisee:/data ghcr.io/coliseearena/colisee   # → http://127.0.0.1:8098
```

Colisée finds your Ollama on its own (LM Studio, llama.cpp server and vLLM work too). No engine yet?
`docker run --rm -p 8098:8098 -e COLISEE_DEMO=1 ghcr.io/coliseearena/colisee` opens a demo with real recorded fights.

**Full documentation** — presentation, tour of the app, every terminal command with examples,
settings, test packs, API, privacy: [`site/index.html`](site/index.html), served by every instance
at **`/docs/`**.

## Why

Public leaderboards are measured on big GPUs, at full precision, on tasks that are not yours. The
question that matters is: *which model is worth it on my machine, for my use?* Colisée answers it on
your hardware, with identical settings for every model, deterministic graders (unit tests in a
network-less sandbox, JSON schemas, text criteria) or your blind vote. No model ever grades another.

## Highlights

- **Arena**: live race, then a side-by-side replay at real speed; tok/s, memory and time gauges.
- **Fight settings**: temperature, seed, max tokens, top-k, top-p, repeat penalty, context size,
  reasoning on/off, relay or parallel — the same for every contender, reproducible by default.
- **Test packs**: `python-code`, `json-extraction`, `summary`, `tool-calling` (+ French packs);
  write your own in YAML.
- **Two rankings**: Colisée's (grades, then speed) and yours (blind votes), ELO per category.
- **Advice**: which model to keep per use case, what fits your memory, what to download, what a GPU
  would change.
- **Models**: download (live progress) and delete Ollama models from the UI.
- **Share**: a 1200×675 result card; an opt-in, anonymous hardware leaderboard.
- **English and French** (UI toggle, `COLISEE_LANG=fr` for the CLI); light, dark and custom themes.

## Terminal

```bash
colisee models                                   # engines and installed models
colisee fight -m ollama/qwen3.5:4b -m ollama/granite4:7b-a1b-h --no-think "Explain a mutex."
colisee pack run python-code -m … -m …           # a whole pack, unattended
colisee advice --gpu                             # what to keep, what a GPU would change
colisee -h                                       # everything else
```

## Repository

```
engine/   Python engine (FastAPI): connectors, sensors, fights, graders, ELO, advice
web/      web UI (Vite + React + Tailwind), served by the engine
packs/    test packs (YAML)
site/     documentation and landing page (static, bilingual)
```

Development: `python3 -m venv .venv && .venv/bin/pip install -e "engine[dev]"`, then
`(cd web && npm ci && npm run build)` and `.venv/bin/colisee serve --web web/dist`.
Tests: `.venv/bin/pytest`. Licence: Apache-2.0. See [CHANGELOG](CHANGELOG.md).
