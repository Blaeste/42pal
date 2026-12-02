"""Tests of tools/ci_scope.py: what the tests of GitHub check, from the files changed.

Run all the tests from the project root with: python3 -m unittest -v
"""

import io
import subprocess
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from runpy import run_path
from unittest import mock

TOOL = run_path(str(Path(__file__).resolve().parent.parent / "tools" / "ci_scope.py"))
SCOPE = TOOL["scope"]
MAIN = TOOL["main"]

class TestScope(unittest.TestCase):
	def test_docs_only_check_nothing(self):
		self.assertEqual(SCOPE(["README.md", "docs/plans/42pal.md", "LICENSE", ".github/ISSUE_TEMPLATE/bug.yml"]),
			"none")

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
		diff = subprocess.CompletedProcess([], 0, "README.md\n", "")
		environ = {"GITHUB_EVENT_NAME": event, "GITHUB_REF": ref}
		with mock.patch("subprocess.run", return_value=diff) as run, redirect_stdout(io.StringIO()) as out:
			self.assertEqual(MAIN(["1234abc", "5678def"], environ), 0)
		return out.getvalue().strip(), run.called

	def test_a_push_to_main_or_a_run_by_hand_on_it_checks_everything(self):
		self.assertEqual(self.run_main("push", "refs/heads/main"), ("all", False))
		self.assertEqual(self.run_main("workflow_dispatch", "refs/heads/main"), ("all", False))

	def test_other_branches_and_pull_requests_check_what_changed(self):
		self.assertEqual(self.run_main("push", "refs/heads/try"), ("none", True))
		self.assertEqual(self.run_main("pull_request", "refs/pull/3/merge"), ("none", True))
		self.assertEqual(self.run_main("", ""), ("none", True))
