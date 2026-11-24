# API HTTP

Tout est en JSON sous `/v1`, sans authentification. Le direct passe en SSE (`text/event-stream`).

| Méthode | Chemin | Rôle |
|---|---|---|
| GET | `/healthz` | santé |
| GET | `/v1/version` | version, mode démo, lien des cartes |
| GET | `/v1/machine` | profil matériel |
| GET | `/v1/models` | moteurs et modèles installés |
| POST | `/v1/run` | un passage d'un modèle, en SSE (`token`, `done`, `error`) |
| POST | `/v1/fights` | lancer un combat `{models, prompt, system?, temperature?, seed?, max_tokens?, mode?, think?, category?}` |
| GET | `/v1/fights` · `/v1/fights/{id}?timeline=true` | liste · détail (avec vote, verdict, machine) |
| GET | `/v1/fights/{id}/events` | direct du combat en SSE (`snapshot`, `entry.start`, `token`, `entry.done`, `fight.status`) |
| POST | `/v1/fights/{id}/cancel` · `/resume` | annuler · reprendre |
| GET | `/v1/fights/{a}/compare/{b}` | réponses identiques ? |
| POST · DELETE | `/v1/fights/{id}/vote` | voter `{outcome: gagnant\|egalite\|tous_mauvais\|delegue, slot?, category?}` · annuler |
| GET | `/v1/elo?source=auto\|votes&category=…` | classements |
| GET | `/v1/duels?source=…` | historique |
| GET | `/v1/packs` · `/v1/packs/{id}` | packs |
| POST | `/v1/packs/{id}/run` | lancer une série `{models, mode?}` |
| GET | `/v1/pack-runs` · `/v1/pack-runs/{id}` | séries et scores |
| GET | `/v1/conseil` · `/v1/conseil/gpu` | verdict par usage · simulation GPU |
| GET | `/v1/machines` | débits mesurés par machine |
| GET · POST | `/v1/export` · `/v1/import` | résultats d'une machine à l'autre |

Documentation interactive générée par FastAPI : `/docs`.
