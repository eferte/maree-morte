This is a Blood package (`package.blood` + `.blood` files).
Run `blood guide` for syntax/laws, `blood guide std` for typed stdlib signatures, and `blood guide list` for all topics.
Run `blood check` and `blood test` after edits (both auto-sync disk).

## Organisation du code

Tout le jeu est dans l'espace de noms `zombies` : un fichier appelle les fonctions des autres par leur nom court, sans import. Les dossiers sont des couches ; chaque couche n'appelle que celles au-dessus d'elle dans ce tableau :

| Dossier | Contenu | Règle |
| --- | --- | --- |
| `donnees/` | tables d'équilibrage (prix, dégâts, cadences, vagues, déblocages) et textes | fonctions pures et constantes, pas de `Game`, pas de `ui.` |
| `etat/` | `Game`, structures, constantes de grille et de phase | types seulement |
| `regles/` | simulation : terrain, chemins, économie, construction, noyés, tours, tirs, marée | n'appelle rien de `rendu/` ni de `app/`, pas de `ui.` |
| `rendu/` | projection, sol, eau, sprites, décor, effets | lit `Game`, n'y change que la caméra, les caches et la liste de triangles |
| `app/` | HUD (`draw`), entrées (`on`), son | |
| racine | `main.blood` (chargement, fenêtre), `banc.blood`, `jeu_tests.blood` | |

Le compilateur n'impose pas ces couches : c'est une convention à respecter. Le tableau « Les fichiers » de `README.md` donne le rôle de chaque fichier ; le tenir à jour quand un fichier est ajouté, déplacé ou supprimé.

## Où faire quoi

- Changer un prix, des dégâts, une cadence, une portée, un déblocage : `donnees/armes.blood`. Puis mettre à jour la ligne de `t_stats` dans `donnees/textes.blood` (chiffres écrits à la main) et le tableau « Niveaux » du `README.md`.
- Ajouter ou changer un mode de jeu (bientôt une mission) : un champ de `Scenario` et une valeur dans `scenario()` (`donnees/scenarios.blood`). Les règles lisent `g.sc`, jamais `g.mode`, qui n'est que le choix fait au menu.
- Progression (terrains ouverts, missions réussies) : uniquement par `scene_open`, `open_scene`, `save_bytes`, `save_read` (`regles/partie.blood`).
- État d'une case : constantes `B_*` (`etat/jeu.blood`) et `passable` (`regles/terrain.blood`), jamais un chiffre nu.
- Changer les noyés ou la difficulté des marées : `donnees/noyes.blood`, `donnees/vagues.blood`. Écus de départ, vente, améliorations, reliquaires : `donnees/economie.blood`.
- Ajouter une arme : identifiant `T_*` et lignes de chaque table dans `donnees/armes.blood` et `donnees/textes.blood` (monter `KINDS`), comportement dans `tower_tick` (`regles/tours.blood`), dessin dans `draw_tower` (`rendu/acteurs.blood`), modèle `.bsm` ajouté à la liste `names` de `main.blood`, test dans `jeu_tests.blood`.
- Changer le comportement d'une arme : `regles/tours.blood` ; d'un projectile : `regles/tirs.blood` ; des noyés : `regles/noyes.blood` ; les phases de la marée : `regles/maree.blood`.
- Les triangles du jeu (scène, vignettes) ont leur chemin propre dans trois shaders à tenir ensemble : `web/mm.js`, `vendor/ui/mac/shaders.metal.inc` (compilé au lancement) et `vendor/ui/win/shaders.hlsl`, dont le binaire `shaders_dxil.inc` se régénère sur PC avec `sh vendor/ui/win/build-dxil.sh` (il faut `dxc`). La découpe des vignettes par un panneau défilant en dépend.
- Une zone qui défile (menu, arsenal) : `panneau` dans `app/panneau.blood`, un état `Defile` par panneau dans `Game`, ses hauteurs dans `pan_dims`. Ne pas refaire de défilement à la main.
- Changer l'aspect : `rendu/`. Le HUD : `app/hud.blood`. Une touche ou un clic : `Msg` et `on` dans `app/entrees.blood`, liaison dans `draw`.

## Conventions

- Un fichier par domaine, quelques centaines de lignes au plus. Au-delà, le découper plutôt que l'allonger. Chaque fichier commence par une ligne `// nom.blood - rôle`.
- Un nombre d'équilibrage ne s'écrit pas dans `regles/` : il va dans une table de `donnees/`, avec son unité en commentaire.
- Le relief fin (`build_fine`, `rendu/sol.blood`) est bâti par `relight` à la première image qui suit `load_map`. `load_map` ne l'appelle pas.
- `rendu/arbres.blood` est écrit par `tools/build_arbres.py` et `tools/build_vignettes.py` : ne pas le modifier à la main.
- `tools/essai.sh` retouche `main.blood` et `rendu/effets.blood` par recherche de texte : garder les lignes qu'il cherche, ou adapter le script.
- `vendor/` est une copie modifiée du paquet `ui` (voir `README.md`).

## Vérifier

```sh
blood check
blood test
blood lint
```

`zombies.mesure robot` (`robot_tests.blood`) fait jouer des parties entières à un robot et dure plusieurs minutes : l'exclure des tests courants avec `blood test --skip-tag mesure`, et le lancer à part avec `blood test -k "mesure robot" --release --timeout=3000` (journal dans `build/robot.log`).

`zombies.decors` simule des marées sur tous les décors et dépasse le délai par défaut de `blood test`, qui l'affiche alors en échec. Le lancer à part :

```sh
blood test zombies.decors --engine native --timeout='zombies.decors=600'
```

Un rangement du code ne doit pas changer le comportement : comparer une image hors écran avant et après, elles doivent être identiques à l'octet près.

```sh
blood build zombies.main -o build/mareemortelle && ./build/mareemortelle --headless-render build/essai.png --frames 200
```

## Terrains à forme particulière

- Une carte (`assets/carteN.bin`) porte ses objets ; le type 8 marque des cases de pont (`g.bridge`) : `can_build` y refuse les tours et accepte les pièges. Ce n'est pas un état de `g.blocked`.
- `g.linked` note, au chargement, quels débarquements sont reliés à l'abbaye par la terre ferme ; `island_ok` n'exige le passage que pour ceux-là.
- `all_stranded` (regles/chemins.blood) : à pleine mer, s'il ne reste que des noyés au sec sans chemin, la marée suivante commence ; ils repartent quand `flow` leur rend un chemin.
- Les formes viennent de `tools/build_assets.py` (`shape_twin`, `shape_bridge`, `shape_lagoon`, clés `shape`, `wrecks`, `extra` de `SCENES`). Le bâtiment à défendre reste au centre de la carte (28, 28) : le rendu et les règles le supposent.
- Ajouter un décor : une entrée dans `SCENES` (build_assets.py), quatre modèles `dN_*`, une palette et un bloc dans `tools/build_sol.py`, `SCENES` dans `donnees/decors.blood`, les noms dans `donnees/textes.blood`, les maillages dans `mesh_names` (main.blood), une vignette `captures/vignettes/terrainN.jpg` puis `tools/build_vignettes.py` (son `N`).
- `tools/build_sol.py` et `tools/build_vignettes.py` demandent numpy, pillow et scipy ; `tools/build_assets.py` tourne dans Blender (`blender -b --python tools/build_assets.py -- assets [noms...]`). Sans l'extension A.N.T. Landscape, le relief vient d'un bruit de repli.
