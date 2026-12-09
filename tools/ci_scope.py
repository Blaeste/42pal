"""Which exercises the tests of GitHub go through: only what changed, and what it can break.

	python3 tools/ci_scope.py BASE HEAD

prints "docs", "all", "none", or the names of the exercises changed between
the two commits. "docs": the workflow ends its tests at once, green. Else it
gives the scope to the tests in PAL42_EXERCISES: the tests that go through
every exercise (compiling each ref.c, check-catalog) then only go through
those. The other tests always run.

A push to main, or a run started by hand on main, checks everything: "all",
whatever changed. Once green, its commit goes to the installs (the branch
stable), so it must pass every test, not only those of what changed since
the push before: that one may have failed, leaving an exercise broken that
this push does not touch. GitHub tells the event and the branch in
GITHUB_EVENT_NAME and GITHUB_REF.

- the docs, which 42pal never reads: every .md wherever it is (the READMEs,
  CONTRIBUTING.md, the template of the pull requests...), docs/, LICENSE
  and the issue templates, the list of the paths-ignore of the pushes in
  .github/workflows/tests.yml. Alone, they are "docs": a push of them alone
  starts nothing, and a pull request gets its check at once, green. With
  other files, they change nothing to check;
- .gitignore and .gitattributes change nothing to check, but the tests run;
- files of exercises: those exercises only;
- the other tests, and the interface (pal42/cli/ but check.py, the report,
  the progress, the session, the updates, the cheat menu, the languages,
  the testers of projects):
  nothing more to check, they grade no exercise (their own tests run anyway,
  and tests/test_whole_exams.py still plays the shortest exam through the shell);
- anything else (pal42/, themes.json, exams/, the launcher, vendor/, the
  workflow, the helpers of the tests...) can change every exercise: "all".

A file moved counts at both ends: code moved into docs/ is still code.
With no base commit (a new branch), or when git cannot tell: "all".
"""

import os
import subprocess
import sys

# The docs: in step with the paths-ignore of the pushes in .github/workflows/tests.yml.
DOCS_EXTENSIONS = (".md",)
DOCS = ("LICENSE",)
DOCS_FOLDERS = ("docs/", ".github/ISSUE_TEMPLATE/")
# Changes that no exercise has to be checked for, though the tests run.
IGNORED = (".gitignore", ".gitattributes")

# The interface: it grades no exercise. pal42/cli/check.py is check-catalog itself.
INTERFACE = ("pal42/cli/", "pal42/report.py", "pal42/progress.py", "pal42/session.py", "pal42/update.py",
	"pal42/cheat.py", "pal42/cheat.pack", "pal42/i18n.py", "pal42/settings.py", "pal42/locales/",
	"pal42/testers.py")

# Tests that every exercise goes through, and what all the tests share.
TESTS_FOR_ALL = ("tests/__init__.py", "tests/helpers.py", "tests/test_reference.py", "tests/test_smoke.py",
	"tests/test_whole_exams.py")

def is_docs(file):
	"""Whether the changed `file` is docs: 42pal never reads it."""
	return file.endswith(DOCS_EXTENSIONS) or file in DOCS or file.startswith(DOCS_FOLDERS)

def scope(files):
	"""From the changed files: "docs", "all", "none", or the names of the changed exercises."""
	if files and all(is_docs(file) for file in files):
		return "docs"
	names = set()
	for file in files:
		if is_docs(file) or file in IGNORED:
			continue
		if file.startswith("tests/") and file not in TESTS_FOR_ALL:
			continue
		if file.startswith(INTERFACE) and file != "pal42/cli/check.py":
			continue
		parts = file.split("/")
		# exercises/<language>/<name>/<file>
		if parts[0] == "exercises" and len(parts) >= 4:
			names.add(parts[2])
			continue
		return "all"
	return " ".join(sorted(names)) or "none"

def checks_everything(environ):
	"""Whether this run of GitHub checks every exercise: a push to main, or a run started by hand on it."""
	return (environ.get("GITHUB_REF") == "refs/heads/main"
		and environ.get("GITHUB_EVENT_NAME") in ("push", "workflow_dispatch"))

def main(args, environ=os.environ):
	base, head = (args + ["", ""])[:2]
	if checks_everything(environ) or not base or set(base) == {"0"}:
		print("all")
		return 0
	try:
		# --no-renames: a file moved is changed at both ends. A rename would list
		# only its new path: code moved into docs/, or renamed to .md, would be docs.
		# -z: each path ends with a NUL, as it is; spaces would cut one in two.
		done = subprocess.run(["git", "diff", "--name-only", "--no-renames", "-z", base, head or "HEAD"],
			capture_output=True, text=True, timeout=30)
	except (OSError, subprocess.TimeoutExpired):
		print("all")
		return 0
	print("all" if done.returncode else scope([file for file in done.stdout.split("\0") if file]))
	return 0

if __name__ == "__main__":
	sys.exit(main(sys.argv[1:]))
