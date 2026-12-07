# Colisée

> Version française. [English](README.md) · Documentation complète : `site/index.html`, servie sur `/docs/`.

**L'arène des modèles locaux.** Tu lances une tâche, jusqu'à 6 modèles s'affrontent en direct sur
ta machine, tu votes à l'aveugle, et Colisée te dit lequel garder pour quoi.

![Colisée : trois modèles locaux font la course sur la même tâche, noms masqués, puis le gagnant est couronné](site/assets/arena.gif)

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

## Installer en une commande

```bash
docker run -d --name colisee --network host -v colisee:/data ghcr.io/coliseearena/colisee   # → http://127.0.0.1:8098
```

Colisée trouve tout seul l'Ollama de la machine. Pas de moteur ? `-e COLISEE_DEMO=1` ouvre le mode
démo. Tout le reste : [docs/demarrage.md](docs/demarrage.md) · [packs](docs/packs.md) ·
[API](docs/api.md). Chaque combat et chaque série se partagent en une image (bouton
« Télécharger la carte »).

## Moteurs supportés (v1)

Ollama, et toute API compatible OpenAI : LM Studio, llama.cpp server, vLLM.

Sans configuration, Colisée essaie Ollama (`127.0.0.1:11434`, ou `OLLAMA_HOST`) et LM Studio
(`127.0.0.1:1234`). Pour d'autres moteurs :

```bash
export COLISEE_BACKENDS="ollama=ollama:http://127.0.0.1:11434,llamacpp=openai:http://127.0.0.1:8095/v1"
colisee models                                   # moteurs et modèles installés
colisee run -m llamacpp/qwen3.5-4b --seed 1 --temperature 0 "Explique une liste chaînée."
```

Clé d'API éventuelle : `COLISEE_<NOM>_KEY`. Un modèle se désigne toujours `moteur/modèle`.

### Mesures

| Mesure | Définition | Source |
|---|---|---|
| `ttft_s` | requête envoyée → premier token (réflexion comprise) | Colisée, identique pour tous |
| `tok_s` | (tokens − 1) / (dernier token − premier token) | Colisée, identique pour tous |
| `tokens` | tokens générés | serveur si dispo, sinon morceaux reçus |
| `load_s` | chargement du modèle en mémoire | Ollama natif uniquement |
| `server_tok_s` | débit annoncé par le moteur | Ollama, llama.cpp (contrôle) |

On compare les mesures **Colisée** ; celles du serveur servent à vérifier qu'on ne se trompe pas.

### Matériel

`colisee machine` affiche le profil de la machine (`--save` l'enregistre). Pendant chaque passage,
Colisée échantillonne CPU, RAM, swap, mémoire des processus du moteur et GPU (nvidia-smi, ou sysfs
amdgpu sans rocm-smi), et demande à Ollama où vit le modèle : `gpu`, `partiel` (déborde en RAM) ou
`cpu`. Sans GPU dédié tout fonctionne ; un iGPU est signalé comme tel (pas de VRAM dédiée).

## Combats

```bash
colisee fight -m ollama/ministral-3:3b -m ollama/qwen3.5:4b -m ollama/granite4:7b-a1b-h \
  --no-think "Écris une fonction Python est_palindrome(s). Code seul."
colisee fights                 # derniers combats
colisee show <id>              # tableau (ou --json)
colisee compare <id1> <id2>    # mêmes réponses ? (reproductibilité)
colisee resume <id>            # reprend un combat annulé ou interrompu
```

- **Mêmes paramètres pour tous** : température 0, seed 42, 512 tokens max par défaut.
- **Mode** `auto` : parallèle si GPU dédié + les modèles tiennent en mémoire + limite
  `OLLAMA_MAX_LOADED_MODELS` respectée ; sinon **relais** (un modèle après l'autre). Sur CPU seul,
  le parallèle effondre le débit (mesuré sur Ryzen 6800H : de 15-35 à 0,4-1,6 tok/s) : `auto` le
  refuse, `--mode parallele` le force.
- **File, annulation, reprise** : un combat à la fois ; Ctrl+C annule ; la reprise ne rejoue que
  les participants non terminés.
- **Stockage** : SQLite (`~/.local/share/colisee/colisee.db`, ou `COLISEE_DB`), avec la timeline
  des tokens (pour rejouer la course) et le profil de la machine.

API : `POST /v1/fights`, `GET /v1/fights[/{id}]`, `GET /v1/fights/{id}/events` (SSE),
`POST /v1/fights/{id}/cancel|resume`, `GET /v1/fights/{a}/compare/{b}`.

## L'arène (interface web)

`colisee serve --web web/dist` puis http://127.0.0.1:8098 : choisir 2 à 6 modèles, lancer.

- **Direct** : chaque colonne écrit en streaming ; jauges tok/s, mémoire du modèle (VRAM avec GPU
  dédié, sinon RAM) et chrono.
- **La course** : à la fin, l'arène rejoue les timelines enregistrées en simultané, à vitesse
  réelle. Un combat en relais (un modèle après l'autre) devient une vraie course côte à côte.
  Couronne et confettis pour le premier arrivé (le vote viendra à l'étape 6).
- **Contrôles** : Pause/Lecture (Espace), Rejouer (R), vitesse ×1–×8, « Départ au 1er token »
  (ignore le chargement), Plein écran (F).
- **Démo** : `#/combat/<id>?x=2&depart=1` lance la course en ×2, départ au 1er token.

## Les deux classements

- **Classement Colisée** (par défaut) : la rapidité. À chaque combat, le premier arrivé bat les
  autres. L'arrivée se mesure du premier au dernier token, chargement exclu, puisqu'il dépend de ce
  qui était déjà en mémoire. Aucun modèle ne note les réponses. Colonnes arrivée moyenne et tok/s
  moyen (hors combats en parallèle, où les modèles se partagent la machine).
- **Mon classement** : la qualité selon tes votes à l'aveugle. Voter est facultatif : « Laisser
  Colisée choisir (le plus rapide) » révèle les noms et couronne le premier arrivé, sans compter de
  vote perso.
- CLI : `colisee elo --source auto|votes`.

## Packs d'épreuves

Cinq packs prêts à l'emploi (`colisee packs`) : **code-python** (tests unitaires), **extraction-json**
(schéma + valeurs attendues), **francais** et **resume** (critères vérifiables : forme exacte,
mots-clés, longueur, langue), **outils** (choisir l'outil et ses arguments en JSON). Tous les juges
sont déterministes, aucun modèle ne note. Le code des modèles s'exécute dans un conteneur Docker
jetable, sans réseau, 256 Mo, 1 CPU, 10 s max (`COLISEE_SANDBOX=local` sans Docker, moins isolé).

```bash
colisee pack run code-python -m ollama/ministral-3:3b -m ollama/qwen3.5:4b -m ollama/granite4:7b-a1b-h
colisee pack check mon-pack.yaml     # valide le format et les réponses de référence
```

Format et juges : [packs/README.md](packs/README.md). Une épreuve jugée compte dans le classement
Colisée au score d'abord, à la vitesse ensuite.

## Verdict et conseil

`colisee conseil --gpu` ou la page **Conseil** de l'interface :

- **Quel modèle garder pour quoi** : par usage, le meilleur score aux packs (sinon tes votes, sinon
  la vitesse), avec l'alternative plus rapide à ≥ 90 % du meilleur score.
- **Tes modèles** : mémoire et débit mesurés (sinon estimés), et où ils tournent.
- **À essayer** : modèles du catalogue qui tiennent dans ta mémoire, débit estimé, `ollama pull`.
- **Et si tu achetais un GPU ?** : pour des GPU de référence, ce qui tiendrait en VRAM et le gain
  de débit estimé. Estimations : mémoire ≈ paramètres × bits/8 + 0,35 Go ; débit ≈ bande passante
  ÷ octets lus par token (MoE : paramètres actifs × 1,8), bande passante calibrée sur tes combats.
- **Deux machines réelles** : `colisee export resultats.json` sur l'une, `colisee import` sur
  l'autre ; la page Conseil compare alors les débits mesurés.

## Classement communautaire

Page **Conseil** → « Partager anonymement mes résultats » (ou `colisee partager`, puis
`--envoyer`) : tu vois exactement ce qui part (machine en grandes lignes, débits, scores aux packs ;
jamais prompts, réponses ni votes), et rien ne part sans ton accord. Le classement public par GPU et
par RAM : https://colisee.dev. Le collecteur est inclus : `colisee communaute`.

## Vote à l'aveugle et classement

Tant que tu n'as pas voté, l'arène masque l'identité des combattants : colonnes mélangées et
numérotées, noms, taille mémoire et placement cachés, pas de couronne. Tu choisis la meilleure
réponse, « égalité » ou « tous mauvais », et une catégorie (général, code, résumé, français,
outils). Révélation : les noms apparaissent avec les points ELO gagnés ou perdus.

- **ELO personnel** (départ 1000, K = 32), recalculé depuis l'historique : le gagnant bat chacun
  des autres ; égalité et « tous mauvais » comptent comme des nuls. Revoter remplace le vote.
- **Classement** (`#/classement`) par catégorie, avec le rang « attendu » par taille de modèle :
  l'écart montre où ton usage contredit « plus gros = meilleur ». Historique des duels.
- CLI : `colisee vote <id> <A|B|C|D|egalite|mauvais> [--cat code]`, `colisee elo [--cat code]`,
  `colisee duels`. API : `POST|DELETE /v1/fights/{id}/vote`, `GET /v1/elo`, `GET /v1/duels`.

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

Statut : **v1.0.0** — voir [CHANGELOG](CHANGELOG.md). Licence Apache-2.0.
