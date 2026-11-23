# Storyboard du GIF (15 secondes)

Le GIF en tête du README. Tout le reste du projet sert à rendre ces 15 secondes vraies.
Filmé sur Samson (Ryzen 7 6800H, 32 GB), en mode plein écran, 1280×720, thème sable.

| t | Plan | À l'écran | Ce que le spectateur comprend |
|---|---|---|---|
| 0–2 s | **La question** | Champ de saisie : « Écris une fonction Python qui fusionne deux listes triées. » Pack sélectionné : *Code*. 4 cartes de modèles masqués : A, B, C, D. Bouton **Lancer le combat**. | Une tâche, quatre modèles inconnus. |
| 2–8 s | **Le combat** | 4 colonnes qui écrivent en streaming en même temps. Sous chaque colonne : jauge tok/s qui bouge, VRAM, chrono. Une colonne finit en premier (badge « 1er token 0,4 s »). Une autre ralentit, avec un badge orange « déborde en RAM ». | Ils courent vraiment, sur ma machine, et on voit qui souffre. |
| 8–10 s | **Le juge** | Les tests unitaires passent : ✓✓✓ sur A et C, ✗ sur D. Puis le vote à l'aveugle : le curseur clique sur **C**. | Les tests notent, et moi aussi, sans connaître les noms. |
| 10–12 s | **La révélation** | Les noms apparaissent (ex. C = qwen3.5:4b). Couronne sur C, confettis sobres. ELO *Code* : C +16. | Le petit modèle a battu le gros. |
| 12–15 s | **La carte** | La carte de résultat glisse à l'écran : podium, scores, tok/s, profil machine, `colisee` + lien. Texte final : **« Quel modèle garder ? Demande à l'arène. »** | Je peux partager ça, et je veux essayer chez moi. |

## Distribution envisagée pour le tournage

Modèles déjà présents sur Samson : `gpt-oss:20b` (le gros, celui qui déborde), `qwen3.5:4b`,
`granite4:7b-a1b-h`, `ministral-3:3b`. Le scénario « le petit bat le gros » doit être *réel* : on le
vérifiera à l'étape 5 avec un vrai combat, et on adaptera la tâche si ce n'est pas le cas.

## Règles

- Rien de truqué : le GIF est enregistré sur un vrai combat (le mode démo de l'étape 9 rejoue un combat réel).
- Lisible sans son ni sous-titres.
- Les chiffres affichés sont ceux mesurés.
