"""The ./42pal launcher on older systems: an older python3 is told plainly.

macOS's own python3 (Xcode tools) is 3.9. None is on this machine: a
python3 first in PATH plays it.

Run all the tests from the project root with: python3 -m unittest -v
"""

import ast
import os
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from pal42.__main__ import too_old_python

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "42pal"
MAIN = ROOT / "pal42" / "__main__.py"
TOO_OLD = "42pal needs Python 3.10 or newer; python3 here is 3.9.6.\n"

# A python3 that says it is 3.9.6: the sitecustomize of its folder, run at its start, changes sys.version_info.
OLD_PYTHON3 = '#!/bin/sh\nPYTHONPATH={folder}${{PYTHONPATH:+:$PYTHONPATH}}\nexport PYTHONPATH\nexec {python} "$@"\n'
SITECUSTOMIZE = 'import sys\nsys.version_info = (3, 9, 6, "final", 0)\n'

def write_script(path, text):
	path.write_text(text, encoding="utf-8")
	path.chmod(0o755)

def fake_folder(tmp, name, **scripts):
	"""A folder of `tmp` that holds the scripts given (name=text): to put first in PATH."""
	folder = Path(tmp) / name
	folder.mkdir()
	for script, text in scripts.items():
		write_script(folder / script, text)
	return folder

def first_in_path(folder, **changes):
	"""os.environ with `folder` first in PATH, and `changes`."""
	return {**os.environ, "PATH": f"{folder}{os.pathsep}{os.environ.get('PATH', '')}", **changes}

def run(command, cwd, env):
	return subprocess.run([str(part) for part in command], cwd=cwd, env=env, capture_output=True, text=True,
		timeout=30)

class TestAnOlderPython(unittest.TestCase):
	"""On a python3 older than 3.10, one plain line on stderr and the code 1: no traceback."""

	def setUp(self):
		tmp = tempfile.TemporaryDirectory()
		self.addCleanup(tmp.cleanup)
		self.tmp = tmp.name
		python = shlex.quote(sys.executable)
		self.old = fake_folder(self.tmp, "old")
		write_script(self.old / "python3", OLD_PYTHON3.format(folder=shlex.quote(str(self.old)), python=python))
		(self.old / "sitecustomize.py").write_text(SITECUSTOMIZE, encoding="utf-8")

	def test_the_line_for_an_older_python(self):
		self.assertEqual(too_old_python((3, 9, 6, "final", 0)), TOO_OLD.rstrip("\n"))
		self.assertEqual(too_old_python((3, 6, 15, "final", 0)),
			"42pal needs Python 3.10 or newer; python3 here is 3.6.15.")

	def test_nothing_from_3_10_on(self):
		for version in ((3, 10, 0, "final", 0), (3, 13, 1, "final", 0), (4, 0, 0, "alpha", 1), sys.version_info):
			self.assertIsNone(too_old_python(version), version)

	def test_the_check_parses_on_python_3_6(self):
		"""Python compiles the whole file before the check runs; and pal42/__init__.py, imported first."""
		for path in (MAIN, ROOT / "pal42" / "__init__.py"):
			ast.parse(path.read_text(encoding="utf-8"), str(path), feature_version=(3, 6))

	def test_only_sys_is_imported_before_the_check(self):
		imported = []
		for node in ast.parse(MAIN.read_text(encoding="utf-8")).body:
			if isinstance(node, ast.If):
				break
			if isinstance(node, (ast.Import, ast.ImportFrom)):
				imported += [alias.name for alias in node.names]
		self.assertEqual(imported, ["sys"])

	def test_the_launcher_says_it_in_one_line(self):
		done = run([SCRIPT, "--version"], self.tmp, first_in_path(self.old))
		self.assertEqual((done.returncode, done.stdout, done.stderr), (1, "", TOO_OLD))

	def test_python3_m_pal42_says_it_too(self):
		done = run(["python3", "-m", "pal42"], self.tmp, first_in_path(self.old, PYTHONPATH=str(ROOT)))
		self.assertEqual((done.returncode, done.stdout, done.stderr), (1, "", TOO_OLD))

if __name__ == "__main__":
	unittest.main()
