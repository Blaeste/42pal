"""Smoke tests: check that the ./42pal launcher starts and answers.

The launcher runs the python3 it finds in PATH. These tests put first in
PATH a python3 that is the interpreter running them: run with
/usr/bin/python3, they check 42pal on Python 3.10, not on the python3 that
comes first in the PATH of the machine.

Run all the tests from the project root with: python3 -m unittest -v
"""

import os
import platform
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from pal42.catalog import load_catalog
from tests.helpers import selected_exercises

# Project root, found from this file's location so the tests work from any directory.
ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "42pal"
# Expected output of --version: the program name, then an X.Y.Z version number.
VERSION_LINE = r"^42pal \d+\.\d+\.\d+$"

# The environment of the launcher: PATH starts with a folder holding a python3
# that runs this interpreter (set up by setUpModule).
ENV = dict(os.environ)
FOLDER = None

def setUpModule():
	"""A folder first in PATH, where python3 runs sys.executable."""
	global FOLDER
	FOLDER = tempfile.TemporaryDirectory()
	python3 = Path(FOLDER.name) / "python3"
	# A script, not a link: the interpreter starts from its own path (a venv keeps its packages).
	python3.write_text(f'#!/bin/sh\nexec {shlex.quote(sys.executable)} "$@"\n', encoding="utf-8")
	python3.chmod(0o755)
	ENV["PATH"] = FOLDER.name + os.pathsep + os.environ.get("PATH", "")

def tearDownModule():
	FOLDER.cleanup()

def run_script(*args, cwd=ROOT, script=SCRIPT):
	"""Run ./42pal (or `script`, a path to it) with the given arguments.

	Returns the finished process. Fails the calling test with a clear message
	when the launcher is missing or not executable, instead of crashing with
	FileNotFoundError.
	"""
	if not os.access(script, os.X_OK):
		raise AssertionError(f"{script} must exist and be executable (chmod +x)")
	# capture_output + text: stdout and stderr come back as str.
	# timeout: a launcher that hangs fails the test instead of blocking the run.
	return subprocess.run(
		[str(script), *args], cwd=cwd, capture_output=True, text=True, timeout=10, env=ENV
	)

class TestLauncher(unittest.TestCase):
	"""Behavior of the ./42pal launcher script."""

	def test_the_launcher_runs_the_python_of_the_tests(self):
		"""--report names the version of the Python that runs 42pal: the one of the tests."""
		result = run_script("--report")
		self.assertEqual(result.returncode, 0, result.stderr)
		self.assertIn(f"python      {platform.python_version()}\n", result.stdout)

	def test_version_flag_prints_version(self):
		"""`./42pal --version` succeeds and prints `42pal X.Y.Z`."""
		result = run_script("--version")
		# On failure, show stderr so the Python error appears in the report.
		self.assertEqual(result.returncode, 0, result.stderr)
		self.assertRegex(result.stdout.strip(), VERSION_LINE)

	def test_works_from_any_directory(self):
		"""The launcher finds the pal42 package when run from another directory."""
		# An empty temporary directory: nothing from the project is in it.
		with tempfile.TemporaryDirectory() as tmp:
			result = run_script("--version", cwd=tmp)
		self.assertEqual(result.returncode, 0, result.stderr)
		self.assertRegex(result.stdout.strip(), VERSION_LINE)

	def test_works_through_a_symlink(self):
		"""A symlink to the launcher (like ~/bin/42pal) still finds pal42."""
		with tempfile.TemporaryDirectory() as tmp:
			link = Path(tmp) / "42pal"
			link.symlink_to(SCRIPT)
			result = run_script("--version", cwd=tmp, script=link)
		self.assertEqual(result.returncode, 0, result.stderr)
		self.assertRegex(result.stdout.strip(), VERSION_LINE)

	def test_check_catalog_command_passes_on_the_real_catalog(self):
		"""`./42pal check-catalog` checks every ref.c (or those selected) and exits with 0."""
		every = list(load_catalog().exercises)
		names = selected_exercises(every)
		if not names:
			self.skipTest("no exercise selected in PAL42_EXERCISES")
		# The whole catalog takes a few minutes on a slow machine.
		result = subprocess.run(
			[str(SCRIPT), "check-catalog", *([] if names == every else names)], capture_output=True, text=True,
			timeout=900, env=ENV,
		)
		self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
		self.assertIn("Catalog OK", result.stdout)

	def test_practice_command_gives_a_subject_of_the_theme(self):
		"""`./42pal practice --theme common_chars`: a subject at once; finish ends."""
		with tempfile.TemporaryDirectory() as home:
			result = subprocess.run(
				[str(SCRIPT), "practice", "--theme", "common_chars"], input="finish\n",
				capture_output=True, text=True, timeout=30,
				env=dict(ENV, HOME=home), start_new_session=True,
			)
		self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
		self.assertIn("Practice · common_chars", result.stdout)

	def test_practice_with_an_unknown_theme_exits_with_1(self):
		"""A theme with no exercise: the themes that work, and exit code 1."""
		result = run_script("practice", "--theme", "nope")
		self.assertEqual(result.returncode, 1)
		self.assertIn("Themes:", result.stdout)
