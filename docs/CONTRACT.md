# The tester contract

How 42pal finds, starts and reads a tester of projects, field by field: what
a tester must give, what 42pal does with it, and what it leaves aside.

The code is the reference: `pal42/testers.py` (the registry, the install, the
run, the reading), `pal42/cli/display.py` (the drawing) and
`pal42/cli/tui.py` (`TesterScreen`, the full screen). What follows was
checked against the outputs of the four testers at the versions 42pal pins,
recorded in `tests/data/testers/` and replayed through 42pal's real code by
`tests/test_tester_goldens.py`:

| Tester      | Project       | Tag    | Commit    |
|-------------|---------------|--------|-----------|
| libfterator | libft         | v2.2.4 | `796dbec` |
| Pushterator | push_swap     | v1.3.5 | `0a1eb9e` |
| Linerator   | get_next_line | v1.1.7 | `3398b8a` |
| Printerator | ft_printf     | v1.0.7 | `5e38f26` |

In short: 42pal clones a tester at a pinned tag, runs its launcher on the
student's folder with `--json <file> --no-color --lang <code> --stream`,
shows the events of `--stream` as they come, then shows the report it reads
from the JSON file. It never parses what the tester prints for humans, and
never reads its exit code.

## 1. The registry

Each tester is a `Tester` in `TESTERS` (`pal42/testers.py`):

| Field                | Default             | Meaning |
|----------------------|---------------------|---------|
| `name`               | (required)          | Its name in the menus, and its folder: `~/.42pal/testers/<name>/`. |
| `project`            | (required)          | The project it tests ("Where is your libft?"). |
| `summary`            | (required)          | One line for the menu. Marked for translation (`pal42/locales/fr.json`). |
| `url`                | (required)          | Its git repository. |
| `tag`                | (required)          | The tag 42pal installs. |
| `commit`             | (required)          | The commit of that tag. An install whose commit differs installs nothing. |
| `launcher`           | (required)          | The program at the root of its repository. |
| `prefix`             | `""`                | Written before the name of each function its `suites` do not name (`ft_` for libfterator, which gives none). |
| `marker`             | `""`                | A file at the root of a project of its kind (`libft.h`): folders with it are offered, marked with ★. |
| `marker_text`        | `""`                | When set, the marker must also contain this text (a `Makefile` that speaks of `push_swap`). |
| `platforms`          | `("linux",)`        | The values of `sys.platform` it runs on (by prefix). On others it is listed, and says so. |
| `formats`            | `(1,)`              | The values of `format` 42pal reads from its JSON. |
| `languages`          | `("en", "fr")`      | The languages it speaks; 42pal asks for English otherwise. |
| `streams`            | `False`             | True when it gives its results as they come (`--stream`). The four pinned testers do. |
| `python`             | `True`              | True when its launcher is a Python script, run with 42pal's own Python; else it runs as it is. |
| `tests_title`        | `"The functions"`   | The title of its tests in the report and of its panel. Marked for translation. |
| `visualizer`         | `()`                | The arguments after the project that open its visualizer, if it has one (`("--visualize",)`). |
| `visualizer_label`   | `"Visualize"`       | What its own app calls the visualizer: the item of the menu after the results in plain mode (`"Compare"` for Printerator). Marked for translation. |
| `visualizer_hint`    | `"visualize"`       | The same, in lower case: the `v` key in the footer of the full screen (`"compare"`). Marked for translation. |
| `visualizer_summary` | `""`                | A short line on what it shows, beside the menu item (`"the sort, operation by operation"`); none by default. Marked for translation. |

## 2. Install and update

- **Download:** only when the student agrees, from the Testers menu. 42pal
  runs `git clone --quiet --depth 1 --branch <tag> <source> <tmp>`, where
  `<tmp>` is a new `~/.42pal/testers/.<name>-XXXXXXXX/` and `<source>` is
  the `url`, or `PAL42_TESTER_<NAME>` when that is set (a local clone, to
  try a tester; `<NAME>` in capitals). git never asks anything:
  `GIT_TERMINAL_PROMPT=0`, and ssh in batch mode unless `GIT_SSH_COMMAND` is
  set.
- **Check:** `git rev-parse HEAD` in the clone must be `commit`; otherwise
  nothing is installed. A push on the tester's branch changes nothing for
  42pal; a new tag comes with a new version of 42pal.
- **Swap:** the checked clone takes the place of the old copy. A copy
  changed by hand (`git status --porcelain` says something, or git fails)
  is never deleted: it is moved to `<name>.modified-<YYYYmmdd-HHMMSS>`.
  **What a tester builds or writes in its own folder (builds, logs, caches)
  must be in its `.gitignore`**, or each update sets the copy aside.
  libfterator writes its log in `out/`, which its `.gitignore` lists.
- **State:** `missing` (no launcher file), `outdated` (another commit than
  `commit`: 42pal offers the update), `ready`. Without git, a copy that is
  there counts as ready.
- **Leftovers:** a `.<name>-*` clone older than one hour is what a killed
  42pal left, and is removed at the next install.
- The network is used by the install only.

## 3. The run

### The command

```
[<python of 42pal>] ~/.42pal/testers/<name>/<launcher> <project> --json <results> --no-color --lang <code> [--stream]
```

| Argument            | Value |
|---------------------|-------|
| `<python of 42pal>` | `sys.executable`, only when `python` is True. |
| `<project>`         | The student's folder, as an absolute path in practice (42pal resolves what the student types or picks). |
| `--json <results>`  | `results.json` in a new temporary folder (`42pal-tester-*`), deleted after the run. |
| `--no-color`        | Always. |
| `--lang <code>`     | 42pal's language when `languages` has it, else `en`. Always given. |
| `--stream`          | When the tester `streams` **and** its copy is at the pinned commit (an older copy may not know it). The plain mode and the full screen both ask for it. Without it, the report has no planned total (section 4, The verdict). |

The recorded commands in `tests/data/testers/<name>/recorded.json` add only
the tester's own options that keep a recording short (`--no-norm`,
`--no-valgrind`, `--runs 2`); 42pal never passes them.

### Where and how it runs

- **Folder:** the tester's folder, `~/.42pal/testers/<name>/`.
- **Environment:** 42pal's own, unchanged.
- **Input:** `/dev/null`.
- **Output:** stdout and stderr are merged into one pipe, read as text in the
  locale's encoding, bad bytes replaced.
- **Session:** the tester leads a new session and process group. When its
  launcher ends, 42pal kills that whole group (SIGKILL): nothing the tester
  started in it is left running.
- **Stop:** 42pal stopped (SIGHUP, SIGTERM, or Ctrl+Q in the full screen
  while the tester runs) kills the group at once; no report is shown.
- **The project:** 42pal makes no copy of it. The four testers copy the
  project themselves before building; a new tester should too, and never
  write into the student's folder.
- **Exit code:** never read. (In the goldens, Pushterator exits 0 on its
  passing run and 1 on its error run; the others exit 1 on both, as their
  fakes fail something.)

### The results

After the run, 42pal reads `<results>`. Whatever goes wrong becomes a report
with an error, never a crash of 42pal:

| What happened                                  | What 42pal shows |
|------------------------------------------------|------------------|
| The launcher is missing                        | "`<tester>` is not installed." |
| It cannot start (`OSError`)                    | "`<tester>` could not start.", with the system's error. |
| It runs longer than `RUN_TIMEOUT` (600 s)      | "`<tester>` took more than 600 s." The group is killed; the results are not read. |
| No `<results>` file                            | "`<tester>` gave no results.", with the last 20 printed lines. |
| Not UTF-8, not JSON, too deep                  | "`<tester>` gave results 42pal cannot read.", with the error and the last 20 lines. |
| Not a JSON object, or of the wrong shape (section 4) | The same title, with what is wrong. |
| `format` not in `formats`                      | "`<tester>` gave results in format N: update 42pal to read them." |
| An unexpected error in 42pal                   | "`<tester>` failed in an unexpected way." |

The lines a tester prints that are not events are used for nothing else
than those last 20 lines.

## 4. The JSON, format 1

`<results>` holds one UTF-8 JSON object, written in every case, also when
the tester could not test (then with `error`). From Linerator's golden,
shortened:

```json
{"format": 1, "tester": "linerator", "version": "1.1.7", "lang": "en", "seed": 42, "log": null,
 "error": null, "notes": [],
 "conformity": [{"key": "files.mandatory", "group": "Files", "label": "The 3 files of the subject at the root",
                 "status": "OK", "detail": ""}],
 "tests": [{"name": "buffer_1/empty", "status": "PASS", "detail": "0 lines", "ms": 0}],
 "suites": [{"key": "buffer_1", "name": "BUFFER_SIZE=1", "group": "BUFFER_SIZE", "label": "1", "tests": 16}]}
```

Every text field is read as text, whatever it is: `null` is empty, anything
else (a number, a list) is written out, a lone surrogate becomes `?`. A field missing is the
same as `null`.

### Top level

| Field        | Type                    | What 42pal does |
|--------------|-------------------------|-----------------|
| `format`     | `1`                     | Required: must be in the tester's `formats`. |
| `conformity` | list of objects or null | The checks of the subject (below). |
| `tests`      | list of objects or null | The tests (below). |
| `error`      | object or null          | `{title, detail}` when the tester could not go to the end (below). |
| `notes`      | list or null            | Each note that is not `null` is shown in yellow, `! <note>`, before the verdict. |
| `log`        | text or null            | The path of the tester's full log: shown as "Full log: `<path>`", a link, `~` for the home folder. Only a non-empty text without NUL. |
| `suites`     | list or null            | The names and the panel of the suites (below). Optional. |
| `lang`       | text                    | Read (else `en`), shown nowhere. |
| `tester`, `version`, `seed`, `bench` | any | Ignored (section 7). |

The shape is checked before anything is read: `conformity`, `tests`,
`notes` and `suites` must be lists, the items of `conformity` and `tests`
objects, and `error` an object, unless they are `null`. Otherwise the report
is an error that names the field.

### `conformity`: the checks of the subject

| Field    | What 42pal does |
|----------|-----------------|
| `key`    | Read, shown nowhere. |
| `group`  | A heading each time it changes from one check to the next: give the checks of a group together. |
| `label`  | The line of the check. |
| `status` | `OK` and `KO` are counted (`subject OK/(OK+KO)`); a `KO` makes the verdict KO. Any other status (`SKIP`, `WARN`...) is shown, not counted, and fails nothing. |
| `detail` | Shown under a check whose status is not `OK`: its first 6 lines (2 live). |

Colors: `OK` green, `KO` red, `WARN` yellow, `SKIP` dim, any other red.

### `tests`

| Field    | What 42pal does |
|----------|-----------------|
| `name`   | `<function>/<case>`. The part before the first `/` is the function or the suite, the rest the case. The tests of one function must come together: they are grouped in their order, a new group each time the function changes. |
| `status` | `PASS` passes. `INFO` is an undefined case: shown, never counted. `WARN` counts as passed, and is listed after the failures. Anything else is a failure (`FAIL`, `OOB`, `CRASH`, `LEAK`...). |
| `detail` | Under a failure or a warning: its first 6 lines (1 live). |
| `ops`    | An integer (not `true` or `false`), else nothing: the operations of a run, drawn only in a benchmark row (below). |
| `ms`, `level` | Ignored. |

Colors: `PASS` green, `INFO` cyan, `WARN` yellow, any other red.

How the report draws them:

- Each function: `<name> ..... passed/total`, where `<name>` is the `name`
  of its suite when `suites` has it, else `prefix` + the function. Then its
  failures and warnings, each with its case and detail.
- A function whose tests all have the status `MISSING`: one line with the
  first detail (libfterator, for a function absent from the library).
- More than 2 failures, all its counted tests failing with the same detail:
  one line, "all N".
- A function with only `INFO` tests: "not measured", with the first line of
  the first detail.
- The function `info` (`info/<case>`): the undefined cases, listed apart,
  each with the first line of its detail, never in a score. Give them the
  status `INFO`: a failure status there still makes the verdict KO.

### `error`

`{"title": ..., "detail": ...}` when the tester could not test, or stopped
before the end. The title is shown in red (`✗ <title>`), the detail in a red
box when it is not empty. An empty title becomes "`<tester>` stopped before
the end."; an empty object counts as no error. The checks and the tests done
before the error are still shown. The pinned testers give `"tests": []` when
the tests could not run; libfterator gives those it has when its test runner
stops before the end.

### `suites`: names and panel (optional)

When a tester gives `suites`, 42pal names its suites as it does and draws its
panel on the side of the full screen, like the tester on its own. Each row:

| Field    | Fallback          | What 42pal does |
|----------|-------------------|-----------------|
| `key`    | required, a text  | The function part of the names of its tests. A row without it is skipped. |
| `name`   | `key`             | Replaces the key in the report and in the live failures (`BUFFER_SIZE=1`). |
| `group`  | `""`              | The heading of its rows in the panel; give the rows of a group together. |
| `label`  | `name`, then `key`| The row in the panel (cut at 22 characters). |
| `tests`  | `0`               | How many cells the row has (a count: an integer of 0 or more). |

A **benchmark row** (Pushterator's `bench_100`, `bench_500`) also has:

| Field    | Fallback | What 42pal does |
|----------|----------|-----------------|
| `levels` | none     | Best first: `[{"key", "name", "under"}]`, `name` falling back to `key`, `under` an integer. The row is a benchmark only when one level at least has a `key` and an integer `under`. |
| `unit`   | `""`     | Said in the report: "good under 1500 operations". |
| `short`  | `label`  | Its name in the verdict: `100: good`. |

The level of a count is the first level whose `under` is above it; none is
"not validated". The worst run decides the level of the row. 42pal works the
levels and the best, average and worst counts out from the `ops` of the
row's tests: it never reads Pushterator's `bench`, and the goldens test
checks that it finds the same. A benchmark row gets a section of its own
after the tests (level, counts, a bar to its lowest level, the next level to
reach), bars in the panel (one a run, colored by its level), and its level
in the verdict. A run that fails without `ops` is listed under it.

### The verdict

`✓ OK` when there is no error, no `KO` check, no failed test and no planned
test that counts and never ran, else `✗ KO`; then `subject OK/counted` when
there are checks, `tests passed/counted` when there are tests outside `info`
(or planned tests that count and never ran), and `<short>: <level>` for each
benchmark row that has runs. For Pushterator's golden:

```
✓ OK  subject 14/14 · tests 239/239 · 100: good · 500: good
```

In the full screen the verdict is also in the header.

**A run that stops.** When the run streams, 42pal keeps the last `plan`
(section 5). If fewer results came, the tests of the plan that count and
never ran are added to the counted ones, none of them passed: the plan's
`counted` (or the sum of its suites) minus the results outside `info` that
came, never more than the tests that never ran. They make the verdict `✗ KO`
even without an `error`. Undefined cases that never ran change nothing:
when only they are missing, nothing is added. libfterator's test runner
killed after 490 of its 539 tests, which all passed, gives "The functions
490/499" and `tests 490/499`, as its own summary says, and the progress line
490/539: its 40 `info/` cases come last, and its plan gives `counted` since
v2.2.4. A plan that gives neither `counted` nor `suites` counts every test
that never ran, undefined cases too (libfterator up to v2.2.3: 490/539). A
plan smaller than the results takes nothing away; a complete run adds
nothing. A test planned to count that ends as an undefined case at run time
(Printerator's `malloc_failures/no_malloc`, when ft_printf never calls
malloc) counts as not passed when it never ran: in Printerator's golden, a
run cut just before it counts 408 tests, the complete run 407. A run without
`--stream` (a copy at another commit than the pin, or no git) has no plan,
and format 1 has no planned total: it counts only the results in the JSON.

## 5. The events of `--stream`

With `--stream`, the tester prints one event a line as it goes, flushed at
once, besides writing the JSON at the end. A line is an event when it starts
with `{` (first character) and is a JSON object with an `event` key; any
other line is kept for the error tail. Events are read on the merged output:
print them on stdout.

| Event   | Fields                                   | What 42pal does |
|---------|------------------------------------------|-----------------|
| `start` | `tester`, `version`, `lang`              | Nothing but the progress line, drawn again (at once in the full screen). |
| `step`  | `step`: `subject`, `build` or `tests`    | The progress line: "the subject: N checks", "building the tests…", "tests done/total ━━── N KO"; any other value, or none, "is starting…". |
| `check` | `key`, `group`, `label`, `status`, `detail` | Like an item of `conformity`: shown live in the full screen, under "The subject". |
| `plan`  | `tests`, `counted` (optional), `suites` (optional) | `tests` (a count) is the total of the progress line. `counted` (a count, optional) is how many of them count, those outside `info`; without it, the sum of the `tests` of `suites` stands for it (the -erators give no row for `info`). `tests` and `counted` make the total of the report when the run stops before its end (section 4, A run that stops). `suites`, when not empty, the rows of the panel (same shape as in the JSON). It may come again: the last one wins, `counted` too. A `tests` that is not a count, or an empty `suites`, keeps the one before; `counted` comes from the last plan alone (one that is not a count is absent): a last plan with neither `counted` nor `suites` counts every test that never ran. |
| `phase` | `phase`                                  | Nothing but the progress line, drawn again (at once in the full screen). |
| `test`  | `name`, `status`, `detail`, `ms`, `ops` (optional), `level` (optional) | Like an item of `tests`: one more done; a failure is shown live (`<suite> · <case>`, the first line of its detail); its cell in the panel. |
| `error` | `title`, `detail`                        | The progress line, drawn again at once: a run that stops shows its last count. The error itself comes from the JSON. |

`EVENTS` in `pal42/testers.py` lists these seven. At run time an event of
another kind is consumed and changes nothing; the goldens test fails on it,
so that 42pal and this file learn it before 42pal pins the tester.

**Order**, as the pinned testers give it:

```
start, step subject, check..., [step build], plan, step tests, [phase, test...]..., [plan], ...
start, step subject, check..., error                       (the tester cannot test)
```

- Only libfterator has a `build` step; it sends no `phase` and one `plan`
  with `counted` and without `suites`.
- Linerator and Printerator send a second `plan`, smaller, when the project
  calls malloc fewer times than they planned to make it fail (254 then 239
  tests in Linerator's golden).
- The `test` events are the tests of the JSON, in the same order. The
  `check` events are its checks, maybe in another order: libfterator checks
  the files after the functions, and its report puts them first.
- The `error` event comes last, most often after the checks. Each of the
  four sends it right after `start` for a file of the project it cannot
  read (section 7, Worth knowing); libfterator also after `step build` (its
  tests do not build with this libft) or after its tests (they stopped
  before the end).

**What the student sees while it runs:**

- **Plain mode:** a spinner with the progress line only, then the report.
- **Full screen:** the progress line in the activity bar (at most every
  0.1 s for a test that does not fail, but at once for the last test and for
  every other event: `start`, a step, a check, a plan, `phase`, a failure,
  an error), the checks under "The subject", the failures under "Failed so
  far", and the panel of the suites from 100 columns. At the end the report
  takes the place of all that, and the panel shows the final results.

## 6. Limits and timeouts

| What                                              | Limit |
|---------------------------------------------------|-------|
| A run (`RUN_TIMEOUT`)                             | 600 s, then the group is killed |
| A clone (`CLONE_TIMEOUT`)                         | 120 s |
| `git rev-parse`, `git status` on a copy           | 10 s |
| A clone left by a killed 42pal                    | removed after 1 hour |
| The printed lines kept for an error               | the last 20 |
| A detail in the report                            | 6 lines (2 for a live check, 1 for a live failure) |
| A panel label                                     | 22 characters |
| The panel of the suites                           | from 100 columns, full screen only |
| The search for projects (`marker`)                | the home folder, 4 levels deep, 5000 folders, hidden folders and tool folders skipped; `marker_text` in the first 20000 characters of the marker |

The folder tested last is kept in `~/.42pal/settings.json`
(`"testers": {"<name>": {"project": "<path>"}}`) and offered first.

**The visualizer**, when the tester has one, is offered after the results
(`v` in the full screen, a menu choice in plain mode), under the name its
own app gives it (`visualizer_label`, `visualizer_hint`,
`visualizer_summary`), only on a copy at the pinned commit (a ready copy):

```
[<python of 42pal>] ~/.42pal/testers/<name>/<launcher> <project> <visualizer...> --lang <code>
```

It runs on 42pal's terminal, with the keyboard and Ctrl-C, and 42pal waits
for it. In the full screen it runs as a job, in a process group of its own
in the foreground, and 42pal takes the terminal back when it ends; in plain
mode 42pal starts it with `subprocess.run`.

## 7. What the testers and 42pal do not share

### Given by the testers, ignored by 42pal

- JSON `tester`, `version`, `seed`: ignored (the goldens test checks
  `version` against the pin).
- JSON `lang`: read, shown nowhere.
- JSON `bench` (Pushterator): ignored; 42pal works the benchmarks out from
  the `ops` of the tests and the `levels` of the suites.
- `ms` of every test, in the JSON and in the events.
- `level` of a test (Pushterator's `bench_N` runs that reach one).
- `ops` of a test outside a benchmark row: Pushterator gives it on 219 tests
  of its golden (`sorted`, `size_*`, `random`, `strategy_*`, `bench_mode`...),
  drawn nowhere.
- `key` of a check: shown nowhere.
- The fields of the events `start`, `phase` and `error`: each of them only
  draws the progress line again (section 5). The error comes from the JSON.
- The exit code, and the lines that are not events (except in an error's
  tail).

### Read by 42pal, given by no pinned tester (or not in the goldens)

No field 42pal needs is missing from the pinned testers. What 42pal can
read and the goldens never contain:

- `suites` from libfterator: its functions are named with `prefix`, and it
  has no panel.
- `log` from Pushterator, Linerator and Printerator (`null`): no "Full log"
  line.
- `notes`, except the one in Printerator's golden: the bonus is not tested
  (no bonus rule, or `make bonus` fails). libfterator gives one when it took
  the functions missing with `make` from `make bonus`, Linerator one with the
  `BUFFER_SIZE` that fail, Printerator another with the conversions that
  fail. Pushterator gives none (always `[]`).
- The `build` step from Pushterator, Linerator and Printerator.
- A check of status `WARN`: the four testers can give some (a README that
  does not say how AI was used...).
- A test of status `MISSING`: libfterator gives it for a function absent
  from the library, never in its golden, whose fake library has all of them.
- A `detail` for an error: libfterator's is `""` in its golden, an empty
  folder (no red box), else mostly the end of what make printed, or why its
  tests did not build or stopped; any of the four gives the files it cannot
  read (Worth knowing, below).
- An `error` with tests: libfterator's, when its test runner stops before the
  end (section 4).
- A `plan` with neither `counted` nor `suites`, as libfterator gave up to
  v2.2.3: a run that stops counts every test that never ran (490/539,
  section 4). The goldens test takes `counted` out of the plan of
  libfterator's stopped run to check it, and checks that plan as v2.2.4
  gives it too (490/499).

### Worth knowing

- When push_swap builds, Pushterator's checks go Makefile, Code, then
  Makefile again: 42pal heads the group "Makefile" twice, in the report and
  live.
- libfterator's live checks come in another order than its report: the files
  after the functions live, first in the report.
- **The copy of the project** (the four testers): a link that leads inside
  the project stays a link to the same place inside the copy, even when it
  gives the whole path; one that leads out of the project is not copied (at
  42, git pushes the link, not what it points to), so make in the copy never
  writes into a folder of the student through a link. A file of the project
  the tester cannot read (no read right, a folder that can be listed but not
  entered, a named pipe, a socket) stops the run before any check: the error
  "Unreadable file in the project: X" (or "N unreadable files in the
  project: X, Y, Z, …"), whose detail lists each file with its reason (10 at
  most), and only the `start` and `error` events. For a folder that can be
  listed but not entered, they name the files in it. Pushterator, Linerator
  and Printerator exit with 1, libfterator with 2. 42pal shows it like any
  other error.

## 8. Adding a tester, or a new version

1. **In the tester:** speak this contract (`--json`, `--no-color`, `--lang`,
   and `--stream` if it can), list what it builds and writes in its
   `.gitignore`, tag the version and push the tag before 42pal pins it.
2. **In `pal42/testers.py`:** add or change its `Tester` with `tag` and
   `commit` (`git rev-parse <tag>^{commit}`), and what applies of
   `platforms`, `python`, `streams`, `marker`, `visualizer` and its names...
3. **Translations:** the French of `summary`, `tests_title` and the names of
   its visualizer in `pal42/locales/fr.json`.
4. **The goldens:** a new tester needs a recipe in `RECIPES` of
   `tools/record_tester_goldens.py` (how its own tests make a fake project,
   and the options that keep the run short). Then record, from a local clone
   to avoid the network:

   ```sh
   PAL42_TESTER_<NAME>=/path/to/a/clone python3 tools/record_tester_goldens.py <name>
   ```

   Read the diff of `tests/data/testers/<name>/`: it is what changes for
   42pal. Commit the goldens with the pin.
5. **Run the tests:** `python3 -m unittest`. `tests/test_tester_goldens.py`
   fails when a golden is not of the pinned version ("goldens recorded from
   v1.3.4, 42pal pins v1.3.5: run python3 tools/record_tester_goldens.py
   pushterator") and on an event 42pal does not know: add it to `EVENTS`,
   to `Progress.update` if 42pal should use it, and to this file.
