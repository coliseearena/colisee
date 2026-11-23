# Lancement — brouillons (à publier par l'auteur, une fois le dépôt public)

Pré-requis avant de poster : dépôt public (GitHub), image publiée (registre), domaine choisi
(`COLISEE_LINK` sur les cartes), GIF de 15 s en tête du README (`~/.local/share/colisee/demo/`),
page publique joignable (https://colisee.guardianiq.cloud).

## Show HN

**Titre** : Show HN: Colisée – Watch your local LLMs race side by side, then pick one with data

Colisée is a self-hosted arena for local models (Ollama, LM Studio, llama.cpp, vLLM). You give a
task, up to 4 models answer it on your own machine, and you watch them write side by side with live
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
