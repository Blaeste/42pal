# Contributing to 42pal

Thanks for your help. 42pal is a personal project: fixes and ideas are
welcome as issues or pull requests, and the maintainer decides what goes
in. Issues and pull requests may be written in English or French.

## Before you start

- For anything bigger than a small fix (a feature, a new subject, a change
  to the grading), open an issue first, so we agree on it before you write
  code.
- A bug: open an issue with the **Bug** template and paste the output of
  `./42pal --report`. A subject that is wrong or unclear: the **Subject**
  template. See [Report a problem](README.md#report-a-problem).
- A security problem: never in a public issue. See [SECURITY.md](SECURITY.md).

## Set up

```sh
git clone -b main https://github.com/Blaeste/42pal.git
cd 42pal
PAL42_NO_UPDATE=1 ./42pal
```

- Work in a git clone: release archives leave out the tests, the plans and
  the reference solutions (see [.gitattributes](.gitattributes)).
- You need Python 3.10 or newer, `cc` and `nm`. With `valgrind` installed,
  the leak tests run too (they are skipped without it).
- Nothing to install: the core (`pal42/` outside `pal42/cli/`) uses the
  standard library only, and the display libraries are bundled in
  `vendor/`. `vendor/` is updated by the maintainer only, as
  [vendor/README.md](vendor/README.md) describes: if something there needs
  a change, open an issue.
- `PAL42_NO_UPDATE=1` turns off the update check: accepting an update moves
  a clone of `main` over to `stable`.

## Check your change

Run the tests from the root of the repository, on Python 3.10 and on a
recent Python 3. Nothing to set: the tests turn off the update check and
work in temporary folders.

```sh
python3 -m unittest
```

The whole run takes several minutes. To check only some exercises (the
other tests still run):

```sh
PAL42_EXERCISES="word_each set_find" python3 -m unittest
```

If you changed an exercise, check that its reference solution passes all
its variants (with no name, the whole catalog):

```sh
./42pal check-catalog word_each
```

If you changed a text 42pal prints, check that it has its translation:

```sh
python3 tools/locales.py check
```

It must print `fr: complete`.

On a pull request, GitHub runs the tests on Python 3.10 and 3.13, with
clang as `cc` and valgrind (see
[.github/workflows/tests.yml](.github/workflows/tests.yml)). It checks only
the exercises your change can break: those you changed, or all of them if
you changed the core ([tools/ci_scope.py](tools/ci_scope.py)). Every pull
request gets the check **all tests passed**, within seconds when it only
changes docs (any `.md` file, `docs/`, `LICENSE`, the issue templates).
For anyone but the maintainer, `main` takes only a pull request with that
check green.

## Rules of the code base

- **English output.** Everything 42pal prints is written in English in the
  code, through `t()` (`pal42/i18n.py`), and translated in
  `pal42/locales/fr.json`. A new or changed text needs its French
  translation: `tests/test_locales.py` fails until every text has one. A
  subject is translated in `exercises/<language>/<name>/locales/fr.json`.
- **The two READMEs are a pair.** A change to `README.md` goes into
  `README.fr.md` too, in French, and the other way round.
- **Every exercise has a reference solution** (`ref.c`, or `ref.py` in
  Python) that passes every one of its variants: `./42pal check-catalog`.
- **Small, focused commits** in the
  [Conventional Commits](https://www.conventionalcommits.org/) format
  (`feat`, `fix`, `docs`, `test`...), in English, whose subject is a full
  sentence that says the behavior. For example:
  `fix(tui): Esc during the search for projects stops the walk of the home folder`.
- **One topic per pull request.**

## Add a subject

Anyone may write new exercises and propose them (see [LICENSE](LICENSE)).
Open an issue first to say which style it covers. An exercise is a folder:

| Folder | Contents |
|---|---|
| `exercises/c/<name>/` | `exercise.py` (its variants, subject and tests), `ref.c`, the header the student hands in (if any), `locales/fr.json` |
| `exercises/python/<name>/` | `exercise.py`, `ref.py` (the function for every variant), `locales/fr.json` |

Start from an existing exercise of the same kind. `exercise.py` names its
theme; the themes, with the exams and levels where they appear, are in
[themes.json](themes.json), and the exams in `exams/`. The subjects are
written for 42pal: never copy a real exam subject, and no variant may be
the real subject (`tests/test_originality.py` checks the names). Then run
`./42pal check-catalog <name>` and `python3 tools/locales.py check`.

## Code of conduct and license

Everyone taking part follows the [code of conduct](CODE_OF_CONDUCT.md).

42pal has its own license, in [LICENSE](LICENSE): an exercise proposed to
this repository may be included in 42pal and distributed under that
license.
