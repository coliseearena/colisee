# Test packs

A pack is a YAML file. Colisée reads the ones in this folder, in `COLISEE_PACKS_DIR`, and in
`~/.local/share/colisee/packs` (yours). Run one with `colisee pack run <id> -m … -m …` or from the
Arena page; validate one with `colisee pack check my-pack.yaml`.

```yaml
pack: my-pack                  # unique id
title: My pack
description: What it measures.
lang: en                       # language of the prompts
category: code                 # general | code | summary | french | tools
system: Shared instruction     # optional
options: {max_tokens: 400, think: false, temperature: 0, seed: 42}   # optional
tasks:
  - id: first
    prompt: The task.
    grader: …                  # optional: without a grader, only speed counts
    reference: An answer that must score 100 %   # optional, checked by `pack check` and CI
```

## Graders (deterministic, no model)

| type | checks | score |
|---|---|---|
| `tests` | the code in the answer (```python block) passes the tests, one `assert` per line, in a network-less Docker sandbox | passed / tests |
| `json` | valid JSON, matches `schema` (JSON Schema), `expected` values (`dotted.path: value`) | checks passed / checks |
| `criteria` | `exact` (one of the forms), `contains`, `not_contains`, `regex`, `min_words` / `max_words`, `language: en|fr` | criteria met / criteria |

On a graded task, Colisée's pick is the best score, then the fastest at equal score.

French keys from earlier versions are still accepted (`titre`, `categorie`, `systeme`, `epreuves`,
`juge`, `criteres`, `contient`, `absent`, `mots_max`, `mots_min`, `langue`, `attendu`).
