# Changelog

## 1.0.0 — 2026-11-23

Première version complète de Colisée, l'arène des modèles locaux.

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
