# Démarrer avec Colisée

Il te faut un moteur local qui tourne déjà : **Ollama** (le plus simple), ou LM Studio, llama.cpp
server, vLLM. Et au moins deux modèles installés (`ollama pull qwen3.5:4b`, …).

## 1. Installer

**Docker, Linux** (Ollama sur la même machine, trouvé tout seul) :

```bash
docker build -t colisee .          # tant que l'image n'est pas publiée
docker run -d --name colisee --network host -v colisee:/data colisee
# → http://127.0.0.1:8098
```

**Docker Desktop (Mac, Windows)** : `docker run -d --name colisee -p 8098:8098 -v colisee:/data colisee`.
Colisée trouve l'Ollama de l'hôte via `host.docker.internal`.

**Sans Docker** (Python 3.12) :

```bash
python3 -m venv .venv && .venv/bin/pip install ./engine
(cd web && npm ci && npm run build)
.venv/bin/colisee serve --web web/dist
```

Ollama ailleurs ? `OLLAMA_HOST=192.168.1.10:11434`. Plusieurs moteurs ?
`COLISEE_BACKENDS="ollama=ollama:http://h:11434,lms=openai:http://h:1234/v1"`.

## 2. Premier combat (2 minutes)

1. Sur l'accueil, choisis 2 à 4 modèles, garde l'épreuve proposée, **Lancer le combat**.
2. Regarde la course. À la fin, vote à l'aveugle… ou **Laisser Colisée choisir** (le plus rapide).
3. **Télécharger la carte** : une image 1200×675 prête à partager (podium, chiffres, machine).

## 3. Aller plus loin

- **Packs d'épreuves** (accueil) : des séries notées automatiquement (tests, JSON, critères). Voir
  [packs](packs.md).
- **Conseil** : quel modèle garder pour quel usage, quoi télécharger, ce qu'un GPU changerait.
- **Classement** : Colisée (vitesse, et score quand une épreuve est jugée) et tes votes.

## Sans moteur : le mode démo

`docker run --rm -p 8098:8098 -e COLISEE_DEMO=1 colisee` (ou `colisee serve --demo`) : de vrais
combats enregistrés sur un Ryzen 7 6800H, à rejouer, voter, et partager.

## Variables utiles

| Variable | Rôle |
|---|---|
| `COLISEE_HOST`, `COLISEE_PORT` | adresse d'écoute (défaut 127.0.0.1:8098 ; 0.0.0.0 dans l'image) |
| `COLISEE_DATA_DIR` / `COLISEE_DB` | dossier de données / base SQLite |
| `OLLAMA_HOST`, `COLISEE_BACKENDS` | où trouver les moteurs |
| `COLISEE_SANDBOX` | `docker` (bac à sable conteneur), `local` (sous-processus limité) ou `auto` |
| `COLISEE_PACKS_DIR` | dossiers de packs en plus |
| `COLISEE_LINK` | lien du projet affiché sur les cartes |
| `COLISEE_DEMO=1` | mode démo |

**Sécurité** : Colisée n'a pas d'authentification. Garde-le en local ou derrière un VPN (Tailscale…).
Le code écrit par les modèles (pack code) s'exécute dans un conteneur sans réseau quand Docker est
disponible ; dans l'image Docker, c'est un sous-processus limité (CPU, mémoire, 10 s), moins isolé.
