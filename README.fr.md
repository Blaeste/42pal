<p align="center">
  <img src="docs/images/42pal.png" alt="42pal : l'écran de connexion du simulateur d'examshell pour les étudiants de 42" width="760">
</p>

# 42pal — entraînement aux examens de 42 et testeurs de projets

[![tests](https://github.com/Blaeste/42pal/actions/workflows/tests.yml/badge.svg)](https://github.com/Blaeste/42pal/actions/workflows/tests.yml)
[![release](https://img.shields.io/github/v/release/Blaeste/42pal)](https://github.com/Blaeste/42pal/releases)
![python](https://img.shields.io/badge/python-3.10%2B-blue)
![platform](https://img.shields.io/badge/platform-Linux%20%7C%20WSL-lightgrey)

**Un simulateur d'examshell pour les étudiants de 42.** Entraîne-toi aux
**Exam Rank 02 à 06** et aux **examens de piscine (01, 02, 03, final)** sur
des variantes aléatoires de chaque sujet, corrigées sur ta machine comme par
la moulinette. Teste ensuite ta **libft**, ton **ft_printf**, ton
**get_next_line** et ton **push_swap**.

🇬🇧 [Read in English](README.md)

```sh
git clone -b stable https://github.com/Blaeste/42pal.git && cd 42pal && ./42pal
```

Fonctionne sur les machines du campus : **rien à installer, pas de sudo, pas de pip**.

- 🎲 **Des variantes aléatoires** : tu travailles la compétence, pas un sujet appris par cœur
- ⏱️ **Les vraies règles de l'examen** : niveaux, chrono, attente de plus en plus longue après chaque KO (ou un mode révision plus détendu)
- 🧾 **Des traces façon moulinette** : un diff `cat -e` entre ce que tu affiches et ce qui est attendu
- 🧪 **Des testeurs de projets** : norme, Makefile, tests unitaires, fuites mémoire et visualiseurs
- 📈 **Ta progression** : historique, meilleures notes et thèmes sur lesquels tu échoues le plus
- 🇬🇧 🇫🇷 En anglais ou en français, sujets compris

> Les sujets sont écrits pour 42pal : aucun vrai sujet d'examen ne se trouve
> dans ce dépôt. Projet non affilié à 42.

## Sommaire

- [Installation](#installation)
- [Passer un examen](#passer-un-examen)
- [S'entraîner sur un thème](#sentraîner-sur-un-thème)
- [Tester tes projets](#tester-tes-projets)
- [Choisir la langue](#choisir-la-langue)
- [Le catalogue](#le-catalogue)
- [Signaler un problème](#signaler-un-problème)
- [Contribuer](#contribuer)
- [Licence](#licence)

## Installation

Il te faut Linux avec :

- Python 3.10 ou plus récent (le `python3` du système suffit) ;
- un compilateur C nommé `cc`, et `nm` (binutils) ;
- en option, `valgrind` (fuites mémoire) et `git` (pour pousser ton rendu).

```sh
git clone -b stable https://github.com/Blaeste/42pal.git
cd 42pal
./42pal
```

Tu peux aussi télécharger l'archive de la dernière version (**Releases** sur
la page du dépôt), la décompresser et lancer `./42pal` dans son dossier. Elle
ne contient que ce qui fait tourner 42pal : ni tests, ni solutions de
référence. Les mises à jour passent par git : avec l'archive, télécharge
simplement la version suivante.

**Mises à jour.** Une nouvelle version n'arrive chez toi qu'une fois les
tests de GitHub passés : la branche `stable` avance alors jusqu'à elle.
Après la connexion, `./42pal` te le signale et propose de mettre à jour. Si
tu acceptes, ton clone avance jusqu'à cette version (comme un `git pull`,
jamais en arrière), puis 42pal redémarre dessus. Un clone de `main` passe
sur `stable` à sa première mise à jour. Aucun mot de passe n'est jamais
demandé : sans réseau, ou si le dépôt distant en exige un, 42pal ne dit
rien. `PAL42_NO_UPDATE=1 ./42pal` désactive la vérification.

Ni `pip`, ni environnement virtuel : les bibliothèques d'affichage,
[textual](https://github.com/Textualize/textual) et
[rich](https://github.com/Textualize/rich), sont copiées dans `vendor/`
(voir [vendor/README.md](vendor/README.md)).

## Passer un examen

```sh
./42pal
```

<p align="center">
  <img src="docs/images/menu.png" alt="Le premier menu de 42pal : les examens de la piscine et du cursus, l'entraînement, les testeurs, les réglages" width="760">
</p>

Dans un terminal, 42pal s'ouvre en **plein écran**. Pendant l'examen,
l'écran affiche le niveau, la note, le temps restant (en direct), le sujet,
l'historique de tes commandes et la ligne `examshell>` où tu les tapes.

| Touche | Action |
|---|---|
| ↑ ↓ ou `j` `k`, Entrée, souris | se déplacer dans les menus |
| `Échap` | revenir au menu précédent |
| `PgUp` / `PgDn` | faire défiler le sujet |
| sélection à la souris, puis Ctrl+C (ou Ctrl+Maj+C) | copier, par exemple un prototype ou un header |
| double-clic | sélectionner tout le sujet |
| Maj+glisser | sélection native du terminal |
| clic sur un chemin ou une adresse web | l'ouvrir : un fichier dans son application, un dossier dans le gestionnaire de fichiers, une page dans le navigateur |
| Ctrl+C sans sélection, ou Ctrl+Q | quitter |

La copie passe par le terminal, et par `xclip`, `xsel` ou `wl-copy` s'il y
en a un. Les liens s'ouvrent avec `xdg-open` (ou `open` sur macOS).
Ctrl+Maj+C sert dans les terminaux qui gardent Ctrl+C pour eux.

`./42pal --plain` donne l'interface texte, ligne par ligne ; elle sert aussi
quand l'entrée n'est pas un terminal (réponses envoyées par un pipe). Dans
ce mode, le terminal ouvre les chemins avec Ctrl+clic, s'il gère les liens.

1. **Connecte-toi** comme à l'examen. Le login est par défaut ton nom
   d'utilisateur ; le mot de passe peut être n'importe quoi, il n'est ni
   vérifié ni conservé.
2. **Choisis quoi faire** : les examens de la piscine (piscineux), ceux du
   cursus (étudiants), ou l'entraînement (voir
   [S'entraîner sur un thème](#sentraîner-sur-un-thème)). Choisis ensuite
   **l'examen** parmi ceux qui te concernent : un des 4 examens de piscine,
   ou un des 5 rangs pour un étudiant. Puis le **mode** (voir plus bas). Le
   mode examen commence au niveau 1, comme le vrai ; le mode révision te
   demande le **niveau de départ**, parmi ceux qui ont des exercices. Chaque
   menu explique ses choix : les niveaux et la durée de chaque examen, les
   attentes de chaque mode, les points par niveau. La dernière option
   revient au menu précédent (Quitter dans le premier).
3. **Lis le sujet** : il s'affiche à l'écran et il est écrit dans
   `~/42pal_exam/subjects/<nom>/subject.en.txt` (et dans `subject.fr.txt`
   quand 42pal parle français, voir [Choisir la langue](#choisir-la-langue)).
4. **Écris ton code** dans `~/42pal_exam/rendu/<nom>/`.
5. **Tape `grademe`** à l'invite `examshell>`.

<p align="center">
  <img src="docs/images/session.png" alt="Un examen dans 42pal : le sujet, puis la trace d'un grademe raté dans l'historique" width="760">
</p>

```
~/42pal_exam/
├── subjects/<nom>/subject.en.txt    le sujet
├── rendu/<nom>/                     ton code
└── traces/                          une trace par grademe
```

### Les commandes

| Commande | Raccourci | Ce qu'elle fait |
|---|---|---|
| `grademe` | `g` | corrige ton travail |
| `status` | `s` | examen, niveau, sujet, temps passé et restant, prochain grademe possible |
| `report` | `r` | écrit un rapport pour signaler un problème : le sujet, ton code, la dernière trace (voir [Signaler un problème](#signaler-un-problème)) |
| `finish` | `f` | termine l'examen et affiche un bilan |
| `back` | `b` | revient aux menus après un mauvais clic (demande confirmation ; Échap en plein écran) |
| `help` | `?` | liste les commandes |

`back` oublie un examen sans aucun grademe ; après un grademe, l'examen
entre dans ton historique comme abandonné. En entraînement, tu ne perds
rien.

Tape la commande (ou sa lettre), puis Entrée. Les flèches haut et bas
rappellent les commandes déjà tapées : haut puis Entrée relance la
dernière. La flèche droite (plein écran) ou Tab (interface texte) complète
une commande. La correction tourne sans figer l'écran et affiche le numéro
du test en cours.

### Ce que vérifie grademe

En C, tes fichiers sont compilés avec `cc -Wall -Wextra -Werror`, puis :

- les fichiers attendus par le sujet doivent être présents ;
- aucune fonction interdite ne doit être utilisée (seulement celles de « Allowed functions ») ;
- chaque test ne doit ni planter ni dépasser 5 secondes, et doit afficher
  exactement ce qui est attendu ;
- pour certains exercices, `valgrind` ne doit trouver aucune fuite.

En Python, la syntaxe de ton fichier est vérifiée d'abord (`python3 -m
py_compile`), puis :

- aucun module ne peut être importé hormis ceux de « Allowed imports », et
  aucun appel de la liste « Forbidden » ne peut être fait (ton code est lu
  sans les commentaires ni les chaînes) ;
- chaque test appelle ta fonction (ou les méthodes de ta classe), qui ne
  doit ni lever d'exception ni dépasser 5 secondes ; la valeur renvoyée doit
  être exactement celle attendue. La trace montre l'appel et les deux
  valeurs :

```
= Test 2 =======================================================================
$> sort_by_digits(['a1', 'b22', 'c'])
--- student
+++ moulinette
-['a1', 'b22', 'c']$
+['b22', 'a1', 'c']$

Diff KO
```

**OK** : tu passes au niveau suivant, avec un nouveau sujet. **KO** : la
trace s'affiche dans le terminal et elle est écrite dans `traces/` (le
chemin est cliquable). Tes lignes sont marquées `-`, celles attendues `+`,
affichées comme avec `cat -e` :

```
= Test 1 =======================================================================
$> ./forward_shift_2 | cat -e
--- student
+++ moulinette
+$

Diff KO
```

### Deux modes, examen et révision

Après un KO, tu gardes le même sujet, et le grademe suivant doit attendre un
peu plus longtemps après chaque échec. Le mode, choisi après l'examen, fixe
ces attentes et la durée :

| Mode | Attente après le 1er, 2e, 3e… KO | Durée |
|---|---|---|
| Examen | 0,5 ; 2,5 ; 3 ; 5,5 ; 8,5 ; 14 ; 22,5… min, comme 42_EXAM | la vraie durée (Exam Rank 02 : 3 h) |
| Révision (Entrée) | 0 ; 1 ; 2 ; 3 ; 5 min : le premier nouvel essai est gratuit | pas de limite |

Chaque grademe indique ce que coûterait un KO, et `status` montre quand le
prochain est autorisé. Chaque niveau réussi vaut 100 divisé par le nombre de
niveaux (25 points au rank 02), pour une note sur 100.

### Temps, reprise et historique

- En mode examen, quand le temps est écoulé, l'examen se termine (tout de
  suite en plein écran ; à la commande suivante dans l'interface texte) : un
  grademe en retard n'est pas corrigé. Tu es prévenu une fois, 10 minutes
  avant la fin.
- Terminal fermé, ou Ctrl+C ? Relance `./42pal` : il propose de reprendre
  ton examen, avec le même sujet ; le temps a continué de tourner.
- Chaque examen terminé est conservé dans `~/.42pal/history.json`, et
  chaque `grademe` (son sujet, son thème, OK ou KO) dans
  `~/.42pal/grades.json`. Dès qu'il y en a un, le premier menu propose
  **Progression** : combien d'examens tu as passés, tes meilleures notes, et
  les thèmes qui échouent le plus ; choisis-en un pour t'y entraîner tout de
  suite.
- `~/42pal_exam/rendu/` est aussi un dépôt git : `git add`, `git commit` et
  `git push` fonctionnent comme à l'examen, mais grademe corrige tes
  fichiers, qu'ils soient commités ou non.

## S'entraîner sur un thème

Choisis **Entraînement** dans le premier menu de `./42pal`, ou vas-y
directement :

```sh
./42pal practice                       # un menu des langages, puis des thèmes
./42pal practice --theme letter_rotation
```

Des sujets d'un même thème, l'un après l'autre : pas de chrono, pas
d'attente. Le premier menu de l'entraînement fait choisir entre C et
Python ; Retour dans le menu des thèmes y ramène (et Retour dans le menu des
langages ramène au premier menu de 42pal). Un `grademe` (`g`) réussi donne
le sujet suivant ; `next` (`n`) passe à un autre ; `finish` (`f`) arrête.
L'entraînement s'ouvre aussi en plein écran, sauf avec `--plain`.

## Tester tes projets

Choisis **Testeurs** dans le premier menu de `./42pal`, puis un testeur :

| Testeur | Projet | Ce qu'il vérifie |
|---|---|---|
| [libfterator](https://github.com/Blaeste/Libfterator) | libft, sujet v19.3 | le sujet (fichiers, Makefile, header, README, norme), les 43 fonctions, les fuites, les dépassements, les `malloc` qui échouent |
| [Pushterator](https://github.com/Blaeste/Pushterator) | push_swap, sujet de 2026 | le Makefile, le code, le README, les erreurs, le tri, les quatre stratégies et leur complexité, `--bench`, les benchmarks de 100 et 500, le checker du bonus, les fuites |
| [Linerator](https://github.com/Blaeste/Linerator) | get_next_line | le sujet (fichiers, header, la compilation avec et sans `BUFFER_SIZE`, les fonctions autorisées, README, norme), chaque `BUFFER_SIZE` de 1 à 10000000, l'entrée standard, les mauvais fd, les `read` et `malloc` qui échouent, la lecture au plus juste, le bonus, les fuites |
| [Printerator](https://github.com/Blaeste/Printerator) | ft_printf, sujet 12.1 | le sujet (Makefile, `ar`, header, libft, fonctions autorisées, README, norme), chaque conversion comparée à printf, chaque flag du bonus, des formats aléatoires, les `write` et `malloc` qui échouent, les fuites |

<p align="center">
  <img src="docs/images/testers.png" alt="Les résultats de Pushterator dans 42pal : les tests par suite, les avertissements, les comportements indéfinis" width="760">
</p>

La première fois, 42pal te demande l'autorisation avant de télécharger le
testeur : il clone la version prévue pour 42pal (un tag) dans
`~/.42pal/testers/` et vérifie son commit. Une version plus récente de 42pal
peut apporter une version plus récente du testeur ; il redemande alors avant
de mettre à jour. Rien d'autre n'utilise le réseau.

Choisis ensuite le dossier de ton projet. 42pal le cherche dans ton dossier
personnel (les dossiers avec un `libft.h` pour libfterator, avec un Makefile
qui construit push_swap pour Pushterator, avec un `get_next_line.c` pour
Linerator, avec un Makefile qui construit libftprintf.a pour Printerator),
en commençant par le dernier testé :

- en plein écran, la liste sous le chemin les affiche au fur et à mesure
  qu'ils sont trouvés ; tape un chemin et la liste le suit, avec les
  dossiers qu'il contient (★ pour un projet, `..` pour remonter). ↑↓ pour se
  déplacer, Entrée ouvre un dossier ou teste un projet, Tab complète ;
- en `--plain`, un petit shell : les dossiers trouvés par leur numéro, `ls`,
  `cd`, `test` (ou Entrée seule), `help`, Tab complète.

Le testeur travaille sur une copie, jamais sur tes fichiers. 42pal le montre
en direct : les vérifications du sujet au fur et à mesure, une barre de
progression des tests et les échecs dès qu'ils arrivent. Puis le rapport
complet, dans la langue de 42pal : chaque vérification du sujet, chaque
fonction avec ses tests en échec, les comportements indéfinis (non comptés),
le verdict et le log complet. `r` relance le test, `f` teste un autre
dossier. Avec Pushterator, Linerator et Printerator, `v` ouvre leur
visualiseur (du tri, des lectures, ou le comparateur entre ft_printf et
printf ; `Visualiser` (`Comparer` pour Printerator) en `--plain`) : 42pal
s'efface et revient quand tu le quittes.

<p align="center">
  <img src="docs/images/visualizer.png" alt="Le visualiseur de Pushterator : les piles a et b, l'opération en cours, les compteurs et le récapitulatif" width="760">
</p>

libfterator, Linerator et Printerator nécessitent Linux (ou WSL), `cc` et
`git` (et `make` pour libfterator et Printerator) ; Pushterator tourne aussi
sur macOS. Chacun fonctionne aussi seul, dans son propre clone :
`./libfterator /chemin/vers/libft`, `./pushterator /chemin/vers/push_swap`,
`./linerator /chemin/vers/get_next_line`, `./printerator
/chemin/vers/ft_printf`.

## Choisir la langue

Choisis **Réglages** dans le premier menu : les langues y sont listées,
chacune sous son propre nom (English, Français). Le choix s'applique tout de
suite et il est conservé dans `~/.42pal/settings.json` ;
`PAL42_LANG=fr ./42pal` le choisit pour une seule exécution.

En français, 42pal traduit ses menus et ses messages, les traces d'un
grademe (les titres, les verdicts, les messages de crash ; les commandes et
les sorties restent telles quelles) et les sujets : l'écran montre la
version française, écrite dans `subject.fr.txt` à côté de `subject.en.txt`.
Comme dans les sujets de 42, l'en-tête d'un sujet reste en anglais, tout
comme les noms des commandes et les invites `examshell>` et `practice>`. Les
testeurs donnent eux aussi leur rapport dans la langue de 42pal.

## Le catalogue

Neuf examens : les quatre examens de piscine et les cinq rangs du cursus. Un
étudiant choisit un des cinq rangs.

| Examen | Langage | Niveaux | Durée | Niveaux jouables aujourd'hui |
|---|---|---|---|---|
| Exam Rank 02 | C | 4 (25 points chacun) | 3 h | 1, 2, 3, 4 |
| Exam Rank 03 | Python | 6 (16,67 points chacun) | 3 h | 1 à 6 |
| Exam Rank 04 | Python | 4 (25 points chacun) | 3 h | 1 à 4 |
| Exam Rank 05 | Python | 3 (33,33 points chacun) | 3 h | 1 à 3 |
| Exam Rank 06 | Python | 2 (50 points chacun) | 3 h | 1, 2 |
| Piscine Exam 01 | C | 8 (12,5 points chacun) | 4 h | 1 à 8 |
| Piscine Exam 02 | C | 8 (12,5 points chacun) | 4 h | 1 à 8 |
| Piscine Exam 03 | C | 4 (25 points chacun) | 4 h | 1 à 4 |
| Piscine Final Exam | C | 4 (25 points chacun) | 8 h | 1 à 4 |

En Python, tu rends un fichier `.py` contenant la fonction demandée par le
sujet : un main de test l'importe, l'appelle et compare ce qu'elle renvoie à
la valeur attendue. Le sujet indique quels modules peuvent être importés (en
général aucun) et quels appels sont interdits (comme `sorted()`). Pour une
classe, le main de test construit l'objet et appelle ses méthodes l'une
après l'autre.

<details>
<summary><b>Les 89 exercices en C</b></summary>

| Exercice | Type | Thème | Variantes |
|---|---|---|---|
| `shift_letters` | programme | letter_rotation | 18 |
| `shift_words` | fonction | letter_rotation | 3 |
| `char_position` | fonction | string_length | 6 |
| `len_kinds` | fonction | string_length | 4 |
| `char_filter` | programme | common_chars | 11 |
| `split_fields` | fonction, fuites vérifiées | string_split | 7 |
| `print_range` | fonction (void, affiche) | print_digits | 10 |
| `arg_pick` | programme | pick_argument | 6 |
| `word_order` | programme | word_reverse | 13 |
| `number_facts` | programme | prime_factors | 9 |
| `base_string` | fonction, fuites vérifiées | base_to_string | 6 |
| `byte_rotate` | fonction | bit_rotate | 12 |
| `sequence_array` | fonction, fuites vérifiées | int_range | 10 |
| `list_drop` | fonction + header à rendre, fuites vérifiées | list_remove | 12 |
| `name_style` | programme | case_convert | 18 |
| `word_pick` | programme | find_word | 10 |
| `word_each` | programme | find_word | 6 |
| `base_print` | programme | print_in_base | 8 |
| `list_measure` | fonction, header fourni | list_walk | 10 |
| `number_read` | fonction | read_base_number | 11 |
| `tab_index` | fonction | array_search | 10 |
| `tab_sort` | fonction | array_sort | 8 |
| `nest_report` | programme | bracket_check | 9 |
| `longest_span` | programme | longest_part | 8 |
| `alpha_wave` | programme | alternating_alphabet | 11 |
| `alpha_back` | programme | backward_alphabet | 7 |
| `case_flip` | programme | case_swap | 12 |
| `case_zone` | fonction | case_swap | 4 |
| `calc_form` | programme | calculator | 11 |
| `replace_pick` | programme | char_replace | 8 |
| `replace_count` | fonction | char_replace | 4 |
| `letter_step` | programme | letter_step | 7 |
| `step_marks` | fonction | letter_step | 3 |
| `rev_part` | programme | reverse_print | 5 |
| `back_print` | fonction (void, affiche) | reverse_print | 3 |
| `repeat_rule` | programme | letter_repeat | 5 |
| `repeat_alloc` | fonction, fuites vérifiées | letter_repeat | 3 |
| `pointer_pair` | fonction | value_swap | 5 |
| `triple_swap` | fonction | value_swap | 4 |
| `copy_shape` | fonction | string_copy | 8 |
| `copy_part` | fonction | string_copy | 3 |
| `put_filter` | fonction (void, affiche) | string_print | 8 |
| `put_shape` | fonction (void, affiche) | string_print | 3 |
| `bip_bop` | programme | number_words | 8 |
| `count_words` | programme | number_words | 6 |
| `mirror_group` | programme | alphabet_mirror | 7 |
| `word_from_end` | programme | end_word | 8 |
| `merge_chars` | programme | merged_chars | 8 |
| `sentence_case` | programme | case_convert_back | 6 |
| `bit_check` | fonction | bit_test | 5 |
| `byte_show` | fonction (void, affiche) | bit_print | 5 |
| `dup_shape` | fonction, fuites vérifiées | string_dup | 5 |
| `compare_rule` | fonction | string_compare | 8 |
| `read_int` | fonction | read_number | 7 |
| `span_set` | fonction | char_span | 8 |
| `word_join` | programme | space_cleanup | 8 |
| `word_spread` | programme | space_spread | 6 |
| `caps_start` | programme | capitalize_first | 6 |
| `caps_end` | programme | capitalize_last | 6 |
| `prime_facts` | programme | prime_sum | 6 |
| `divisor_facts` | programme | common_divisor | 4 |
| `multiple_facts` | programme | common_multiple | 4 |
| `arg_measure` | programme | argument_count | 4 |
| `op_table` | programme | number_table | 8 |
| `hop_range` | fonction, fuites vérifiées | int_range_back | 6 |
| `hidden_trace` | programme | hidden_order | 6 |
| `int_to_text` | fonction, fuites vérifiées | number_to_string | 4 |
| `word_rotate` | programme | word_rotate | 4 |
| `list_sort_by` | fonction, header fourni, fuites vérifiées | list_sort | 8 |
| `zone_fill` | fonction | grid_fill | 5 |
| `letter_find` | programme | letter_search | 6 |
| `set_first` | programme | letter_or_fallback | 8 |
| `char_only` | programme | one_char | 8 |
| `char_line` | programme | one_char_end | 6 |
| `say_message` | programme | fixed_message | 6 |
| `count_down` | programme | digit_countdown | 6 |
| `param_from_end` | programme | last_argument | 6 |
| `rev_inplace` | fonction | string_reverse | 4 |
| `bit_flip` | fonction | bit_reverse | 3 |
| `match_trace` | programme | hidden_word | 6 |
| `list_loop` | fonction, header fourni | list_cycle | 3 |
| `list_each` | fonction, header fourni | list_apply | 4 |
| `set_run` | fonction | accept_span | 4 |
| `set_find` | fonction | set_search | 4 |
| `board_threat` | programme | grid_attack | 8 |
| `tape_script` | programme | tiny_interpreter | 6 |
| `byte_dump` | fonction | memory_dump | 4 |
| `flag_mask` | programme | option_flags | 6 |
| `expr_eval` | programme | postfix_calc | 3 |

</details>

<details>
<summary><b>Les 37 exercices en Python (rangs 03 à 06)</b></summary>

| Exercice | Type | Thème | Variantes |
|---|---|---|---|
| `nest_check` | fonction, rank 03 | bracket_balance | 6 |
| `key_sort` | fonction, rank 03 | multi_key_sort | 3 |
| `mirror_word` | fonction, rank 03 | palindrome_check | 3 |
| `grid_turn` | fonction, rank 03 | matrix_flip | 4 |
| `trace_letters` | fonction, rank 03 | subsequence_check | 3 |
| `char_mix` | fonction, rank 03 | shared_chars | 3 |
| `base_shift` | fonction, rank 03 | base_convert | 3 |
| `digit_steps` | fonction, rank 03 | digit_pairs | 4 |
| `letter_bag` | fonction, rank 03 | same_letters | 3 |
| `merge_twist` | fonction, rank 03 | sorted_merge | 3 |
| `char_balance` | fonction, rank 03 | char_multiset | 3 |
| `case_wave` | fonction, rank 03 | case_alternate | 3 |
| `shift_list` | fonction, rank 03 | list_rotate | 3 |
| `key_shift` | fonction, rank 03 | letter_shift | 3 |
| `turn_find` | fonction, rank 04 | rotation_check | 3 |
| `star_chart` | fonction, rank 04 | grid_plot | 3 |
| `common_sorted` | fonction, rank 04 | sorted_intersection | 3 |
| `merge_many` | fonction, rank 04 | k_way_merge | 3 |
| `mirror_parts` | fonction, rank 04 | palindrome_cuts | 3 |
| `need_order` | fonction, rank 04 | dependency_order | 3 |
| `window_stat` | fonction, rank 04 | window_max | 4 |
| `run_pack` | fonction, rank 05 | run_length | 3 |
| `path_fill` | fonction, rank 05 | spiral_fill | 3 |
| `slot_share` | fonction, rank 05 | interval_rooms | 3 |
| `loop_seek` | fonction, rank 05 | graph_cycle | 3 |
| `zone_count` | fonction, rank 05 | grid_regions | 4 |
| `grid_seek` | fonction, rank 05 | grid_word_search | 3 |
| `word_chain` | fonction, rank 05 | word_steps | 3 |
| `word_tree` | classe, rank 06 | prefix_tree | 3 |
| `string_pack` | fonction, rank 06 | string_packing | 3 |
| `task_plan` | fonction, rank 06 | task_schedule | 3 |
| `edge_spare` | fonction, rank 06 | extra_edge | 3 |
| `word_complete` | fonction, rank 06 | prefix_complete | 3 |
| `set_groups` | classe, rank 06 | disjoint_sets | 3 |
| `value_keeper` | classe, rank 06 | lru_cache | 3 |
| `top_heap` | classe, rank 06 | binary_heap | 3 |
| `cut_find` | fonction, rank 06 | graph_bridges | 2 |

</details>

Les sujets sont écrits pour 42pal : aucun vrai sujet d'examen ne se trouve
dans ce dépôt. Chaque thème de [themes.json](themes.json) reprend le style
d'un vrai sujet d'examen, aux niveaux où 42_EXAM le place, et un test le
vérifie. Un niveau tire un de ses styles, puis un exercice de ce style :
comme le vrai examen, qui tire un des sujets du niveau. Les niveaux des
rangs suivent les vrais examens (57 sujets pour l'Exam Rank 02, puis les
rangs en Python). Les 77 styles C et les 37 styles Python ont tous un
exercice.

## Signaler un problème

Un crash, une correction qui semble fausse, un sujet pas clair ? Ouvre une
issue sur GitHub (**Issues**, puis **New issue** : Bug ou Subject) et
colles-y ce qu'affiche cette commande :

```sh
./42pal --report
```

Elle donne la version de 42pal, celle de Python, le système, les outils et
l'examen en cours : rien de personnel, pas de code. L'aide de l'examshell
(`?`) le rappelle aussi.

Pour un problème sur un sujet précis, tape plutôt `report` (ou `r`) à
l'invite `examshell>` (ou `practice>`) : il écrit
`~/42pal_exam/reports/<date>_<nom>.md` avec les mêmes informations, le
sujet, ton code et la dernière trace, prêt à joindre à l'issue (en plein
écran, il est aussi copié dans le presse-papiers). Ce fichier contient ton
code : ne le partage que si tu le veux bien.

Un problème de sécurité se signale comme le dit [SECURITY.md](SECURITY.md),
jamais dans une issue publique.

## Contribuer

Avant d'envoyer une modification, lis [CONTRIBUTING.md](CONTRIBUTING.md)
(en anglais) : comment préparer le dépôt, tester ta modification et
l'envoyer.

Clone le dépôt : les archives des releases n'incluent ni les tests, ni le
plan, ni les solutions de référence (voir [.gitattributes](.gitattributes)).

Lance les tests (`unittest` de Python, rien à installer) :

```sh
python3 -m unittest
```

Vérifie que tout le catalogue est bien corrigé : chaque exercice a une
solution de référence (`ref.c`, ou `ref.py` en Python) qui doit passer
toutes ses variantes. Quand l'étudiant rend aussi un header, le header de
référence se trouve à côté de `ref.c`, sous son propre nom.

```sh
./42pal check-catalog
```

`./42pal check-catalog word_each set_find` ne vérifie que les exercices
nommés.

Un testeur de projets parle à 42pal comme le dit
[docs/CONTRACT.md](docs/CONTRACT.md) (en anglais) : ses arguments, son JSON
et les événements de `--stream`.

<details>
<summary><b>Comment fonctionne la CI</b></summary>

GitHub lance les tests à chaque push sur une branche et à chaque pull
request (pas pour un tag, ni pour `stable`, dont les commits ont déjà été
testés sur `main`), sur Python 3.10 et 3.13, avec clang comme `cc` (voir
[.github/workflows/tests.yml](.github/workflows/tests.yml)). Sur `main`, il
vérifie chaque exercice, puis avance la branche `stable`, celle que suivent
les installations, jusqu'au commit testé. Il pousse avec une deploy key
autorisée en écriture, dont la clé privée est le secret Actions
`STABLE_DEPLOY_KEY` (GitHub refuse qu'un push fait avec le token du
workflow modifie les workflows) ; sans elle, le job échoue, et
`git push origin <commit>:stable` avance `stable` à la main.

Sur les autres branches et les pull requests, il ne vérifie que ce qui a
changé et ce que ça peut casser ([tools/ci_scope.py](tools/ci_scope.py)) :
les exercices modifiés quand seuls des exercices ont changé, et tous les
exercices quand le cœur a changé. Un push de la doc seule ne lance rien,
même sur `main` : `stable` le récupère au prochain push validé, ou tout de
suite avec un lancement manuel (Actions, tests, Run workflow). Le même choix
fonctionne en local :
`PAL42_EXERCISES="word_each set_find" python3 -m unittest`.

Chaque pull request reçoit le check **all tests passed** : vert une fois les
tests passés sur les deux Python, et en quelques secondes quand elle ne
modifie que la doc (tout fichier `.md`, `docs/`, `LICENSE`, les modèles
d'issue). Pour tout le monde sauf le mainteneur, `main` exige une pull
request avec ce check au vert ; les force push et les suppressions de `main`
et de `stable` sont refusés.

</details>

| Dossier | Contenu |
|---|---|
| `pal42/` | le cœur : exercices, variantes, sujets, correction, testeurs de projets (sans affichage) |
| `pal42/cli/` | le terminal : examshell, entraînement, check-catalog, et le plein écran (`tui.py`, `tui.tcss`) |
| `pal42/locales/` | les traductions des textes de 42pal, un fichier par langue (`fr.json`) |
| `exercises/c/<nom>/` | un exercice : `exercise.py`, son `ref.c` (et le header que l'étudiant rend, s'il y en a un) |
| `exercises/python/<nom>/` | un exercice Python : `exercise.py` et son `ref.py`, qui contient la fonction de chaque variante |
| `exams/` | les examens : titre, langage, durée, commande de compilation (l'interpréteur en Python), attentes entre deux essais |
| `tests/` | les tests |

Les textes de 42pal sont écrits en anglais dans le code et traduits dans
`pal42/locales/<code>.json` ; un sujet est traduit dans
`exercises/<langage>/<nom>/locales/<code>.json`. `python3 tools/locales.py
check` indique ce qui manque à chaque langue, et `python3 tools/locales.py
new <code> "<Nom>"` en démarre une nouvelle.

Le plan du projet est dans [docs/plans/42pal.md](docs/plans/42pal.md) ;
celui des testeurs dans [docs/plans/testers.md](docs/plans/testers.md), et
celui des langues dans [docs/plans/languages.md](docs/plans/languages.md).

Pour essayer un testeur avant que son tag soit poussé, fais pointer 42pal
vers un clone local :
`PAL42_TESTER_LIBFTERATOR=/chemin/vers/libfterator ./42pal`. Le tag et son
commit sont dans [pal42/testers.py](pal42/testers.py).

## Licence

42pal a sa propre licence, dans [LICENSE](LICENSE) : chacun peut l'utiliser
gratuitement et écrire de nouveaux exercices pour lui, mais son code ne peut
être ni modifié ni réutilisé ailleurs ; les copies sont partagées sans
modification. Les bibliothèques de `vendor/` gardent leurs propres licences.

---

<p align="center">
  Si 42pal t'a aidé à valider un examen, une ⭐ aide d'autres étudiants à le trouver.
</p>
