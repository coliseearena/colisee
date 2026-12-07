# Lancement — brouillons (à publier par l'auteur, une fois le dépôt public)

Pré-requis avant de poster (état au 2026-12-07) :

- [x] Domaine : https://colisee.dev (docs) et https://colisee.dev/leaderboard (classement), en ligne
- [x] Version : v1.1.1 (tag sur Gitea, image locale `colisee:1.1.1`)
- [ ] **Dépôt public** (GitHub) : décision de l'auteur, le code est privé pour l'instant
- [ ] **Image publiée** sur un registre public (ex. `ghcr.io/<compte>/colisee`) :
      `docker tag colisee:1.1.1 ghcr.io/<compte>/colisee:1.1.1 && docker tag colisee:1.1.1 ghcr.io/<compte>/colisee:latest`
      puis `docker push` des deux tags ; mettre ensuite à jour le `docker run` du README et de `site/`
- [ ] **GIF de 15 s** en tête du README, tiré de `site/assets/demo-arena.webm` (ffmpeg à installer)
- [x] Lien des cartes partagées : `https://colisee.dev` par défaut (`COLISEE_LINK` pour changer)

Ordre conseillé : Show HN un mardi ou mercredi vers 15 h (heure de Paris), r/LocalLLaMA le
lendemain, r/selfhosted le week-end, LinkedIn quand les premiers retours sont arrivés. Répondre à
tout dans les 2 premières heures. Objectif de l'étape 10 : au moins 20 résultats communautaires.

## Show HN

**Titre** : Show HN: Colisée – Watch your local LLMs race side by side, then pick one with data

Colisée is a self-hosted arena for local models (Ollama, LM Studio, llama.cpp, vLLM). You give a
task, up to 6 models answer it on your own machine, and you watch them write side by side with live
tok/s and memory gauges. Then either vote blind (names hidden, order shuffled) or let Colisée pick
the fastest.

Why: public leaderboards measure big GPUs at full precision on tasks that aren't yours. On my laptop
(Ryzen 7 6800H, no GPU) the ranking looked nothing like the public one: a 3.8B model beat a 20B one
for "code only" answers, and the 7B MoE was 2.6× faster for 96 % of the best score.

What's in it: deterministic test packs (unit tests run in a network-less Docker sandbox, JSON schema
checks, text criteria — no LLM-as-judge), a per-usage verdict ("keep X for code, Y for tools"), a
"what would a GPU change" estimate calibrated on your own measurements, a shareable result card, and
an opt-in, anonymous hardware leaderboard. One `docker run`, everything stays local.

Happy to hear what tasks you'd want in the packs.

## r/LocalLLaMA

**Titre** : I built an arena to make my local models race (and to stop guessing which one to keep)

Corps : la même chose, plus concret — les chiffres de Samson (tableau du Conseil), la carte en
image, et la question « quel matériel avez-vous ? Le classement communautaire par GPU / RAM est
vide, je veux voir vos 3060 et vos Mac ». Mentionner : aucun juge LLM, tout est mesuré.

## r/selfhosted

**Titre** : Colisée: self-hosted LLM arena — one container next to Ollama, no cloud, no account

Mettre l'accent sur : une image, Ollama trouvé seul, mode démo sans moteur, données en SQLite, envoi
communautaire facultatif et anonyme (aperçu complet avant envoi), pas d'authentification → derrière
VPN/Tailscale.

## LinkedIn (FR)

J'avais quatre modèles d'IA sur mon serveur et aucune idée duquel garder. Les classements publics
sont mesurés sur des GPU à 2 000 €, pas sur un mini-PC. J'ai donc construit Colisée : les modèles
font la course en direct sur ma machine, des tests automatiques notent leurs réponses, et l'outil me
dit lequel garder pour quoi. Résultat surprenant : le plus gros n'est le meilleur nulle part. Open
source, 100 % local. [carte de résultat en image]
