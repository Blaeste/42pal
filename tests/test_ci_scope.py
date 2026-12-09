"""Tests of tools/ci_scope.py: what the tests of GitHub check, from the files changed.

Run all the tests from the project root with: python3 -m unittest -v
"""

import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from runpy import run_path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
TOOL = run_path(str(ROOT / "tools" / "ci_scope.py"))
WORKFLOW = ROOT / ".github" / "workflows" / "tests.yml"
SCOPE = TOOL["scope"]
MAIN = TOOL["main"]

# Each kind of docs, in step with the paths-ignore of the pushes in .github/workflows/tests.yml.
DOCS = ("README.md", "README.fr.md", "CONTRIBUTING.md", "CODE_OF_CONDUCT.md", "SECURITY.md",
	".github/pull_request_template.md", "vendor/README.md", "exercises/c/word_each/notes.md", "docs/plans/42pal.md",
	"docs/images/exam.png", "LICENSE", ".github/ISSUE_TEMPLATE/bug.yml")

class TestScope(unittest.TestCase):
	def test_docs_only_are_said_docs(self):
		"""The workflow ends its tests at once for them: every .md wherever it is, docs/, LICENSE, the issue templates."""
		for changed in DOCS:
			with self.subTest(changed):
				self.assertEqual(SCOPE([changed]), "docs")
		self.assertEqual(SCOPE(list(DOCS)), "docs")

	def test_docs_with_other_files_change_nothing_to_check(self):
		self.assertEqual(SCOPE(["README.md", "pal42/grader.py"]), "all")
		self.assertEqual(SCOPE(["CONTRIBUTING.md", "exercises/c/word_each/ref.c", "docs/plans/42pal.md"]), "word_each")
		self.assertEqual(SCOPE(["SECURITY.md", "tests/test_cli.py"]), "none")

	def test_not_docs(self):
		"""Read by 42pal or git, or named like docs without being in the list: the tests run."""
		for changed in ("LICENSE.txt", "docs", "exercises/c/word_each/README", "tests/LICENSE", ".github/workflows/tests.yml"):
			with self.subTest(changed):
				self.assertNotEqual(SCOPE([changed]), "docs")

	def test_git_files_and_no_change_check_no_exercise_but_the_tests_run(self):
		self.assertEqual(SCOPE([".gitignore", ".gitattributes"]), "none")
		self.assertEqual(SCOPE([]), "none")

	def test_exercises_only_check_those_exercises(self):
		self.assertEqual(SCOPE(["exercises/c/word_each/ref.c", "exercises/python/key_sort/exercise.py",
			"exercises/c/word_each/exercise.py", "tests/test_rank02_more.py"]), "key_sort word_each")

	def test_the_core_or_the_catalog_files_check_everything(self):
		for changed in ("pal42/grader.py", "themes.json", "exams/rank02.json", "42pal", ".github/workflows/tests.yml",
				"tests/helpers.py", "tests/test_reference.py", "tests/test_whole_exams.py", "vendor/rich/text.py",
				"tools/ci_scope.py"):
			with self.subTest(changed):
				self.assertEqual(SCOPE(["exercises/c/word_each/ref.c", changed]), "all")

	def test_the_interface_changes_no_grading(self):
		"""The screens, the report, the progress...: their own tests run, not every exercise again."""
		self.assertEqual(SCOPE(["pal42/cli/tui.py", "pal42/cli/tui.tcss", "pal42/report.py", "pal42/progress.py",
			"pal42/session.py", "pal42/update.py", "pal42/cheat.py", "pal42/cheat.pack",
			"pal42/i18n.py", "pal42/settings.py", "pal42/locales/fr.json", "pal42/testers.py"]), "none")
		self.assertEqual(SCOPE(["pal42/cli/check.py"]), "all")
		self.assertEqual(SCOPE(["pal42/cli/display.py", "exercises/c/word_each/ref.c"]), "word_each")

	def test_other_tests_change_nothing_to_check(self):
		self.assertEqual(SCOPE(["tests/test_cli.py"]), "none")

class TestMain(unittest.TestCase):
	"""The command: a push to main checks every exercise, whatever changed since the push before.

	Its commit goes to the installs once green (the branch stable): a push that
	failed before it may have left an exercise broken that this one did not touch.
	"""

	def run_main(self, event, ref):
		"""What main prints for a change to the README alone, and whether it asked git."""
		diff = subprocess.CompletedProcess([], 0, "README.md\0", "")
		environ = {"GITHUB_EVENT_NAME": event, "GITHUB_REF": ref}
		with mock.patch("subprocess.run", return_value=diff) as run, redirect_stdout(io.StringIO()) as out:
			self.assertEqual(MAIN(["1234abc", "5678def"], environ), 0)
		return out.getvalue().strip(), run.called

	def test_a_push_to_main_or_a_run_by_hand_on_it_checks_everything(self):
		self.assertEqual(self.run_main("push", "refs/heads/main"), ("all", False))
		self.assertEqual(self.run_main("workflow_dispatch", "refs/heads/main"), ("all", False))

	def test_other_branches_and_pull_requests_check_what_changed(self):
		self.assertEqual(self.run_main("push", "refs/heads/try"), ("docs", True))
		self.assertEqual(self.run_main("pull_request", "refs/pull/3/merge"), ("docs", True))
		self.assertEqual(self.run_main("", ""), ("docs", True))

class TestRenames(unittest.TestCase):
	"""A file moved is changed at both ends: code moved into the docs is no docs (git diff sees a rename, else)."""

	def setUp(self):
		tmp = tempfile.TemporaryDirectory()
		self.addCleanup(tmp.cleanup)
		self.repo = Path(tmp.name)
		# git and ci_scope.py as on a pull request: no config of this machine, no GITHUB_REF of a run on main.
		self.env = {name: value for name, value in os.environ.items() if not name.startswith(("GIT_", "GITHUB_"))}
		self.env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_NAME="test",
			GIT_AUTHOR_EMAIL="test@example.com", GIT_COMMITTER_NAME="test", GIT_COMMITTER_EMAIL="test@example.com")
		self.git("init", "-q")
		# git's default, said: a rename is one path, the new one.
		self.git("config", "diff.renames", "true")
		for name in ("pal42/legacy.py", "docs/notes.md", "exercises/c/word_each/ref.c"):
			(self.repo / name).parent.mkdir(parents=True, exist_ok=True)
			# Enough lines for git to call the move a rename.
			(self.repo / name).write_text("".join(f"line {n} of {name}\n" for n in range(20)), encoding="utf-8")
		self.git("add", ".")
		self.git("commit", "-q", "-m", "first")

	def git(self, *args):
		subprocess.run(["git", *args], cwd=self.repo, env=self.env, check=True, capture_output=True, timeout=30)

	def scope_after_moving(self, source, target):
		(self.repo / target).parent.mkdir(parents=True, exist_ok=True)
		self.git("mv", source, target)
		return self.scope_of_a_commit()

	def scope_of_a_commit(self):
		"""Commit what changed, and what ci_scope.py says of it."""
		self.git("commit", "-q", "-m", "changed")
		done = subprocess.run([sys.executable, str(ROOT / "tools" / "ci_scope.py"), "HEAD~1", "HEAD"], cwd=self.repo,
			env=self.env, capture_output=True, text=True, timeout=30)
		self.assertEqual(done.returncode, 0, done.stderr)
		return done.stdout.strip()

	def test_the_core_moved_into_docs_checks_everything(self):
		self.assertEqual(self.scope_after_moving("pal42/legacy.py", "docs/legacy.py"), "all")

	def test_the_core_renamed_to_md_checks_everything(self):
		self.assertEqual(self.scope_after_moving("pal42/legacy.py", "pal42/legacy.md"), "all")

	def test_an_exercise_file_moved_into_docs_checks_that_exercise(self):
		self.assertEqual(self.scope_after_moving("exercises/c/word_each/ref.c", "docs/ref.c"), "word_each")

	def test_docs_moved_in_the_docs_stay_docs(self):
		self.assertEqual(self.scope_after_moving("docs/notes.md", "docs/plans/notes.md"), "docs")

	def test_a_path_with_spaces_is_one_path(self):
		"""Not two docs: "notes.md" and "docs/legacy.py"."""
		code = self.repo / "notes.md docs" / "legacy.py"
		code.parent.mkdir()
		code.write_text("x = 1\n", encoding="utf-8")
		self.git("add", ".")
		self.assertEqual(self.scope_of_a_commit(), "all")

class TestTheWorkflow(unittest.TestCase):
	"""ci_scope.py and .github/workflows/tests.yml say the same."""

	def setUp(self):
		self.text = WORKFLOW.read_text(encoding="utf-8")

	def test_a_push_of_docs_alone_starts_nothing_and_every_pull_request_starts(self):
		"""The paths-ignore of the pushes are the docs of ci_scope.py; a pull request has none: main requires its check."""
		ignores = re.findall(r"^ *paths-ignore: *(\[.*\]) *$", self.text, re.M)
		self.assertEqual(len(ignores), 1, "only the pushes ignore paths")
		push = self.text[self.text.index("\n  push:\n"):self.text.index("\n  pull_request:")]
		self.assertIn("paths-ignore", push)
		expected = ([f"**{extension}" for extension in TOOL["DOCS_EXTENSIONS"]]
			+ [f"{folder}**" for folder in TOOL["DOCS_FOLDERS"]] + list(TOOL["DOCS"]))
		self.assertEqual(sorted(json.loads(ignores[0])), sorted(expected))

	def test_the_check_main_requires(self):
		"""Its name is in the ruleset of main; always(): a skipped check would count as passed."""
		self.assertIn("    name: all tests passed\n    needs: tests\n    if: always()\n", self.text)
