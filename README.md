# Colisée

**L'arène des modèles locaux.** Tu lances une tâche, jusqu'à 4 modèles s'affrontent en direct sur
ta machine, tu votes à l'aveugle, et Colisée te dit lequel garder pour quoi.

## Manifeste

1. Les classements publics mesurent du gros matériel, en pleine précision, sur des tâches qui ne sont pas les tiennes.
2. La seule question qui compte : **quel modèle vaut le coup sur *ma* machine, pour *mon* usage ?**
3. On ne juge pas sur des chiffres seuls : on regarde les modèles écrire, côte à côte, en direct.
4. On vote sans connaître les noms. Le nom d'un modèle ne doit pas influencer le verdict.
5. Chaque duel nourrit **ton** classement ELO, par catégorie : code, résumé, français, outils.
6. Quand c'est possible, un juge automatique note (tests unitaires, schéma JSON). Sinon, c'est toi.
7. On mesure ce que le modèle coûte à ta machine : tok/s, premier token, pic de VRAM, débordement en RAM.
8. On finit par une décision, pas un tableau : « garde X pour le code, Y pour le chat ».
9. Tout reste chez toi. Rien ne part sans ton accord explicite.
10. Une image Docker, un `docker run`, et l'arène est ouverte.

## Pourquoi pas bench-loop, ollama-benchmark ou promptfoo ?

| | Benchmarks CLI (ollama-benchmark, OMeter) | bench-loop | promptfoo | **Colisée** |
|---|---|---|---|---|
| Mesure tok/s et latence | ✓ | ✓ | partiel | ✓ |
| Tableau de bord | — | ✓ | ✓ | ✓ |
| Course en direct, côte à côte | — | — | — | **✓** |
| Vote à l'aveugle + ELO personnel | — | — | — | **✓** |
| Verdict par usage et « tient dans ta VRAM ? » | — | — | — | **✓** |
| Carte de résultat à partager | — | — | — | **✓** |
| Pensé pour | mesurer | mesurer et classer | tester des prompts (devs) | **choisir son modèle** |

bench-loop mesure et classe. Colisée te fait **regarder** le combat et te donne **la décision**.

## Moteurs supportés (v1)

Ollama, et toute API compatible OpenAI : LM Studio, llama.cpp server, vLLM.

## Dépôt

```
engine/   moteur Python (FastAPI) : connecteurs, capteurs, combats, ELO
web/      interface (Vite + React + Tailwind), servie par le moteur
packs/    packs d'épreuves en YAML
docs/     storyboard, docs
```

## Développement

```bash
python3 -m venv .venv && .venv/bin/pip install -e "engine[dev]"
(cd web && npm ci && npm run build)
.venv/bin/colisee serve --web web/dist     # http://127.0.0.1:8098
```

Statut : étape 1/10 (squelette). Licence Apache-2.0.
