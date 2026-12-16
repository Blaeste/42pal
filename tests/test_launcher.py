"""The ./42pal launcher on older systems: an older python3 is told plainly, and readlink -f is not needed.

macOS's own python3 (Xcode tools) is 3.9, and its readlink has no -f before
macOS 12.3. Neither is on this machine: a python3 and a readlink first in
PATH play them. The folder of the launcher is checked on a copy of it, next
to a stand-in pal42 that says where it is, where it runs and its arguments;
then once on the real one.

Run all the tests from the project root with: python3 -m unittest -v
"""

import ast
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pal42 import __version__, update
from pal42.__main__ import too_old_python

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "42pal"
MAIN = ROOT / "pal42" / "__main__.py"
TOO_OLD = "42pal needs Python 3.10 or newer; python3 here is 3.9.6.\n"

# readlink as on macOS before 12.3: -f is an illegal option.
BSD_READLINK = """#!/bin/sh
for arg in "$@"; do
	case $arg in
		--) break ;;
		-*f*) echo "readlink: illegal option -- f" >&2; echo "usage: readlink [-n] [file ...]" >&2; exit 1 ;;
	esac
done
exec {readlink} "$@"
"""
# The python3 of the tests (sys.executable), whatever comes first in PATH.
PYTHON3 = '#!/bin/sh\nexec {python} "$@"\n'
# A python3 that says it is 3.9.6: the sitecustomize of its folder, run at its start, changes sys.version_info.
OLD_PYTHON3 = '#!/bin/sh\nPYTHONPATH={folder}${{PYTHONPATH:+:$PYTHONPATH}}\nexport PYTHONPATH\nexec {python} "$@"\n'
SITECUSTOMIZE = 'import sys\nsys.version_info = (3, 9, 6, "final", 0)\n'
# The stand-in pal42: where it is, where it runs, its arguments, its name and where Python looks for modules.
STAND_IN = "import json, os, sys\nprint(json.dumps([__file__, os.getcwd(), sys.argv[1:], __name__, sys.path]))\n"
# What a folder of the student may hold, named like what 42pal imports: run instead of it, it says so.
DECOY = 'import sys\nsys.exit("the decoy {name} of the current folder ran")\n'

def decoys(folder):
	"""In `folder`: a pal42 package, and modules named like those of Python that 42pal and its start import."""
	(folder / "pal42").mkdir(parents=True)
	(folder / "pal42" / "__init__.py").write_text(DECOY.format(name="pal42"), encoding="utf-8")
	(folder / "pal42" / "__main__.py").write_text(DECOY.format(name="pal42"), encoding="utf-8")
	for name in ("runpy", "argparse", "json"):
		(folder / f"{name}.py").write_text(DECOY.format(name=name), encoding="utf-8")
	return folder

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

class TestTheFolderOfTheLauncher(unittest.TestCase):
	"""The launcher finds its folder with no readlink -f, through any symlinks, and runs in the folder it was run in."""

	def setUp(self):
		tmp = tempfile.TemporaryDirectory()
		self.addCleanup(tmp.cleanup)
		self.tmp = Path(tmp.name).resolve()
		real_readlink = shutil.which("readlink")
		self.assertIsNotNone(real_readlink)
		self.bin = fake_folder(self.tmp, "bin", readlink=BSD_READLINK.format(readlink=shlex.quote(real_readlink)),
			python3=PYTHON3.format(python=shlex.quote(sys.executable)))
		self.env = first_in_path(self.bin)
		# A copy of the launcher, in a folder with a space, next to the stand-in.
		self.folder = self.tmp / "the clone"
		(self.folder / "pal42").mkdir(parents=True)
		shutil.copy2(SCRIPT, self.folder / "42pal")
		(self.folder / "pal42" / "__init__.py").write_text("", encoding="utf-8")
		(self.folder / "pal42" / "__main__.py").write_text(STAND_IN, encoding="utf-8")
		self.launcher = self.folder / "42pal"
		self.elsewhere = self.tmp / "else where"
		self.elsewhere.mkdir()

	def link(self, path, target):
		"""A symlink at `path` (its folders made) to `target`, kept as it is: relative if it is."""
		path.parent.mkdir(parents=True, exist_ok=True)
		path.symlink_to(target)
		return path

	def assertRunsTheCopy(self, script, cwd=None, env=None):
		"""Run with two arguments: the stand-in runs as __main__, from the folder of the copy, in `cwd`, with both.

		Python looks for modules in the folder of the copy first, never in
		the current folder: return the rest of sys.path.
		"""
		cwd = cwd or self.elsewhere
		done = run([script, "two words", "--plain"], cwd, env or self.env)
		self.assertEqual(done.returncode, 0, done.stderr)
		where, ran_in, args, name, path = json.loads(done.stdout)
		self.assertEqual([where, ran_in, args, name],
			[str(self.folder / "pal42" / "__main__.py"), str(cwd), ["two words", "--plain"], "__main__"])
		self.assertEqual(path[0], str(self.folder))
		self.assertNotIn("", path)
		if cwd != self.folder:
			self.assertNotIn(str(cwd), path)
		return path[1:]

	def test_the_fake_readlink_has_no_f(self):
		"""As on macOS before 12.3: the launcher as it was, readlink -f, fails with it."""
		done = run(["readlink", "-f", "--", self.launcher], self.tmp, self.env)
		self.assertEqual((done.returncode, done.stdout), (1, ""))
		self.assertIn("illegal option -- f", done.stderr)
		link = self.link(self.tmp / "link", "the clone/42pal")
		done = run(["readlink", "--", link], self.tmp, self.env)
		self.assertEqual((done.returncode, done.stdout), (0, "the clone/42pal\n"))

	def test_run_by_its_path_from_another_folder(self):
		self.assertRunsTheCopy(self.launcher)

	def test_run_by_a_relative_path(self):
		self.assertRunsTheCopy("the clone/42pal", cwd=self.tmp)

	def test_run_from_its_own_folder(self):
		self.assertRunsTheCopy("./42pal", cwd=self.folder)

	def test_through_a_symlink(self):
		"""Like ~/bin/42pal."""
		self.assertRunsTheCopy(self.link(self.tmp / "my bin" / "42pal", self.launcher))

	def test_through_a_relative_symlink(self):
		self.assertRunsTheCopy(self.link(self.tmp / "my bin" / "42pal", "../the clone/42pal"))

	def test_through_two_symlinks(self):
		first = self.link(self.tmp / "my bin" / "42pal", "../the clone/42pal")
		self.assertRunsTheCopy(self.link(self.tmp / "other bin" / "pal", "../my bin/42pal"))
		self.assertRunsTheCopy(self.link(self.tmp / "abs" / "pal", first))

	def test_through_a_relative_symlink_in_a_linked_folder(self):
		"""Its .. starts from the real folder of the link, not from the path it was run by."""
		self.link(self.tmp / "deep" / "er" / "42pal", "../../the clone/42pal")
		short = self.link(self.tmp / "short", self.tmp / "deep" / "er")
		self.assertRunsTheCopy(short / "42pal")

	def test_a_relative_path_with_cdpath_set(self):
		"""cd would go to the folder of the same name in CDPATH, and print it."""
		(self.tmp / "decoy" / "the clone").mkdir(parents=True)
		self.assertRunsTheCopy("the clone/42pal", cwd=self.tmp, env={**self.env, "CDPATH": str(self.tmp / "decoy")})

	def test_a_pal42_folder_where_it_runs_is_not_run(self):
		"""python3 -m would put the current folder first in sys.path: its pal42/, its runpy.py would run instead."""
		self.assertRunsTheCopy(self.launcher, cwd=decoys(self.tmp / "decoys"))

	def test_the_pythonpath_of_the_user_comes_after(self):
		mine = self.tmp / "my modules"
		path = self.assertRunsTheCopy(self.launcher, env={**self.env, "PYTHONPATH": f"{mine}{os.pathsep}{self.tmp}"})
		self.assertEqual(path[:2], [str(mine), str(self.tmp)])

	def test_the_real_launcher_through_two_symlinks(self):
		first = self.link(self.tmp / "my bin" / "42pal", SCRIPT)
		second = self.link(self.tmp / "other bin" / "pal", os.path.relpath(first, self.tmp / "other bin"))
		done = run([second, "--version"], self.elsewhere, self.env)
		self.assertEqual((done.returncode, done.stdout, done.stderr), (0, f"42pal {__version__}\n", ""))

class TestTheRealLauncherAmongDecoys(unittest.TestCase):
	"""The real ./42pal, and the restart after an update, run from a folder of decoys: the real 42pal runs."""

	def setUp(self):
		tmp = tempfile.TemporaryDirectory()
		self.addCleanup(tmp.cleanup)
		self.folder = decoys(Path(tmp.name).resolve() / "work")
		# The python3 of the tests first in PATH: 3.10 when the suite runs on /usr/bin/python3.
		self.env = first_in_path(fake_folder(tmp.name, "bin", python3=PYTHON3.format(python=shlex.quote(sys.executable))))

	def test_the_launcher(self):
		done = run([SCRIPT, "--version"], self.folder, self.env)
		self.assertEqual((done.returncode, done.stdout, done.stderr), (0, f"42pal {__version__}\n", ""))

	def test_the_restart_runs_the_bootstrap_of_the_launcher(self):
		"""restart() starts 42pal as ./42pal does, never with -m: the same code, in the same Python."""
		launcher = SCRIPT.read_text(encoding="utf-8")
		self.assertIn(f"exec python3 -c '{update.BOOTSTRAP}' \"$@\"", launcher)
		self.assertEqual([line for line in launcher.splitlines() if line.startswith("exec ")],
			["exec python3 -c 'import sys"])
		with mock.patch.object(os, "execv") as execv, mock.patch.object(sys, "argv", ["/x/__main__.py", "--plain"]):
			update.restart()
		execv.assert_called_once_with(sys.executable, [sys.executable, "-c", update.BOOTSTRAP, "--plain"])
		done = run([sys.executable, "-c", update.BOOTSTRAP, "--version"], self.folder, {**self.env, "PYTHONPATH": str(ROOT)})
		self.assertEqual((done.returncode, done.stdout, done.stderr), (0, f"42pal {__version__}\n", ""))

	def test_the_restart_finds_42pal_without_the_launcher(self):
		"""Started by python3 -m pal42 in its own folder, with no PYTHONPATH: its folder is put first in it."""
		for before, after in ((None, str(ROOT)), (str(ROOT), str(ROOT)), (f"{ROOT}{os.pathsep}/a", f"{ROOT}{os.pathsep}/a"),
				("/a", f"{ROOT}{os.pathsep}/a")):
			with self.subTest(before=before):
				environ = {} if before is None else {"PYTHONPATH": before}
				with mock.patch.dict(os.environ, environ, clear=True), mock.patch.object(os, "execv"):
					update.restart()
					self.assertEqual(os.environ["PYTHONPATH"], after)

if __name__ == "__main__":
	unittest.main()
