<p align="center">
  <img src="docs/images/42pal.png" alt="42pal: the login screen of the examshell simulator for 42 students" width="760">
</p>

# 42pal — 42 Exam Trainer & Project Tester

[![tests](https://github.com/Blaeste/42pal/actions/workflows/tests.yml/badge.svg)](https://github.com/Blaeste/42pal/actions/workflows/tests.yml)
[![release](https://img.shields.io/github/v/release/Blaeste/42pal)](https://github.com/Blaeste/42pal/releases)
![python](https://img.shields.io/badge/python-3.10%2B-blue)
![platform](https://img.shields.io/badge/platform-Linux%20%7C%20WSL-lightgrey)

**An examshell simulator for 42 students.** Train for **Exam Rank 02 to 06**
and the **Piscine exams (01, 02, 03, Final)** on random variants of every
subject, graded on your machine like the moulinette. Then test your
**libft**, **ft_printf**, **get_next_line** and **push_swap**.

🇫🇷 [Lire en français](README.fr.md)

```sh
git clone -b stable https://github.com/Blaeste/42pal.git && cd 42pal && ./42pal
```

Runs on the campus machines: **no install, no sudo, no pip**.

- 🎲 **Random variants**: train on the skill, not on one subject learned by heart
- ⏱️ **Real exam rules**: levels, a timer, and a longer cooldown after each KO (or a relaxed revision mode)
- 🧾 **Moulinette-style traces**: a `cat -e` diff of what you printed against what was expected
- 🧪 **Project testers**: norm, Makefile, unit tests, memory leaks, and visualizers
- 📈 **Progress tracking**: your history, best grades, and the themes you fail most
- 🇬🇧 🇫🇷 English or French, subjects included

> The subjects are written for 42pal: no real exam subject is in this
> repository. Not affiliated with 42.

## Contents

- [Install](#install)
- [Take an exam](#take-an-exam)
- [Practice a single theme](#practice-a-single-theme)
- [Test your projects](#test-your-projects)
- [Language](#language)
- [The catalog](#the-catalog)
- [Report a problem](#report-a-problem)
- [Contributing](#contributing)
- [License](#license)

## Install

You need Linux with:

- Python 3.10 or newer (the system `python3` is enough);
- a C compiler available as `cc`, and `nm` (binutils);
- optionally, `valgrind` (memory leaks) and `git` (to push your rendu).

```sh
git clone -b stable https://github.com/Blaeste/42pal.git
cd 42pal
./42pal
```

You can also download the archive of the
[latest release](https://github.com/Blaeste/42pal/releases/latest), unpack
it and run `./42pal` inside. It contains only what 42pal needs to run: no
tests, no reference solutions. Updates go through git, so with the archive,
just download the next release.

**Updates.** A new version is released only once the CI passes on it: the
`stable` branch then moves forward to it. After you log in, `./42pal` tells
you and offers to update. If you accept, your clone moves forward to that
version (like `git pull`, never backwards) and 42pal restarts on it. A clone
of `main` switches to `stable` on its first update. It never asks for a
password: with no network, or a remote that requires one, it stays silent.
`PAL42_NO_UPDATE=1 ./42pal` turns the check off.

No `pip`, no virtual environment: the display libraries,
[textual](https://github.com/Textualize/textual) and
[rich](https://github.com/Textualize/rich), are bundled in `vendor/` (see
[vendor/README.md](vendor/README.md)).

## Take an exam

```sh
./42pal
```

<p align="center">
  <img src="docs/images/menu.png" alt="The 42pal main menu: piscine and cursus exams, practice, project testers, settings" width="760">
</p>

In a terminal, 42pal opens **full screen**. During an exam, the screen shows
the level, your grade, the time left (updated live), the subject, a log of
your commands, and the `examshell>` prompt where you type them.

| Key | Action |
|---|---|
| ↑ ↓ or `j` `k`, Enter, mouse | move through the menus |
| `Esc` | go back to the previous menu |
| `PgUp` / `PgDn` | scroll the subject |
| select with the mouse, then Ctrl+C (or Ctrl+Shift+C) | copy, e.g. a prototype or a header |
| double-click | select the whole subject |
| Shift+drag | use the terminal's own selection |
| click a path or a web address | open it: a file in its default app, a folder in the file manager, a page in the browser |
| Ctrl+C with nothing selected, or Ctrl+Q | quit |

Copying goes through the terminal, and through `xclip`, `xsel` or
`wl-copy` when one is installed. Links open with `xdg-open` (or `open` on
macOS). Use Ctrl+Shift+C in terminals that keep Ctrl+C for themselves.

`./42pal --plain` gives a line-by-line text interface; it is also used when
the input is not a terminal (answers piped in). In that mode, your terminal
opens paths with Ctrl+click, if it supports links.

1. **Log in** like at the real exam. The login defaults to your user name;
   the password can be anything: it is never checked or stored.
2. **Choose what to do**: the piscine exams (for pisciners), the cursus
   exams (for students), or practice (see
   [Practice a single theme](#practice-a-single-theme)). Then **choose the
   exam**: one of the 4 piscine exams, or one of the 5 cursus ranks. Then
   choose the **mode** (see below). Exam mode starts at level 1, like the
   real exam; revision mode lets you pick the **starting level** among those
   that have exercises. Each menu explains its options: the levels and
   duration of each exam, the cooldowns of each mode, the points per level.
   The last option goes back (Quit in the main menu).
3. **Read the subject**: it is shown on screen and written to
   `~/42pal_exam/subjects/<name>/subject.en.txt` (and to `subject.fr.txt`
   when 42pal is in French, see [Language](#language)).
4. **Write your code** in `~/42pal_exam/rendu/<name>/`.
5. **Type `grademe`** at the `examshell>` prompt.

<p align="center">
  <img src="docs/images/session.png" alt="An Exam Rank 02 session in 42pal: the subject, then the trace of a failed grademe in the log" width="760">
</p>

```
~/42pal_exam/
├── subjects/<name>/subject.en.txt   the subject
├── rendu/<name>/                    your code
└── traces/                          one trace per grademe
```

### Commands

| Command | Short | What it does |
|---|---|---|
| `grademe` | `g` | grades your work |
| `status` | `s` | shows the exam, level, subject, time spent and left, and when the next grademe is allowed |
| `report` | `r` | writes a report for an issue: the subject, your code, the last trace (see [Report a problem](#report-a-problem)) |
| `finish` | `f` | ends the exam and shows a summary |
| `back` | `b` | returns to the menus after a wrong click (asks first; Esc in full screen) |
| `help` | `?` | lists the commands |

`back` discards an exam with no grademe yet; after a grademe, the exam is
saved to your history as abandoned. In practice mode, you lose nothing.

Type the command (or its letter), then Enter. The up and down arrows recall
previous commands: up then Enter reruns the last one. The right arrow (full
screen) or Tab (text interface) completes a command. The screen stays
responsive while grading, and shows which test is running.

### What grademe checks

In C, your files are compiled with `cc -Wall -Wextra -Werror`, then:

- every file the subject expects must be present;
- no forbidden function may be used (only those under "Allowed functions");
- each test must not crash or run longer than 5 seconds, and must print
  exactly the expected output;
- for some exercises, `valgrind` must find no leak.

In Python, your file's syntax is checked first (`python3 -m py_compile`),
then:

- no module may be imported except those under "Allowed imports", and no
  call listed under "Forbidden" may be used (your code is scanned with
  comments and strings left out);
- each test calls your function (or your class's methods), which must not
  raise or run longer than 5 seconds, and must return exactly the expected
  value. The trace shows the call and both values:

```
= Test 2 =======================================================================
$> sort_by_digits(['a1', 'b22', 'c'])
--- student
+++ moulinette
-['a1', 'b22', 'c']$
+['b22', 'a1', 'c']$

Diff KO
```

**OK**: you move on to the next level, with a new subject. **KO**: the trace
is shown in the terminal and saved to `traces/` (the path is clickable).
Your lines are marked `-` and the expected ones `+`, displayed like
`cat -e`:

```
= Test 1 =======================================================================
$> ./forward_shift_2 | cat -e
--- student
+++ moulinette
+$

Diff KO
```

### Exam mode and revision mode

After a KO, you keep the same subject, and you must wait a little longer
before each new grademe. The mode, chosen after the exam, sets these
cooldowns and the time limit:

| Mode | Cooldown after the 1st, 2nd, 3rd… KO | Time limit |
|---|---|---|
| Exam | 0.5, 2.5, 3, 5.5, 8.5, 14, 22.5… min, like 42_EXAM | the real duration (Exam Rank 02: 3 h) |
| Revision (Enter) | 0, 1, 2, 3, 5 min: the first retry is free | none |

Each grademe tells you what a KO would cost, and `status` shows when the
next one is allowed. Each passed level is worth 100 divided by the number of
levels (25 points at Rank 02), for a grade out of 100.

### Timer, resume and history

- In exam mode, the exam ends when time is up (immediately in full screen;
  at the next command in the text interface): a late grademe is not graded.
  You get one warning, 10 minutes before the end.
- Closed the terminal, or pressed Ctrl+C? Run `./42pal` again: it offers to
  resume your exam with the same subject; the clock kept running.
- Every finished exam is saved in `~/.42pal/history.json`, and every
  `grademe` (its subject, its theme, OK or KO) in `~/.42pal/grades.json`.
  Once there is one, the main menu offers **Progress**: how many exams you
  took, your best grades, and the themes you fail most; pick one to
  practice it right away.
- `~/42pal_exam/rendu/` is also a git repository: `git add`, `git commit`
  and `git push` work like at the exam, but grademe grades your files
  whether they are committed or not.

## Practice a single theme

Choose **Practice** in the main menu of `./42pal`, or jump straight to it:

```sh
./42pal practice                       # pick a language, then a theme
./42pal practice --theme letter_rotation
```

You get subjects of one theme, one after another: no timer, no cooldown. The
first practice menu asks for C or Python; Back in the theme menu returns to
it (and Back in the language menu returns to the main menu). A passed
`grademe` (`g`) gives you the next subject; `next` (`n`) skips to another
one; `finish` (`f`) stops. Practice opens full screen too, unless you pass
`--plain`.

## Test your projects

Choose **Testers** in the main menu of `./42pal`, then a tester:

| Tester | Project | What it checks |
|---|---|---|
| [libfterator](https://github.com/Blaeste/Libfterator) | libft, subject v19.3 | the subject (files, Makefile, header, README, norm), all 43 functions, leaks, overflows, failed `malloc` |
| [Pushterator](https://github.com/Blaeste/Pushterator) | push_swap, 2026 subject | the Makefile, the code, the README, error handling, sorting, the four strategies and their complexity, `--bench`, the 100 and 500 benchmarks, the bonus checker, leaks |
| [Linerator](https://github.com/Blaeste/Linerator) | get_next_line | the subject (files, header, building with and without `BUFFER_SIZE`, allowed functions, README, norm), every `BUFFER_SIZE` from 1 to 10000000, standard input, invalid fds, failed `read` and `malloc`, minimal reads, the bonus, leaks |
| [Printerator](https://github.com/Blaeste/Printerator) | ft_printf, subject 12.1 | the subject (Makefile, `ar`, header, libft, allowed functions, README, norm), every conversion against printf, every bonus flag, random formats, failed `write` and `malloc`, leaks |

<p align="center">
  <img src="docs/images/testers.png" alt="Pushterator results in 42pal: tests by suite, warnings, undefined behaviors" width="760">
</p>

The first time, 42pal asks before downloading the tester: it clones the
version 42pal was built for (a tag) into `~/.42pal/testers/` and verifies
its commit. A newer 42pal may bring a newer tester version; it asks again
before updating. Nothing else uses the network.

Then pick your project folder. 42pal searches your home folder for
candidates (folders with a `libft.h` for libfterator, a Makefile that builds
push_swap for Pushterator, a `get_next_line.c` for Linerator, a Makefile
that builds libftprintf.a for Printerator), with the last one tested first:

- in full screen, the list below the path fills in as folders are found;
  type a path and the list follows, showing the folders inside it (★ marks a
  project, `..` goes up). ↑↓ to move, Enter opens a folder or tests a
  project, Tab completes;
- with `--plain`, a small shell: pick a found folder by its number, or use
  `ls`, `cd`, `test` (or just Enter), `help`; Tab completes.

The tester runs on a copy, never on your files. 42pal shows it working
live: the subject checks as they run, a progress bar of the tests, and
failures as they happen. Then comes the full report, in 42pal's language:
each subject check, each function with its failing tests, the undefined
behaviors (not counted), the verdict and the full log. `r` reruns it, `f`
tests another folder. With Pushterator, Linerator and Printerator, `v`
opens their visualizer (of the sort, of the reads, or the ft_printf vs
printf comparator; `Visualize` (`Compare` for Printerator) with `--plain`):
42pal steps aside and comes back when you close it.

<p align="center">
  <img src="docs/images/visualizer.png" alt="The Pushterator visualizer: stacks a and b, the current operation, the counters and the recap" width="760">
</p>

libfterator, Linerator and Printerator need Linux (or WSL), `cc` and `git`
(and `make` for libfterator and Printerator); Pushterator also runs on
macOS. Each one also works on its own, from its own clone:
`./libfterator /path/to/libft`, `./pushterator /path/to/push_swap`,
`./linerator /path/to/get_next_line`, `./printerator /path/to/ft_printf`.

## Language

Choose **Settings** in the main menu: it lists the languages, each in its
own name (English, Français). The choice applies immediately and is saved in
`~/.42pal/settings.json`; `PAL42_LANG=fr ./42pal` picks it for a single run.

In French, 42pal translates its menus and messages, grademe traces (titles,
verdicts, crash messages; commands and program output stay as they are) and
the subjects: the screen shows the French version, also written to
`subject.fr.txt` next to `subject.en.txt`. As in 42's own subjects, the
subject header stays in English, as do the command names and the
`examshell>` and `practice>` prompts. The testers also report in 42pal's
language.

## The catalog

Nine exams: the four piscine exams and the five cursus ranks. A student
picks one of the five ranks.

| Exam | Language | Levels | Time | Playable levels today |
|---|---|---|---|---|
| Exam Rank 02 | C | 4 (25 points each) | 3 h | 1, 2, 3, 4 |
| Exam Rank 03 | Python | 6 (16.67 points each) | 3 h | 1 to 6 |
| Exam Rank 04 | Python | 4 (25 points each) | 3 h | 1 to 4 |
| Exam Rank 05 | Python | 3 (33.33 points each) | 3 h | 1 to 3 |
| Exam Rank 06 | Python | 2 (50 points each) | 3 h | 1, 2 |
| Piscine Exam 01 | C | 8 (12.5 points each) | 4 h | 1 to 8 |
| Piscine Exam 02 | C | 8 (12.5 points each) | 4 h | 1 to 8 |
| Piscine Exam 03 | C | 4 (25 points each) | 4 h | 1 to 4 |
| Piscine Final Exam | C | 4 (25 points each) | 8 h | 1 to 4 |

In Python, you hand in a `.py` file containing the function the subject
asks for: a test main imports it, calls it and compares its return value
with the expected one. The subject says which modules may be imported
(usually none) and which calls are forbidden (such as `sorted()`). For a
class, the test main builds the object and calls its methods one after
another.

<details>
<summary><b>All 89 C exercises</b></summary>

| Exercise | Kind | Theme | Variants |
|---|---|---|---|
| `shift_letters` | program | letter_rotation | 18 |
| `shift_words` | function | letter_rotation | 3 |
| `char_position` | function | string_length | 6 |
| `len_kinds` | function | string_length | 4 |
| `char_filter` | program | common_chars | 11 |
| `split_fields` | function, leaks checked | string_split | 7 |
| `print_range` | function (void, prints) | print_digits | 10 |
| `arg_pick` | program | pick_argument | 6 |
| `word_order` | program | word_reverse | 13 |
| `number_facts` | program | prime_factors | 9 |
| `base_string` | function, leaks checked | base_to_string | 6 |
| `byte_rotate` | function | bit_rotate | 12 |
| `sequence_array` | function, leaks checked | int_range | 10 |
| `list_drop` | function + header handed in, leaks checked | list_remove | 12 |
| `name_style` | program | case_convert | 18 |
| `word_pick` | program | find_word | 10 |
| `word_each` | program | find_word | 6 |
| `base_print` | program | print_in_base | 8 |
| `list_measure` | function, header given | list_walk | 10 |
| `number_read` | function | read_base_number | 11 |
| `tab_index` | function | array_search | 10 |
| `tab_sort` | function | array_sort | 8 |
| `nest_report` | program | bracket_check | 9 |
| `longest_span` | program | longest_part | 8 |
| `alpha_wave` | program | alternating_alphabet | 11 |
| `alpha_back` | program | backward_alphabet | 7 |
| `case_flip` | program | case_swap | 12 |
| `case_zone` | function | case_swap | 4 |
| `calc_form` | program | calculator | 11 |
| `replace_pick` | program | char_replace | 8 |
| `replace_count` | function | char_replace | 4 |
| `letter_step` | program | letter_step | 7 |
| `step_marks` | function | letter_step | 3 |
| `rev_part` | program | reverse_print | 5 |
| `back_print` | function (void, prints) | reverse_print | 3 |
| `repeat_rule` | program | letter_repeat | 5 |
| `repeat_alloc` | function, leaks checked | letter_repeat | 3 |
| `pointer_pair` | function | value_swap | 5 |
| `triple_swap` | function | value_swap | 4 |
| `copy_shape` | function | string_copy | 8 |
| `copy_part` | function | string_copy | 3 |
| `put_filter` | function (void, prints) | string_print | 8 |
| `put_shape` | function (void, prints) | string_print | 3 |
| `bip_bop` | program | number_words | 8 |
| `count_words` | program | number_words | 6 |
| `mirror_group` | program | alphabet_mirror | 7 |
| `word_from_end` | program | end_word | 8 |
| `merge_chars` | program | merged_chars | 8 |
| `sentence_case` | program | case_convert_back | 6 |
| `bit_check` | function | bit_test | 5 |
| `byte_show` | function (void, prints) | bit_print | 5 |
| `dup_shape` | function, leaks checked | string_dup | 5 |
| `compare_rule` | function | string_compare | 8 |
| `read_int` | function | read_number | 7 |
| `span_set` | function | char_span | 8 |
| `word_join` | program | space_cleanup | 8 |
| `word_spread` | program | space_spread | 6 |
| `caps_start` | program | capitalize_first | 6 |
| `caps_end` | program | capitalize_last | 6 |
| `prime_facts` | program | prime_sum | 6 |
| `divisor_facts` | program | common_divisor | 4 |
| `multiple_facts` | program | common_multiple | 4 |
| `arg_measure` | program | argument_count | 4 |
| `op_table` | program | number_table | 8 |
| `hop_range` | function, leaks checked | int_range_back | 6 |
| `hidden_trace` | program | hidden_order | 6 |
| `int_to_text` | function, leaks checked | number_to_string | 4 |
| `word_rotate` | program | word_rotate | 4 |
| `list_sort_by` | function, header given, leaks checked | list_sort | 8 |
| `zone_fill` | function | grid_fill | 5 |
| `letter_find` | program | letter_search | 6 |
| `set_first` | program | letter_or_fallback | 8 |
| `char_only` | program | one_char | 8 |
| `char_line` | program | one_char_end | 6 |
| `say_message` | program | fixed_message | 6 |
| `count_down` | program | digit_countdown | 6 |
| `param_from_end` | program | last_argument | 6 |
| `rev_inplace` | function | string_reverse | 4 |
| `bit_flip` | function | bit_reverse | 3 |
| `match_trace` | program | hidden_word | 6 |
| `list_loop` | function, header given | list_cycle | 3 |
| `list_each` | function, header given | list_apply | 4 |
| `set_run` | function | accept_span | 4 |
| `set_find` | function | set_search | 4 |
| `board_threat` | program | grid_attack | 8 |
| `tape_script` | program | tiny_interpreter | 6 |
| `byte_dump` | function | memory_dump | 4 |
| `flag_mask` | program | option_flags | 6 |
| `expr_eval` | program | postfix_calc | 3 |

</details>

<details>
<summary><b>All 37 Python exercises (ranks 03 to 06)</b></summary>

| Exercise | Kind | Theme | Variants |
|---|---|---|---|
| `nest_check` | function, rank 03 | bracket_balance | 6 |
| `key_sort` | function, rank 03 | multi_key_sort | 3 |
| `mirror_word` | function, rank 03 | palindrome_check | 3 |
| `grid_turn` | function, rank 03 | matrix_flip | 4 |
| `trace_letters` | function, rank 03 | subsequence_check | 3 |
| `char_mix` | function, rank 03 | shared_chars | 3 |
| `base_shift` | function, rank 03 | base_convert | 3 |
| `digit_steps` | function, rank 03 | digit_pairs | 4 |
| `letter_bag` | function, rank 03 | same_letters | 3 |
| `merge_twist` | function, rank 03 | sorted_merge | 3 |
| `char_balance` | function, rank 03 | char_multiset | 3 |
| `case_wave` | function, rank 03 | case_alternate | 3 |
| `shift_list` | function, rank 03 | list_rotate | 3 |
| `key_shift` | function, rank 03 | letter_shift | 3 |
| `turn_find` | function, rank 04 | rotation_check | 3 |
| `star_chart` | function, rank 04 | grid_plot | 3 |
| `common_sorted` | function, rank 04 | sorted_intersection | 3 |
| `merge_many` | function, rank 04 | k_way_merge | 3 |
| `mirror_parts` | function, rank 04 | palindrome_cuts | 3 |
| `need_order` | function, rank 04 | dependency_order | 3 |
| `window_stat` | function, rank 04 | window_max | 4 |
| `run_pack` | function, rank 05 | run_length | 3 |
| `path_fill` | function, rank 05 | spiral_fill | 3 |
| `slot_share` | function, rank 05 | interval_rooms | 3 |
| `loop_seek` | function, rank 05 | graph_cycle | 3 |
| `zone_count` | function, rank 05 | grid_regions | 4 |
| `grid_seek` | function, rank 05 | grid_word_search | 3 |
| `word_chain` | function, rank 05 | word_steps | 3 |
| `word_tree` | class, rank 06 | prefix_tree | 3 |
| `string_pack` | function, rank 06 | string_packing | 3 |
| `task_plan` | function, rank 06 | task_schedule | 3 |
| `edge_spare` | function, rank 06 | extra_edge | 3 |
| `word_complete` | function, rank 06 | prefix_complete | 3 |
| `set_groups` | class, rank 06 | disjoint_sets | 3 |
| `value_keeper` | class, rank 06 | lru_cache | 3 |
| `top_heap` | class, rank 06 | binary_heap | 3 |
| `cut_find` | function, rank 06 | graph_bridges | 2 |

</details>

The subjects are written for 42pal: no real exam subject is in this
repository. Each theme in [themes.json](themes.json) follows the style of
one real exam subject, at the levels where 42_EXAM places it, and a test
enforces this. A level draws one of its styles, then one exercise of that
style, just as the real exam draws one of the level's subjects. The rank
levels follow the real exams (57 subjects for Exam Rank 02, then the Python
ranks). All 77 C styles and all 37 Python styles have an exercise.

## Report a problem

A crash, a grading that looks wrong, an unclear subject? Open an issue on
GitHub (**Issues**, then **New issue**: Bug or Subject) and paste the output
of:

```sh
./42pal --report
```

It shows the versions of 42pal and Python, your system, the available tools
and the exam in progress: nothing personal, no code. The examshell help
(`?`) mentions it too.

For a problem with a specific subject, type `report` (or `r`) at the
`examshell>` (or `practice>`) prompt instead: it writes
`~/42pal_exam/reports/<date>_<name>.md` with the same information plus the
subject, your code and the last trace, ready to attach to the issue (in
full screen, it is also copied to the clipboard). It contains your code, so
share it only if you want to.

Report a security problem as [SECURITY.md](SECURITY.md) says, never in a
public issue.

## Contributing

Before you send a change, read [CONTRIBUTING.md](CONTRIBUTING.md): how to
set up, test and send it.

Clone the repository: release archives leave out the tests, the plans and
the reference solutions (see [.gitattributes](.gitattributes)).

Run the tests (Python's `unittest`, nothing to install):

```sh
python3 -m unittest
```

Check that the whole catalog grades correctly: each exercise has a
reference solution (`ref.c`, or `ref.py` in Python) that must pass every
one of its variants. When the student also hands in a header, the reference
header sits next to `ref.c`, under its own name.

```sh
./42pal check-catalog
```

`./42pal check-catalog word_each set_find` checks only the named exercises.

A tester of projects talks to 42pal as [docs/CONTRACT.md](docs/CONTRACT.md)
says: its arguments, its JSON and the events of `--stream`.

<details>
<summary><b>How the CI works</b></summary>

GitHub runs the tests on every push to a branch and on every pull request
(not for tags, nor for `stable`, whose commits were already tested on
`main`), on Python 3.10 and 3.13, with clang as `cc` (see
[.github/workflows/tests.yml](.github/workflows/tests.yml)). On `main`, it
checks every exercise, then moves the `stable` branch, which installs
follow, forward to the tested commit. It pushes with a deploy key that has
write access, whose private key is stored in the `STABLE_DEPLOY_KEY`
Actions secret (GitHub does not let the workflow's own token push changes
to workflows). Without that secret, the job fails, and
`git push origin <commit>:stable` moves `stable` by hand.

On other branches and on pull requests, it checks only what changed and
what that could break ([tools/ci_scope.py](tools/ci_scope.py)): the changed
exercises when only exercises changed, and every exercise when the core
changed. A push of docs alone triggers nothing, even on `main`: `stable`
picks it up with the next green push, or right away with a manual run
(Actions, tests, Run workflow). You can make the same selection locally:
`PAL42_EXERCISES="word_each set_find" python3 -m unittest`.

Every pull request gets the check **all tests passed**: green once the
tests pass on both Pythons, and within seconds when it only changes docs
(any `.md` file, `docs/`, `LICENSE`, the issue templates). For anyone but
the maintainer, `main` requires a pull request with that check green; force
pushes and deletions of `main` and `stable` are refused.

</details>

| Folder | Contents |
|---|---|
| `pal42/` | the core: exercises, variants, subjects, grading, project testers (no display code) |
| `pal42/cli/` | the terminal side: examshell, practice, check-catalog, and the full-screen UI (`tui.py`, `tui.tcss`) |
| `pal42/locales/` | translations of 42pal's texts, one file per language (`fr.json`) |
| `exercises/c/<name>/` | one C exercise: `exercise.py`, its `ref.c` (and the header the student hands in, if any) |
| `exercises/python/<name>/` | one Python exercise: `exercise.py` and its `ref.py`, which holds the function for every variant |
| `exams/` | the exams: title, language, duration, compile command (the interpreter, for Python), retry cooldowns |
| `tests/` | the tests |

42pal's texts are written in English in the code and translated in
`pal42/locales/<code>.json`; a subject is translated in
`exercises/<language>/<name>/locales/<code>.json`.
`python3 tools/locales.py check` lists what each language is missing, and
`python3 tools/locales.py new <code> "<Name>"` starts a new one.

The project roadmap (in French) is in
[docs/plans/42pal.md](docs/plans/42pal.md); the testers' roadmap is in
[docs/plans/testers.md](docs/plans/testers.md), and the languages' roadmap
in [docs/plans/languages.md](docs/plans/languages.md).

To try a tester before its tag is pushed, point 42pal to a local clone:
`PAL42_TESTER_LIBFTERATOR=/path/to/libfterator ./42pal`. The tag and its
commit are set in [pal42/testers.py](pal42/testers.py).

## License

42pal has its own license, in [LICENSE](LICENSE): anyone may use it for
free and write new exercises for it, but its code may not be modified or
reused elsewhere, and copies must be shared unchanged. The libraries in
`vendor/` keep their own licenses.

---

<p align="center">
  If 42pal helped you pass an exam, a ⭐ helps other students find it.
</p>
