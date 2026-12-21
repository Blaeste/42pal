"""The testers of projects: downloaded at a tag and checked, run, and their JSON read.

No network: the tester cloned is a fake one, in a git repository made in a
temporary folder (docs/plans/testers.md).
"""

import gc
import json
import os
import subprocess
import tempfile
import threading
import time
import unittest
import warnings
from dataclasses import asdict, replace
from datetime import datetime
from pathlib import Path
from unittest import mock

from pal42 import settings, testers
from pal42.runners import base

class DefaultState:
	"""The settings file and the testers folder of 42pal moved to a temporary folder, for a module of tests.

	Each test gives its own (settings_file, root): one that forgets writes
	here, never in the real ~/.42pal, and the module fails loudly at its end.
	"""

	def start(self):
		self.folder = tempfile.TemporaryDirectory(prefix="42pal-default-state-")
		root = Path(self.folder.name)
		self.patches = [mock.patch.object(settings, "SETTINGS_FILE", root / "settings.json"),
			mock.patch.object(testers, "TESTERS_DIR", root / "testers")]
		for patch in self.patches:
			patch.start()

	def stop(self):
		for patch in self.patches:
			patch.stop()
		written = sorted(path.name for path in Path(self.folder.name).iterdir())
		self.folder.cleanup()
		if written:
			raise AssertionError(f"a test wrote the default state of 42pal ({', '.join(written)}), the real one "
				"outside the tests: give it its own settings_file and testers root")

DEFAULT_STATE = DefaultState()

def setUpModule():
	DEFAULT_STATE.start()

def tearDownModule():
	DEFAULT_STATE.stop()

# The fake tester: it gives back the results written in the project
# (result.json), with the language it was asked for, and prints a line.
LAUNCHER = """#!/usr/bin/env python3
import json, sys
from pathlib import Path
args = sys.argv[1:]
project = Path(args[0])
print("terminal output of the fake tester")
result = project / "result.json"
if not result.is_file():
	print("no results: boom")
	sys.exit(2)
data = json.loads(result.read_text())
data["lang"] = args[args.index("--lang") + 1]
data["args"] = args
if "--stream" in args:
	def emit(event, **fields):
		print(json.dumps(dict(event=event, **fields)), flush=True)
	emit("start", tester="libfterator", version=data.get("version"), lang=data["lang"])
	if data["conformity"]:
		emit("step", step="subject")
		for check in data["conformity"]:
			emit("check", **check)
	# An error with no tests stops it before them; one with tests, after them (its test runner stopped).
	if data.get("error") and not data["tests"]:
		emit("error", **data["error"])
	else:
		emit("step", step="build")
		# The plans it gives (stream_plans, for the tests: never read from its JSON), else the tests it has.
		# A plan is its count of tests, or all its fields.
		for planned in data.get("stream_plans") or [len(data["tests"])]:
			emit("plan", **(planned if isinstance(planned, dict) else {"tests": planned}))
		emit("step", step="tests")
		for test in data["tests"]:
			emit("test", **test)
		if data.get("error"):
			emit("error", **data["error"])
Path(args[args.index("--json") + 1]).write_text(json.dumps(data))
sys.exit(1)
"""

# A tester that starts a child keeping its output open, long after it; it hangs when the project has a file hang.
LINGERING = """#!/usr/bin/env python3
import json, os, subprocess, sys, time
from pathlib import Path
args = sys.argv[1:]
project = Path(args[0])
child = subprocess.Popen(["sleep", "60"])
# Written whole or not at all: a test that sees the file reads the number.
(project / "child.pid.tmp").write_text(str(child.pid))
os.replace(project / "child.pid.tmp", project / "child.pid")
print(json.dumps({"event": "start"}), flush=True)
if (project / "hang").exists():
	time.sleep(60)
Path(args[args.index("--json") + 1]).write_text((project / "result.json").read_text())
"""

# A tester whose output is garbage and events of every wrong shape, then good results.
GARBAGE = """#!/usr/bin/env python3
import sys
from pathlib import Path
args = sys.argv[1:]
for line in ("{", "[1, 2]", "null", '{"event": 5}', '{"event": "plan", "tests": "many", "suites": "x"}',
		'{"event": "step", "step": ["a"]}', '{"event": "check", "label": 5, "status": null}',
		'{"event": "test", "name": null, "status": [], "ops": "x"}', '{"event": "plan", "tests": -1}', "plain text"):
	print(line, flush=True)
Path(args[args.index("--json") + 1]).write_text((Path(args[0]) / "result.json").read_text())
"""

# A tester that writes the bytes of the project's result.raw as its results, whatever they are.
RAW = """#!/usr/bin/env python3
import sys
from pathlib import Path
args = sys.argv[1:]
print("terminal output of the fake tester")
Path(args[args.index("--json") + 1]).write_bytes((Path(args[0]) / "result.raw").read_bytes())
"""

def alive(pid):
	"""True while the process `pid` runs: one that ended (a zombie not waited for yet) does not count."""
	try:
		os.kill(pid, 0)
	except (ProcessLookupError, PermissionError):
		return False
	try:
		return Path(f"/proc/{pid}/stat").read_text().rsplit(") ", 1)[-1][:1] != "Z"
	except OSError:
		return True

def git(folder, *args):
	return subprocess.run(["git", "-C", str(folder), "-c", "user.name=t", "-c", "user.email=t@t", *args],
		capture_output=True, text=True, check=True).stdout.strip()

def results(**fields):
	"""A JSON of format 1, as libfterator writes it; fields replace its values."""
	data = {
		"format": 1, "tester": "libfterator", "version": "2.0.0", "lang": "en", "seed": 42,
		"log": "/tmp/out/libfterator_1.log", "error": None, "notes": [],
		"conformity": [
			{"key": "files.layout", "group": "Files", "label": "Makefile at the root", "status": "OK", "detail": ""},
			{"key": "make.relink", "group": "Makefile", "label": "No useless relink", "status": "KO",
				"detail": "a second make rebuilds files"},
			{"key": "readme.ai", "group": "README", "label": "Use of AI", "status": "WARN", "detail": "say it"},
			{"key": "norm", "group": "Norm", "label": "Norminette", "status": "SKIP", "detail": "not found"},
		],
		"tests": [
			{"name": "isalpha/basic", "status": "PASS", "detail": "", "ms": 1},
			{"name": "isalpha/edges", "status": "PASS", "detail": "", "ms": 1},
			{"name": "strlcat/basic", "status": "PASS", "detail": "", "ms": 1},
			{"name": "strlcat/dst_not_terminated", "status": "OOB", "detail": "read 1 byte(s) past the end", "ms": 2},
			{"name": "info/strlen_null", "status": "INFO", "detail": "SIGSEGV", "ms": 1},
		],
	}
	data.update(fields)
	return data

def fake_tester(folder, shell=False, script=LAUNCHER):
	"""The fake tester in a git repository in `folder`, tagged v9.9.9; return (tester, repository).

	shell: its launcher is a shell script (like the one of pushterator), not a Python one.
	script: the Python program of the tester.
	"""
	repo = Path(folder) / "repo"
	repo.mkdir()
	launcher = repo / "libfterator"
	if shell:
		(repo / "fake.py").write_text(script)
		launcher.write_text('#!/bin/sh\nexec python3 "$(dirname "$0")/fake.py" "$@"\n')
	else:
		launcher.write_text(script)
	launcher.chmod(0o755)
	git(repo, "init", "-q")
	git(repo, "add", ".")
	git(repo, "commit", "-q", "-m", "first")
	git(repo, "tag", "v9.9.9")
	return replace(testers.TESTERS[0], url=repo.as_uri(), tag="v9.9.9", commit=git(repo, "rev-parse", "HEAD"),
		python=not shell), repo

def new_tag(repo, tag):
	"""A new commit in the repository of the fake tester, tagged `tag`; return its commit."""
	(repo / tag).write_text("new\n")
	git(repo, "add", ".")
	git(repo, "commit", "-q", "-m", tag)
	git(repo, "tag", tag)
	return git(repo, "rev-parse", "HEAD")

def locked_folder(test, parent, name="locked", mode=0, folders=()):
	"""A new folder of `parent` with the `folders` in it, closed with `mode`; opened again at the end of `test`.

	mode 0: nobody reads nor enters it; 0o444: its names are read, but
	nothing in it can be looked at. root reads every folder: `test` is
	skipped then.
	"""
	if os.geteuid() == 0:
		test.skipTest("root reads every folder")
	folder = Path(parent) / name
	folder.mkdir()
	for inside in folders:
		(folder / inside).mkdir()
	folder.chmod(mode)
	test.addCleanup(folder.chmod, 0o755)
	return folder

class TesterTestCase(unittest.TestCase):

	def setUp(self):
		folder = tempfile.TemporaryDirectory()
		self.addCleanup(folder.cleanup)
		self.tmp = Path(folder.name)
		self.root = self.tmp / "testers"
		self.tester, self.repo = fake_tester(self.tmp)
		self.project = self.tmp / "libft"
		self.project.mkdir()

	def install(self):
		ok, why = testers.install(self.tester, self.root, environ={})
		self.assertTrue(ok, why)

class TestTheRegistry(unittest.TestCase):

	def test_libfterator_at_a_tag_and_a_commit_of_its_repository(self):
		tester = testers.find("libfterator")
		self.assertEqual(tester.url, "https://github.com/Blaeste/Libfterator.git")
		self.assertTrue(tester.tag.startswith("v2."))
		self.assertRegex(tester.commit, r"^[0-9a-f]{40}$")
		self.assertEqual(tester.launcher, "libfterator")

	def test_pushterator_for_push_swap(self):
		tester = testers.find("pushterator")
		self.assertEqual(tester.url, "https://github.com/Blaeste/Pushterator.git")
		self.assertTrue(tester.tag.startswith("v1."))
		self.assertRegex(tester.commit, r"^[0-9a-f]{40}$")
		self.assertEqual((tester.launcher, tester.project), ("pushterator", "push_swap"))
		# Its launcher is a shell script; it runs on macOS too; it has a visualizer.
		self.assertFalse(tester.python)
		self.assertEqual(tester.visualizer, ("--visualize",))
		self.assertTrue(testers.available(tester, "darwin"))
		self.assertTrue(tester.streams)

	def test_linerator_for_get_next_line(self):
		tester = testers.find("linerator")
		self.assertEqual(tester.url, "https://github.com/Blaeste/Linerator.git")
		self.assertTrue(tester.tag.startswith("v1."))
		self.assertRegex(tester.commit, r"^[0-9a-f]{40}$")
		self.assertEqual((tester.launcher, tester.project), ("linerator", "get_next_line"))
		# Its launcher is a shell script; it needs ld --wrap (Linux); it has a visualizer.
		self.assertFalse(tester.python)
		self.assertEqual(tester.visualizer, ("--visualize",))
		self.assertTrue(testers.available(tester, "linux"))
		self.assertFalse(testers.available(tester, "darwin"))
		self.assertTrue(tester.streams)

	def test_printerator_for_ft_printf(self):
		tester = testers.find("printerator")
		self.assertEqual(tester.url, "https://github.com/Blaeste/Printerator.git")
		self.assertTrue(tester.tag.startswith("v1."))
		self.assertRegex(tester.commit, r"^[0-9a-f]{40}$")
		self.assertEqual((tester.launcher, tester.project), ("printerator", "ft_printf"))
		self.assertFalse(tester.python)
		self.assertEqual(tester.visualizer, ("--visualize",))
		self.assertFalse(testers.available(tester, "darwin"))
		with tempfile.TemporaryDirectory() as folder:
			(Path(folder) / "Makefile").write_text("NAME = libftprintf.a\n")
			self.assertTrue(testers.has_marker(tester, folder))

	def test_each_visualizer_has_its_own_name_and_words(self):
		"""The menu item and the v key say what the tester's own app says: never the push_swap words of another."""
		expected = {
			"pushterator": ("Visualize", "visualize", "the sort, operation by operation"),
			"linerator": ("Visualize", "visualize", "the reads of get_next_line, read() after read()"),
			"printerator": ("Compare", "compare", "ft_printf beside printf, conversion by conversion"),
		}
		with_one = [tester for tester in testers.TESTERS if tester.visualizer]
		self.assertEqual(sorted(tester.name for tester in with_one), sorted(expected))
		for tester in with_one:
			with self.subTest(tester=tester.name):
				names = (tester.visualizer_label, tester.visualizer_hint, tester.visualizer_summary)
				self.assertEqual(names, expected[tester.name])
				# The footer of the full screen says the label in lower case, as its other keys.
				self.assertEqual(tester.visualizer_hint, tester.visualizer_label[:1].lower() + tester.visualizer_label[1:])
		summaries = [tester.visualizer_summary for tester in with_one]
		self.assertEqual(len(set(summaries)), len(summaries), "two testers describe their visualizer the same way")
		for tester in with_one:
			if tester.project != "push_swap":
				self.assertNotRegex(tester.visualizer_summary, r"(?i)\bsort|operation", tester.name)

	def test_a_tester_that_names_nothing_gets_visualize_and_no_words(self):
		tester = testers.Tester(name="x", project="x", summary="x", url="x", tag="v1", commit="0" * 40, launcher="x",
			visualizer=("--visualize",))
		self.assertEqual((tester.visualizer_label, tester.visualizer_hint, tester.visualizer_summary),
			("Visualize", "visualize", ""))

	def test_only_on_linux(self):
		tester = testers.find("libfterator")
		self.assertTrue(testers.available(tester, "linux"))
		self.assertFalse(testers.available(tester, "darwin"))

	def test_the_repository_can_be_replaced_to_try_a_local_one(self):
		tester = testers.find("libfterator")
		self.assertEqual(testers.source(tester, {}), tester.url)
		self.assertEqual(testers.source(tester, {"PAL42_TESTER_LIBFTERATOR": "/home/me/lft"}), "/home/me/lft")

class TestInstall(TesterTestCase):

	def test_missing_then_ready_once_cloned_at_its_tag(self):
		self.assertEqual(testers.state(self.tester, self.root), testers.MISSING)
		self.install()
		self.assertEqual(testers.state(self.tester, self.root), testers.READY)
		self.assertTrue((self.root / "libfterator" / "libfterator").is_file())

	def test_a_tag_that_is_not_the_commit_expected_is_refused_and_removed(self):
		tester = replace(self.tester, commit="0" * 40)
		ok, why = testers.install(tester, self.root, environ={})
		self.assertFalse(ok)
		self.assertIn("not the one expected", why)
		self.assertFalse((self.root / "libfterator").exists())
		self.assertEqual(list(self.root.iterdir()), [])

	def test_a_tag_that_does_not_exist(self):
		ok, why = testers.install(replace(self.tester, tag="v0.0.0"), self.root, environ={})
		self.assertFalse(ok)
		# Where it was looked for, and the version: a tag not pushed yet is seen at once.
		self.assertIn("v0.0.0", why)
		self.assertIn(self.repo.as_uri(), why)
		self.assertIn("not found", why)
		self.assertEqual(testers.state(self.tester, self.root), testers.MISSING)

	def test_without_git(self):
		ok, why = testers.install(self.tester, self.root, environ={"PATH": str(self.tmp / "nothing")})
		self.assertFalse(ok)
		self.assertIn("git", why)

	def test_a_new_tag_in_42pal_makes_it_outdated_then_installed_again(self):
		self.install()
		newer = replace(self.tester, tag="v9.9.10", commit=new_tag(self.repo, "v9.9.10"))
		self.assertEqual(testers.state(newer, self.root), testers.OUTDATED)
		ok, why = testers.install(newer, self.root, environ={})
		self.assertTrue(ok, why)
		self.assertEqual(testers.state(newer, self.root), testers.READY)
		self.assertTrue((self.root / "libfterator" / "v9.9.10").is_file())

	def test_a_failed_update_keeps_the_tester_installed(self):
		self.install()
		ok, _ = testers.install(replace(self.tester, tag="v0.0.0"), self.root, environ={})
		self.assertFalse(ok)
		self.assertEqual(testers.state(self.tester, self.root), testers.READY)

	def newer(self):
		"""A new tag of the fake tester, in a new 42pal."""
		return replace(self.tester, tag="v9.9.10", commit=new_tag(self.repo, "v9.9.10"))

	def kept(self):
		return sorted(path for path in self.root.iterdir() if path.name.startswith("libfterator.modified-"))

	def test_a_copy_changed_by_hand_is_set_aside_before_an_update(self):
		"""Never removed without a trace: libfterator.modified-<date>, and install says where."""
		self.install()
		copy = self.root / "libfterator"
		with open(copy / "libfterator", "a") as launcher:
			launcher.write("# my change\n")
		(copy / "my_tests.txt").write_text("mine\n")
		newer = self.newer()
		# The testers in the home folder, like ~/.42pal/testers.
		with mock.patch.object(Path, "home", return_value=self.tmp):
			ok, why = testers.install(newer, self.root, environ={})
		self.assertTrue(ok, why)
		self.assertEqual(testers.state(newer, self.root), testers.READY)
		[kept] = self.kept()
		self.assertRegex(kept.name, r"^libfterator\.modified-\d{8}-\d{6}$")
		self.assertEqual((kept / "my_tests.txt").read_text(), "mine\n")
		self.assertIn("# my change", (kept / "libfterator").read_text())
		# Where it is, the home folder written ~: no login, no /home/<login> on the screen.
		self.assertIn(f"~/testers/{kept.name}", why)
		self.assertNotIn(str(self.tmp), why)

	def test_a_copy_as_it_was_downloaded_is_replaced_without_a_word(self):
		self.install()
		ok, why = testers.install(self.newer(), self.root, environ={})
		self.assertEqual((ok, why), (True, ""))
		self.assertEqual(self.kept(), [])

	def test_two_copies_set_aside_at_the_same_second_are_both_kept(self):
		when = datetime(2026, 12, 2, 10, 30, 0)
		for number in (1, 2):
			(self.tmp / "copy").mkdir()
			(self.tmp / "copy" / "n").write_text(str(number))
			testers.set_aside(self.tmp / "copy", when)
		self.assertEqual((self.tmp / "copy.modified-20261202-103000" / "n").read_text(), "1")
		self.assertEqual((self.tmp / "copy.modified-20261202-103000-2" / "n").read_text(), "2")

	def test_what_a_clone_killed_on_its_way_left_is_removed_at_the_next_install(self):
		"""Only what is older than any install could be: another 42pal may be installing right now."""
		self.root.mkdir(parents=True)
		old = time.time() - testers.STALE_CLONE_SECONDS - 60
		left = []
		for name in (".libfterator-k1ll3d00", ".pushterator-k1ll3d00"):
			left.append(self.root / name)
			left[-1].mkdir()
			(left[-1] / "half").write_text("")
			os.utime(left[-1], (old, old))
		in_progress = self.root / ".libfterator-runn1ng0"
		in_progress.mkdir()
		self.install()
		self.assertEqual([path for path in left if path.exists()], [])
		self.assertTrue(in_progress.is_dir())

	def test_without_git_a_copy_there_is_ready_not_an_update_that_can_only_fail(self):
		"""Its commit cannot be read, nor a new one downloaded: the copy there runs."""
		self.install()
		newer = replace(self.tester, tag="v9.9.10", commit="f" * 40)
		with mock.patch.dict(os.environ, {"PATH": str(self.tmp / "nothing")}):
			self.assertEqual(testers.state(newer, self.root), testers.READY)
			self.assertEqual(testers.state(newer, self.tmp / "elsewhere"), testers.MISSING)
		self.assertEqual(testers.state(newer, self.root), testers.OUTDATED)

	def test_an_error_of_git_that_is_not_utf8_is_no_crash(self):
		"""git names the folder it could not clone as it is: a byte of latin-1 in it."""
		url = os.fsdecode(os.fsencode(str(self.tmp)) + b"/caf\xe9")
		ok, why = testers.install(replace(self.tester, url=url), self.root, environ={})
		self.assertFalse(ok)
		self.assertIn("caf\ufffd", why)
		# The url said in it can be written too.
		why.encode("utf-8")

	def test_the_local_repository_given_instead(self):
		tester = replace(self.tester, url="https://example.invalid/nothing.git")
		ok, why = testers.install(tester, self.root, environ={"PAL42_TESTER_LIBFTERATOR": str(self.repo),
			"PATH": os.environ["PATH"]})
		self.assertTrue(ok, why)

class TestRun(TesterTestCase):

	def run_tester(self, data=None, lang="en"):
		if data is not None:
			(self.project / "result.json").write_text(json.dumps(data))
		self.install()
		return testers.run(self.tester, self.project, lang, self.root)

	def test_the_tester_gets_the_project_the_language_and_a_json_file(self):
		report = self.run_tester(results(), lang="fr")
		self.assertEqual(report.lang, "fr")
		self.assertEqual(report.data["args"][0], str(self.project))
		self.assertIn("--no-color", report.data["args"])

	def test_the_checks_and_their_counts(self):
		report = self.run_tester(results())
		self.assertEqual([check.status for check in report.checks], ["OK", "KO", "WARN", "SKIP"])
		self.assertEqual(report.checks[1].label, "No useless relink")
		# WARN and SKIP are not counted.
		self.assertEqual(report.conformity_score, (1, 2))

	def test_the_tests_by_function_and_their_counts(self):
		report = self.run_tester(results())
		self.assertEqual([(f.name, f.passed, f.total) for f in report.functions], [("isalpha", 2, 2), ("strlcat", 1, 2)])
		self.assertEqual([test.name for test in report.functions[1].bad], ["strlcat/dst_not_terminated"])
		# The undefined cases are apart, never counted.
		self.assertEqual([test.name for test in report.info], ["info/strlen_null"])
		self.assertEqual(report.test_score, (3, 4))
		self.assertFalse(report.passed)

	def test_everything_passes(self):
		data = results(conformity=[results()["conformity"][0]], tests=results()["tests"][:3])
		self.assertTrue(self.run_tester(data).passed)

	def test_the_error_of_the_tester(self):
		report = self.run_tester(results(error={"title": "Cannot build libft.a", "detail": "ft_atoi.c:3: error"},
			conformity=[], tests=[]))
		self.assertEqual(report.error, ("Cannot build libft.a", "ft_atoi.c:3: error"))
		self.assertFalse(report.passed)

	def test_no_results_gives_an_error_with_what_it_printed(self):
		report = self.run_tester()
		title, detail = report.error
		self.assertIn("no results", title)
		self.assertIn("boom", detail)

	def test_results_42pal_cannot_read_say_why(self):
		"""A results file that is there but not JSON 42pal can read: said so, with the error of the JSON."""
		(self.tmp / "raw").mkdir()
		tester, _ = fake_tester(self.tmp / "raw", script=RAW)
		ok, why = testers.install(tester, self.root, environ={})
		self.assertTrue(ok, why)
		cases = {"not JSON": (b"{not json", "Expecting property name"),
			"empty": (b"", "Expecting value"),
			"a number of 5000 digits": (b'{"format": 1, "seed": ' + b"9" * 5000 + b"}", "5000 digits"),
			"not UTF-8": (b'{"format": 1, "log": "\xff"}', "utf-8"),
			"nested too deep": (b"[" * 100000, "recursion")}
		for name, (raw, error) in cases.items():
			with self.subTest(name):
				(self.project / "result.raw").write_bytes(raw)
				report = testers.run(tester, self.project, "en", self.root)
				self.assertEqual(report.error[0], "libfterator gave results 42pal cannot read.")
				self.assertIn(error, report.error[1])
				# What the tester printed comes after: a traceback says why its results are broken.
				self.assertTrue(report.error[1].endswith("terminal output of the fake tester"), report.error[1])
				self.assertFalse(report.passed)

	def test_a_format_42pal_does_not_know(self):
		report = self.run_tester(results(format=99))
		self.assertIn("format 99", report.error[0])

	def test_the_log_and_the_notes(self):
		report = self.run_tester(results(notes=["taken with make bonus"]))
		self.assertEqual(report.log, "/tmp/out/libfterator_1.log")
		self.assertEqual(report.notes, ["taken with make bonus"])

	def test_in_real_time_with_stream(self):
		(self.project / "result.json").write_text(json.dumps(results()))
		self.install()
		seen = []
		report = testers.run(self.tester, self.project, "en", self.root,
			on_progress=lambda progress, item: seen.append((progress.step, progress.tests_done, item)))
		self.assertIn("--stream", report.data["args"])
		steps = []
		for step, _, _ in seen:
			if not steps or steps[-1] != step:
				steps.append(step)
		self.assertEqual(steps, ["", "subject", "build", "tests"])
		items = [item for _, _, item in seen if item is not None]
		self.assertEqual([item.status for item in items], ["OK", "KO", "WARN", "SKIP", "PASS", "PASS", "PASS", "OOB", "INFO"])
		self.assertEqual(seen[-1][1], 5)
		# The report at the end is the one of the JSON file.
		self.assertEqual(report.test_score, (3, 4))

	def test_the_progress(self):
		progress = testers.Progress()
		progress.update({"event": "plan", "tests": 3})
		progress.update({"event": "step", "step": "tests"})
		progress.update({"event": "test", "name": "strlen/basic", "status": "FAIL", "detail": "got 1", "ms": 1})
		progress.update({"event": "test", "name": "info/strlen_null", "status": "INFO", "detail": "SIGSEGV", "ms": 1})
		self.assertEqual((progress.step, progress.tests_done, progress.tests_total), ("tests", 2, 3))
		self.assertEqual([test.name for test in progress.bad], ["strlen/basic"])
		self.assertIsNone(progress.update({"event": "nothing we know"}))

	def test_an_older_version_kept_gets_no_stream(self):
		"""Not updated: the version installed may not know --stream; its results come at the end."""
		(self.project / "result.json").write_text(json.dumps(results()))
		self.install()
		newer = replace(self.tester, tag="v9.9.10", commit=new_tag(self.repo, "v9.9.10"))
		report = testers.run(newer, self.project, "en", self.root, on_progress=lambda progress, item: None)
		self.assertNotIn("--stream", report.data["args"])
		self.assertEqual(report.test_score, (3, 4))

	def test_without_progress_no_stream(self):
		report = self.run_tester(results())
		self.assertNotIn("--stream", report.data["args"])

	def stream(self, data):
		"""The report of a run of the fake tester with --stream on the results `data`."""
		(self.project / "result.json").write_text(json.dumps(data))
		self.install()
		return testers.run(self.tester, self.project, "en", self.root, on_progress=lambda progress, item: None)

	def test_a_run_that_stops_counts_the_tests_it_planned(self):
		"""Tests that never ran are not passed: out of the last plan, not out of the results that came.

		A plan that does not say which of its tests count (no counted, no
		suites): they all do, the undefined cases too.
		"""
		report = self.stream(results(stream_plans=[7], error={
			"title": "The tests stopped before the end: 5 result(s) for 7 test(s).", "detail": ""}))
		self.assertIn("--stream", report.data["args"])
		self.assertEqual(report.planned, 7)
		# The 4 tests counted (the undefined case is not), and the 2 that never ran.
		self.assertEqual(report.test_score, (3, 6))
		self.assertFalse(report.passed)

	def test_planned_tests_that_never_ran_make_it_ko_even_without_an_error(self):
		report = self.stream(results(conformity=results()["conformity"][:1], tests=results()["tests"][:3],
			stream_plans=[5]))
		self.assertIsNone(report.error)
		self.assertEqual(report.test_score, (3, 5))
		self.assertFalse(report.passed)

	def test_the_last_plan_is_the_one_counted(self):
		"""A second plan, smaller (Linerator, Printerator): the tests that ran are all those planned."""
		report = self.stream(results(conformity=results()["conformity"][:1], tests=results()["tests"][:3],
			stream_plans=[9, 3]))
		self.assertEqual(report.planned, 3)
		self.assertEqual(report.test_score, (3, 3))
		self.assertTrue(report.passed)

	def test_the_tests_that_count_come_from_the_plan(self):
		"""libfterator: counted, the tests of its plan outside info/. Only those that never ran are added."""
		progress = []
		(self.project / "result.json").write_text(json.dumps(results(stream_plans=[{"tests": 8, "counted": 6}],
			error={"title": "The tests stopped before the end: 5 result(s) for 6 test(s).", "detail": ""})))
		self.install()
		report = testers.run(self.tester, self.project, "en", self.root,
			on_progress=lambda now, item: progress.append((now.tests_done, now.tests_total)))
		self.assertEqual((report.planned, report.counted), (8, 6))
		# The 4 tests counted, and 2 of the 3 that never ran: the third was an undefined case.
		self.assertEqual(report.test_score, (3, 6))
		self.assertFalse(report.passed)
		# The progress is out of all the tests the tester runs.
		self.assertEqual(progress[-1], (5, 8))

	def test_the_suites_of_the_plan_are_the_tests_that_count(self):
		"""The -erators: their suites leave the undefined cases (info) out."""
		suites = [{"key": "isalpha", "tests": 2}, {"key": "strlcat", "tests": 4}]
		report = self.stream(results(stream_plans=[{"tests": 8, "suites": suites}]))
		self.assertEqual((report.planned, report.counted), (8, 6))
		self.assertEqual(report.test_score, (3, 6))
		# counted, when the plan gives it too, comes first.
		report = self.stream(results(stream_plans=[{"tests": 8, "counted": 5, "suites": suites}]))
		self.assertEqual((report.counted, report.test_score), (5, (3, 5)))

	def test_only_undefined_cases_that_never_ran_change_nothing(self):
		"""They are never counted, and an undefined case is never a failure: the verdict stays OK (no error)."""
		report = self.stream(results(conformity=results()["conformity"][:1], tests=results()["tests"][:3],
			stream_plans=[{"tests": 6, "counted": 3}]))
		self.assertEqual(report.test_score, (3, 3))
		self.assertTrue(report.passed)

	def test_a_complete_run_keeps_its_count(self):
		"""Planned as counted, a test may end as an undefined case (Printerator's malloc_failures/no_malloc)."""
		tests = results()["tests"][:3] + [{"name": "malloc/no_malloc", "status": "INFO", "detail": "", "ms": 1},
			results()["tests"][4]]
		for plan in ({"tests": 5, "counted": 4}, {"tests": 5, "suites": [{"key": "isalpha", "tests": 2},
				{"key": "strlcat", "tests": 1}, {"key": "malloc", "tests": 1}]}):
			with self.subTest(plan=plan):
				report = self.stream(results(conformity=results()["conformity"][:1], tests=tests, stream_plans=[plan]))
				self.assertEqual(report.test_score, (3, 3))
				self.assertTrue(report.passed)

	def test_a_count_of_the_wrong_shape_is_not_read(self):
		"""Then the plan says nothing of the tests that count: they all do."""
		for counted in ("4", -1, True, 4.5, None):
			with self.subTest(counted=counted):
				report = self.stream(results(stream_plans=[{"tests": 7, "counted": counted}]))
				self.assertIsNone(report.counted)
				self.assertEqual(report.test_score, (3, 6))

	def test_the_last_plan_says_which_tests_count(self):
		"""A later plan that does not say it: every test of it counts.

		Its counted or its suites alone: the rows of the panel kept from an
		earlier plan do not say it for the last one.
		"""
		suites = [{"key": "isalpha", "tests": 2}, {"key": "strlcat", "tests": 2}]
		for plans in ([{"tests": 9, "counted": 4}, {"tests": 7}], [{"tests": 9, "suites": suites}, {"tests": 7}]):
			with self.subTest(plans=plans):
				report = self.stream(results(stream_plans=plans))
				self.assertEqual((report.planned, report.counted), (7, None))
				self.assertEqual(report.test_score, (3, 6))

	def test_a_plan_smaller_than_the_results_takes_nothing_away(self):
		"""Its tests, or those of them that count (counted 2 for 4 results outside info): no test is taken away."""
		for plan in (2, {"tests": 7, "counted": 2}):
			with self.subTest(plan=plan):
				report = self.stream(results(stream_plans=[plan]))
				self.assertEqual(report.test_score, (3, 4))

	def test_never_more_than_the_tests_that_never_ran(self):
		"""A counted larger than the tests of the plan adds only the 2 tests of 7 that never ran."""
		report = self.stream(results(stream_plans=[{"tests": 7, "counted": 9}]))
		self.assertEqual(report.counted, 9)
		self.assertEqual(report.test_score, (3, 6))

	def test_a_run_not_streamed_counts_only_the_results_that_came(self):
		"""A known limit: the JSON has no plan, so a run without --stream counts only the results that came.

		42pal streams every copy at its pin, in both interfaces: only a copy of
		another commit kept (an update refused, no git) is run without it.
		"""
		data = results(stream_plans=[7], error={"title": "The tests stopped before the end.", "detail": ""})
		(self.project / "result.json").write_text(json.dumps(data))
		self.install()
		newer = replace(self.tester, tag="v9.9.10", commit=new_tag(self.repo, "v9.9.10"))
		for name, tester, on_progress in (("no progress asked", self.tester, None),
				("an older copy kept", newer, lambda progress, item: None)):
			with self.subTest(name):
				report = testers.run(tester, self.project, "en", self.root, on_progress=on_progress)
				self.assertNotIn("--stream", report.data["args"])
				self.assertIsNone(report.planned)
				self.assertEqual(report.test_score, (3, 4))

	def test_a_launcher_that_is_a_shell_script(self):
		(self.tmp / "shell").mkdir()
		tester, _ = fake_tester(self.tmp / "shell", shell=True)
		(self.project / "result.json").write_text(json.dumps(results()))
		ok, why = testers.install(tester, self.root, environ={})
		self.assertTrue(ok, why)
		report = testers.run(tester, self.project, "en", self.root)
		self.assertIsNone(report.error)
		self.assertEqual(report.test_score, (3, 4))

	def test_a_warning_is_not_a_failure(self):
		data = results(conformity=results()["conformity"][:1], tests=results()["tests"][:3] + [
			{"name": "complexity/medium", "status": "WARN", "detail": "more than O(n√n)", "ms": 0}])
		report = self.run_tester(data)
		self.assertTrue(report.passed)
		medium = report.functions[-1]
		self.assertEqual((medium.name, medium.bad, [test.name for test in medium.warnings]),
			("complexity", [], ["complexity/medium"]))

	def test_the_command_of_the_visualizer(self):
		self.install()
		self.assertIsNone(testers.visualizer_command(self.tester, self.project, "en", self.root))
		tester = replace(self.tester, visualizer=("--visualize",))
		command = testers.visualizer_command(tester, self.project, "fr", self.root)
		self.assertEqual(command[-5:], [str(self.root / "libfterator" / "libfterator"), str(self.project), "--visualize",
			"--lang", "fr"])

	def test_not_installed(self):
		report = testers.run(self.tester, self.project, "en", self.root)
		self.assertIn("not installed", report.error[0])

	def test_results_of_a_wrong_shape_are_an_error(self):
		report = self.run_tester(results(tests=5))
		self.assertIn("libfterator gave results 42pal cannot read.", report.error[0])
		self.assertIn('"tests" is not a list.', report.error[1])
		self.assertFalse(report.passed)

	def test_garbage_and_events_of_any_shape_while_it_streams(self):
		(self.tmp / "garbage").mkdir()
		tester, _ = fake_tester(self.tmp / "garbage", script=GARBAGE)
		(self.project / "result.json").write_text(json.dumps(results()))
		ok, why = testers.install(tester, self.root, environ={})
		self.assertTrue(ok, why)
		seen = []
		report = testers.run(tester, self.project, "en", self.root, on_progress=lambda progress, item: seen.append(
			(progress.step, progress.tests_total, item)))
		self.assertIsNone(report.error)
		self.assertEqual(report.test_score, (3, 4))
		self.assertTrue(all(isinstance(step, str) and isinstance(total, int) for step, total, _ in seen))
		self.assertEqual([item.status for _, _, item in seen if item is not None], ["", "[]"])
		self.assertIn("plain text", report.output)

	def test_a_failure_in_42pal_while_it_runs_is_an_error(self):
		(self.project / "result.json").write_text(json.dumps(results()))
		self.install()

		def broken(progress, item):
			raise RuntimeError("the screen is gone")

		report = testers.run(self.tester, self.project, "en", self.root, on_progress=broken)
		self.assertIn("libfterator failed in an unexpected way.", report.error[0])
		self.assertIn("the screen is gone", report.error[1])

	def test_no_file_left_open(self):
		(self.project / "result.json").write_text(json.dumps(results()))
		self.install()
		with warnings.catch_warnings(record=True) as caught:
			warnings.simplefilter("always")
			for on_progress in (None, lambda progress, item: None):
				testers.run(self.tester, self.project, "en", self.root, on_progress=on_progress)
			gc.collect()
		self.assertEqual([str(warning.message) for warning in caught if warning.category is ResourceWarning], [])

class TestTheProcessesOfATester(TesterTestCase):
	"""A tester runs in a session of its own: when it ends, takes too long or 42pal fails, nothing it started is left."""

	def setUp(self):
		super().setUp()
		(self.tmp / "lingering").mkdir()
		self.tester, _ = fake_tester(self.tmp / "lingering", script=LINGERING)
		(self.project / "result.json").write_text(json.dumps(results()))
		self.install()

	def timed_run(self, **options):
		start = time.monotonic()
		report = testers.run(self.tester, self.project, "en", self.root, **options)
		return report, time.monotonic() - start

	def assertChildGone(self):
		pid = int((self.project / "child.pid").read_text())
		for _ in range(100):
			if not alive(pid):
				return
			time.sleep(0.02)
		self.fail(f"the child {pid} of the tester still runs")

	def test_a_tester_that_takes_too_long_is_stopped_with_what_it_started(self):
		(self.project / "hang").write_text("")
		for on_progress in (None, lambda progress, item: None):
			with self.subTest(streams=on_progress is not None):
				report, seconds = self.timed_run(timeout=2, on_progress=on_progress)
				self.assertIn("libfterator took more than 2 s.", report.error[0])
				self.assertLess(seconds, 3.5)
				self.assertChildGone()

	def test_what_a_tester_leaves_running_is_stopped_when_it_ends(self):
		for on_progress in (None, lambda progress, item: None):
			with self.subTest(streams=on_progress is not None):
				report, seconds = self.timed_run(timeout=30, on_progress=on_progress)
				self.assertIsNone(report.error)
				self.assertEqual(report.test_score, (3, 4))
				self.assertLess(seconds, 5)
				self.assertChildGone()

	def test_a_failure_in_42pal_stops_the_tester_too(self):
		(self.project / "hang").write_text("")
		calls = []

		def broken(progress, item):
			calls.append(item)
			# The first call comes before the tester starts; the second one after its first event.
			if len(calls) == 2:
				raise RuntimeError("the screen is gone")

		report, seconds = self.timed_run(timeout=30, on_progress=broken)
		self.assertIn("the screen is gone", report.error[1])
		self.assertLess(seconds, 5)
		self.assertChildGone()

	def test_42pal_stopped_stops_a_tester_of_another_thread(self):
		"""The Testers screen runs it in a thread: stop_programs (SIGTERM, its terminal closed) kills it, no report."""
		self.addCleanup(setattr, base, "_stopping", False)
		(self.project / "hang").write_text("")
		for on_progress in (None, lambda progress, item: None):
			with self.subTest(streams=on_progress is not None):
				(self.project / "child.pid").unlink(missing_ok=True)
				ended = []

				def test():
					try:
						ended.append(testers.run(self.tester, self.project, "en", self.root, on_progress=on_progress))
					except base.Stopped:
						ended.append("Stopped")

				thread = threading.Thread(target=test)
				thread.start()
				deadline = time.monotonic() + 10
				# The tester can write its child's number before the thread of 42pal records it: both are awaited.
				while not ((self.project / "child.pid").exists() and base._running) and time.monotonic() < deadline:
					time.sleep(0.01)
				tester = next(iter(base._running))
				base.stop_programs()
				thread.join(timeout=5)
				base._stopping = False
				self.assertEqual(ended, ["Stopped"])
				self.assertFalse(alive(tester), f"the tester {tester} still runs")
				self.assertChildGone()
				self.assertEqual(base._running, set())

# Results whose shape is not the one of format 1: each one is an error, never an exception.
MALFORMED = [
	("a list", [1, 2]),
	("a string", "results"),
	("null", None),
	("a number", 42),
	("conformity not a list", {"format": 1, "conformity": {"files.layout": "OK"}}),
	("conformity of strings", {"format": 1, "conformity": ["oops"]}),
	("a check that is null", {"format": 1, "conformity": [None]}),
	("tests not a list", {"format": 1, "tests": 5}),
	("tests a string", {"format": 1, "tests": "PASS"}),
	("a test that is a list", {"format": 1, "tests": [["strlen/basic", "PASS"]]}),
	("notes not a list", {"format": 1, "notes": "abc"}),
	("error a string", {"format": 1, "error": "boom"}),
	("error a list", {"format": 1, "error": ["boom"]}),
	("suites not a list", {"format": 1, "suites": {"key": "a"}}),
]

class TestResultsOfAnyShape(unittest.TestCase):
	"""The JSON of a tester is read without trusting it: a wrong shape is said, never a crash of 42pal."""

	tester = testers.find("libfterator")

	def test_a_wrong_shape_is_an_error(self):
		for name, data in MALFORMED:
			with self.subTest(name):
				report = testers.parse(data, self.tester)
				self.assertEqual(report.error[0], "libfterator gave results 42pal cannot read.")
				self.assertTrue(report.error[1])
				self.assertFalse(report.passed)

	def test_a_format_unknown_is_still_an_update_to_do(self):
		self.assertIn("format 2: update 42pal", testers.parse({"format": 2}, self.tester).error[0])
		self.assertIn("cannot read", testers.parse(["format", 2], self.tester).error[0])

	def test_odd_values_are_read_as_text(self):
		data = results(conformity=[{"key": 1, "group": None, "label": 5, "status": "OK", "detail": ["x"]}],
			tests=[{"name": None, "status": 3, "detail": None, "ops": "12"}, {"name": "a/b", "status": "PASS", "ops": True}],
			log=5, lang=["en"], notes=[1, None], error={"title": 7},
			suites=[{"key": "a", "tests": True, "levels": [{"key": "x", "under": True}, "nonsense", {"key": "y", "under": 0}]},
				"nonsense"])
		report = testers.parse(data, self.tester)
		check = report.checks[0]
		self.assertEqual((check.key, check.group, check.label, check.status, check.detail), ("1", "", "5", "OK", "['x']"))
		self.assertEqual([(test.name, test.status, test.detail, test.ops) for test in report.tests],
			[("", "3", "", None), ("a/b", "PASS", "", None)])
		self.assertEqual((report.log, report.lang, report.notes, report.error), (None, "en", ["1"], ("7", "")))
		self.assertEqual(report.suites, [{"key": "a", "name": "a", "group": "", "label": "a", "tests": 0,
			"levels": [{"key": "y", "name": "y", "under": 0}], "unit": "", "short": "a"}])

	def test_a_log_kept_only_when_it_can_be_a_path(self):
		for log in (5, "", "a\x00b", ["/tmp/a.log"], None):
			with self.subTest(log=log):
				self.assertIsNone(testers.parse(results(log=log), self.tester).log)
		self.assertEqual(testers.parse(results(log="/tmp/a b.log"), self.tester).log, "/tmp/a b.log")

	def test_an_error_without_a_title_still_says_the_tester_stopped(self):
		for error in ({"title": ""}, {"title": "  ", "detail": "killed"}, {"title": None}, {"detail": "killed"}):
			with self.subTest(error=error):
				report = testers.parse({"format": 1, "error": error}, self.tester)
				self.assertEqual(report.error[0], "libfterator stopped before the end.")
				self.assertEqual(report.error[1], error.get("detail", ""))
				self.assertFalse(report.passed)

	def test_a_lone_surrogate_becomes_a_question_mark(self):
		"""A file name decoded with surrogateescape then written in JSON ("caf\\udce9.c"): never a text UTF-8 cannot write."""
		data = json.loads(json.dumps(results(
			conformity=[{"key": "caf\udce9", "group": "caf\udce9", "label": "caf\udce9.c", "status": "KO\udce9",
				"detail": "caf\udce9"}],
			tests=[{"name": "caf\udce9/c", "status": "FAIL", "detail": "caf\udce9"}], notes=["caf\udce9"],
			error={"title": "stopped at caf\udce9.c", "detail": "caf\udce9"}, log="/tmp/caf\udce9.log", lang="caf\udce9",
			suites=[{"key": "caf\udce9", "name": "caf\udce9", "group": "caf\udce9", "unit": "caf\udce9",
				"levels": [{"key": "caf\udce9", "name": "caf\udce9", "under": 5}]}])))
		self.assertIn("\udce9", data["error"]["title"])
		report = testers.parse(data, self.tester)
		# Every text of the report can be written in UTF-8.
		json.dumps(asdict(replace(report, data=None)), ensure_ascii=False).encode("utf-8")
		self.assertEqual((report.checks[0].label, report.error[0], report.log), ("caf?.c", "stopped at caf?.c", "/tmp/caf?.log"))
		# The suite and its tests still go together.
		self.assertEqual((report.names, report.tests[0].function), ({"caf?": "caf?"}, "caf?"))
		testers.parse({"format": "caf\udce9"}, self.tester).error[0].encode("utf-8")

	def test_nothing_in_the_results_is_still_no_error(self):
		"""{"format": 1} alone, as before: no error, nothing tested."""
		report = testers.parse({"format": 1}, self.tester)
		self.assertIsNone(report.error)
		self.assertEqual((report.checks, report.tests), ([], []))

class TestEventsOfAnyShape(unittest.TestCase):
	"""The events of --stream are read without trusting them either."""

	def test_the_progress_keeps_its_types(self):
		progress = testers.Progress()
		events = (None, [], "plan", 5, {}, {"event": None}, {"event": 5}, {"event": "plan", "tests": "many"},
			{"event": "plan", "tests": True}, {"event": "plan", "tests": -3}, {"event": "plan", "tests": 2.5},
			{"event": "plan", "suites": "x"}, {"event": "plan", "suites": [1, {"key": 2}]}, {"event": "step", "step": ["a"]},
			{"event": "step"}, {"event": "check", "label": 5, "status": None},
			{"event": "test", "name": None, "status": [], "detail": 3, "ops": "x"})
		for event in events:
			with self.subTest(event=event):
				progress.update(event)
		self.assertEqual((progress.step, progress.tests_total, progress.tests_done, progress.suites), ("", 0, 1, []))
		self.assertEqual([(check.label, check.status) for check in progress.checks], [("5", "")])
		self.assertEqual([(test.name, test.status, test.detail) for test in progress.bad], [("", "[]", "3")])

	def test_a_line_is_an_event_only_when_it_is_an_object_with_an_event(self):
		lines = ["{", "{}", "[1]", "null", '{"event": "x"', '{"no": "event"}', ' {"event": "x"}', "plain"]
		self.assertEqual([testers._event(line) for line in lines], [None] * len(lines))
		self.assertEqual(testers._event('{"event": "x", "n": 1}\n'), {"event": "x", "n": 1})
		# Nested too deep for Python: skipped like any other line that is no event.
		self.assertIsNone(testers._event('{"event": ' + "[" * 100000 + "\n"))

	def test_a_lone_surrogate_in_an_event_becomes_a_question_mark(self):
		progress = testers.Progress()
		for event in ({"event": "step", "step": "caf\udce9"}, {"event": "plan", "tests": 1, "suites": [{"key": "caf\udce9"}]},
				{"event": "check", "group": "caf\udce9", "label": "caf\udce9", "status": "KO", "detail": "caf\udce9"},
				{"event": "test", "name": "caf\udce9/c", "status": "FAIL\udce9", "detail": "caf\udce9"}):
			progress.update(testers._event(json.dumps(event)))
		json.dumps(asdict(progress), ensure_ascii=False).encode("utf-8")
		self.assertEqual((progress.checks[0].label, progress.bad[0].name, list(progress.results)), ("caf?", "caf?/c", ["caf?"]))

class TestTheMarker(unittest.TestCase):
	"""A folder is a project of the tester when it has its marker file (with its text, when there is one)."""

	def test_a_file_or_a_file_that_speaks_of_the_project(self):
		with tempfile.TemporaryDirectory() as folder:
			folder = Path(folder)
			libfterator, pushterator = testers.find("libfterator"), testers.find("pushterator")
			(folder / "libft.h").write_text("")
			self.assertTrue(testers.has_marker(libfterator, folder))
			self.assertFalse(testers.has_marker(pushterator, folder))
			(folder / "Makefile").write_text("NAME = libft.a\n")
			self.assertFalse(testers.has_marker(pushterator, folder))
			(folder / "Makefile").write_text("NAME = push_swap\n")
			self.assertTrue(testers.has_marker(pushterator, folder))
			linerator = testers.find("linerator")
			self.assertFalse(testers.has_marker(linerator, folder))
			(folder / "get_next_line.c").write_text("")
			self.assertTrue(testers.has_marker(linerator, folder))

	def test_never_an_error_only_not_a_project(self):
		"""A folder that cannot be read, a NUL, a name too long: not a project (typing / in the full screen froze 42pal)."""
		folder = tempfile.TemporaryDirectory()
		self.addCleanup(folder.cleanup)
		locked = locked_folder(self, folder.name)
		for tester in (testers.find("libfterator"), testers.find("pushterator")):
			for path in (locked, locked / "deeper", f"{folder.name}/a\0b", Path(folder.name) / ("x" * 300)):
				self.assertFalse(testers.has_marker(tester, path), (tester.name, path))

	def test_is_folder_never_an_error(self):
		folder = tempfile.TemporaryDirectory()
		self.addCleanup(folder.cleanup)
		locked = locked_folder(self, folder.name)
		self.assertTrue(testers.is_folder(locked))
		for path in (locked / "deeper", f"{folder.name}/a\0b", Path(folder.name) / ("x" * 300), ""):
			self.assertFalse(testers.is_folder(path), path)

class TestFindTheProjects(unittest.TestCase):
	"""The folders that look like the project (libft.h for libfterator), found in the home folder."""

	def setUp(self):
		folder = tempfile.TemporaryDirectory()
		self.addCleanup(folder.cleanup)
		self.home = Path(folder.name)
		self.tester = testers.find("libfterator")

	def project(self, relative):
		path = self.home / relative
		path.mkdir(parents=True)
		(path / "libft.h").write_text("")
		return path

	def test_the_nearest_first(self):
		deep = self.project("42/common_core/rank0/libft")
		near = self.project("libft")
		printf = self.project("42/ft_printf/libft")
		self.assertEqual(testers.find_projects(self.tester, self.home), [near, printf, deep])

	def test_not_in_hidden_folders_nor_too_deep(self):
		self.project(".cache/libft")
		self.project("a/b/c/d/e/libft")
		self.project("node_modules/libft")
		self.assertEqual(testers.find_projects(self.tester, self.home), [])

	def test_a_folder_that_cannot_be_read_is_skipped(self):
		locked = self.home / "locked"
		locked.mkdir()
		locked.chmod(0)
		self.addCleanup(locked.chmod, 0o755)
		near = self.project("libft")
		self.assertEqual(testers.find_projects(self.tester, self.home), [near])

	def folders_read(self, stop_after=None):
		"""(the projects found, the folders read) by iter_projects in the home folder; stopped after `stop_after` read."""
		read = []
		scandir = os.scandir

		def counted(path):
			read.append(Path(path))
			return scandir(path)

		stop = None if stop_after is None else lambda: len(read) >= stop_after
		with mock.patch.object(testers.os, "scandir", counted):
			found = list(testers.iter_projects(self.tester, self.home, stop=stop))
		return found, read

	def test_nothing_more_is_read_once_stop_says_so(self):
		"""The folder screen left (Esc): the walk of the home folder ends at once."""
		for name in "abcdef":
			(self.home / name / "inner").mkdir(parents=True)
		last = self.project("f/inner/libft")
		found, read = self.folders_read()
		self.assertEqual((found, len(read)), ([last], 14))
		found, read = self.folders_read(stop_after=3)
		self.assertEqual((found, read), ([], [self.home, self.home / "a", self.home / "b"]))

	def test_the_last_one_tested_first(self):
		near = self.project("libft")
		other = self.project("work/libft")
		settings_file = self.home / "settings.json"
		testers.remember_project(self.tester, other, settings_file)
		self.assertEqual(testers.project_choices(self.tester, settings_file, self.home), [other, near])

	def test_the_last_one_tested_even_without_the_marker(self):
		elsewhere = self.home / "elsewhere"
		elsewhere.mkdir()
		settings_file = self.home / "settings.json"
		testers.remember_project(self.tester, elsewhere, settings_file)
		self.assertEqual(testers.project_choices(self.tester, settings_file, self.home), [elsewhere])

	def test_the_last_one_tested_in_a_folder_that_cannot_be_read_is_not_offered(self):
		locked = locked_folder(self, self.home)
		near = self.project("libft")
		settings_file = self.home / "settings.json"
		testers.remember_project(self.tester, locked / "libft", settings_file)
		self.assertEqual(testers.project_choices(self.tester, settings_file, self.home), [near])

class TestTheProjectRemembered(unittest.TestCase):

	def test_the_last_project_of_each_tester(self):
		with tempfile.TemporaryDirectory() as folder:
			path = Path(folder) / "settings.json"
			tester = testers.find("libfterator")
			self.assertIsNone(testers.last_project(tester, path))
			testers.remember_project(tester, "/home/me/libft", path)
			self.assertEqual(testers.last_project(tester, path), "/home/me/libft")
			# The other settings stay.
			data = json.loads(path.read_text())
			data["language"] = "fr"
			path.write_text(json.dumps(data))
			testers.remember_project(tester, "/home/me/other", path)
			self.assertEqual(json.loads(path.read_text())["language"], "fr")
			self.assertEqual(testers.last_project(tester, path), "/home/me/other")

	def test_the_language_given_to_the_tester(self):
		tester = testers.find("libfterator")
		self.assertEqual(testers.tester_language(tester, "fr"), "fr")
		self.assertEqual(testers.tester_language(tester, "en"), "en")
		# libfterator speaks French and English: English for the other languages.
		self.assertEqual(testers.tester_language(tester, "de"), "en")

if __name__ == "__main__":
	unittest.main()
