# Packs d'épreuves

Un pack = un fichier YAML. Colisée lit ceux de ce dossier, de `COLISEE_PACKS_DIR`, et de
`~/.local/share/colisee/packs` (pour les tiens). Lancer : `colisee pack run <id> -m … -m …`, ou depuis
l'accueil de l'interface. Vérifier un pack : `colisee pack check mon-pack.yaml`.

```yaml
pack: mon-pack                 # identifiant unique
titre: Mon pack
description: À quoi il sert.
categorie: code                # general | code | resume | francais | outils
systeme: Consigne commune      # optionnel
options: {max_tokens: 400, think: false, temperature: 0, seed: 42}   # optionnel
epreuves:
  - id: ma-premiere
    prompt: La tâche.
    juge: …                    # optionnel : sans juge, seule la rapidité compte
    reference: Une réponse qui doit avoir 100 %   # optionnel, vérifié par `pack check` et la CI
```

## Juges (déterministes, sans modèle)

| type | vérifie | score |
|---|---|---|
| `tests` | le code de la réponse (bloc ```python) passe les tests, un `assert` par ligne, dans un bac à sable Docker sans réseau | tests réussis / tests |
| `json` | JSON valide, conforme à `schema` (JSON Schema), valeurs `attendu` (`chemin.pointé: valeur`) | vérifications réussies / vérifications |
| `criteres` | liste de critères : `exact` (une des formes), `contient`, `absent`, `regex`, `mots_min`/`mots_max`, `langue: fr` | critères réussis / critères |

Le classement Colisée d'une épreuve jugée : meilleur score, puis le plus rapide à score égal.
