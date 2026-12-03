"""Tests of pal42.report: what a tester pastes in an issue.

Run all the tests from the project root with: python3 -m unittest -v
"""

import getpass
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pal42 import __version__
from pal42 import report as report_module
from pal42.report import full_report, home_as_tilde, report, report_text
from pal42.session import Session, SessionStore

ROOT = Path(__file__).resolve().parent.parent

class TestReport(unittest.TestCase):
	def setUp(self):
		self.tmp = tempfile.TemporaryDirectory()
		self.store = SessionStore(Path(self.tmp.name) / "state")

	def tearDown(self):
		self.tmp.cleanup()

	def test_the_version_python_system_and_tools(self):
		lines = dict(report(ROOT, self.store))
		self.assertEqual(lines["version"], __version__)
		self.assertTrue(lines["python"].startswith(f"{sys.version_info.major}.{sys.version_info.minor}"))
		self.assertIn("Linux", lines["system"])
		self.assertIn("cc:", lines["tools"])
		self.assertIn("valgrind:", lines["tools"])

	def test_a_clone_says_its_commit_and_an_archive_says_so(self):
		lines = dict(report(ROOT, self.store))
		commit = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"],
			capture_output=True, text=True).stdout.strip()
		self.assertIn(commit, lines["install"])
		self.assertTrue(lines["install"].startswith("git clone"))
		self.assertEqual(dict(report(Path(self.tmp.name), self.store))["install"], "archive (no git)")

	def test_the_exam_in_progress_and_the_last_one(self):
		self.assertEqual(dict(report(ROOT, self.store))["exam"], "none in progress")
		self.store.save(Session(exam="rank02", level=2, variant="shift_letters#5", started_at=0, mode="revision",
			attempts=3, oks=1, failures=2, passed_levels=[1]))
		self.store.add_history({"exam": "rank03", "end": "passed", "grade": 100.00000000000001})
		lines = dict(report(ROOT, self.store))
		self.assertEqual(lines["exam"], "rank02, level 2, revision mode, subject shift_letters#5, 3 grademe")
		self.assertEqual(lines["last exam"], "rank03, passed, 100/100")

	def session(self, **changes):
		fields = dict(exam="rank02", level=2, variant="shift_letters#5", started_at=1000.0, mode="exam",
			attempts=3, oks=1, failures=2, passed_levels=[1])
		fields.update(changes)
		return Session(**fields)

	def test_an_exam_over_whose_end_waits_in_session_json_is_not_in_progress(self):
		"""history.json could not be written: the end is kept in session.json (ended), the exam is over."""
		self.store.add_history({"exam": "rank03", "end": "passed", "grade": 100, "started_at": 1.0})
		self.store.save(self.session(ended={"exam": "rank02", "end": "time is up", "grade": 37.5,
			"started_at": 1000.0}))
		lines = dict(report(ROOT, self.store))
		self.assertEqual(lines["exam"], "none in progress")
		# The most recent exam is that one, not the last of the history.
		self.assertEqual(lines["last exam"], "rank02, time is up, 37.5/100 (not in history.json yet: kept in session.json)")

	def test_an_end_kept_in_session_json_and_already_in_the_history_is_not_said_waiting(self):
		"""The end reached history.json but session.json could not be removed: left, and the later exam is the last."""
		end = {"exam": "rank02", "end": "time is up", "grade": 37.5, "started_at": 1000.0}
		self.store.save(self.session(ended=end))
		self.store.add_history(end)
		self.store.add_history({"exam": "rank03", "end": "passed", "grade": 100, "started_at": 5000.0})
		lines = dict(report(ROOT, self.store))
		self.assertEqual(lines["exam"], "none in progress (the session.json of a finished exam is left)")
		self.assertEqual(lines["last exam"], "rank03, passed, 100/100")

	def test_an_empty_end_kept_in_session_json_is_over_as_for_the_shell(self):
		""""ended": {} written by hand: restore_saved never resumes it (not None), the report never says it in progress."""
		self.store.save(self.session(ended={}))
		lines = dict(report(ROOT, self.store))
		self.assertEqual(lines["exam"], "none in progress")
		self.assertTrue(lines["last exam"].endswith("(not in history.json yet: kept in session.json)"))

	def test_the_session_json_left_by_an_exam_already_in_the_history_is_not_in_progress(self):
		"""It could not be removed at the end (a read-only folder): same exam, same start as the last entry."""
		self.store.save(self.session())
		self.store.add_history({"exam": "rank02", "end": "passed", "grade": 100, "started_at": 1000.0})
		lines = dict(report(ROOT, self.store))
		self.assertEqual(lines["exam"], "none in progress (the session.json of a finished exam is left)")
		self.assertEqual(lines["last exam"], "rank02, passed, 100/100")

	def test_an_exam_of_the_same_name_started_later_is_in_progress(self):
		self.store.save(self.session(started_at=2000.0))
		self.store.add_history({"exam": "rank02", "end": "passed", "grade": 100, "started_at": 1000.0})
		self.assertEqual(dict(report(ROOT, self.store))["exam"],
			"rank02, level 2, exam mode, subject shift_letters#5, 3 grademe")

	def write(self, path, data):
		"""Write a state file of 42pal as it would be on disk."""
		self.store.folder.mkdir(parents=True, exist_ok=True)
		path.write_text(data if isinstance(data, str) else json.dumps(data))

	def test_an_exam_end_waiting_in_pending_json(self):
		"""history.json could not be written: the end waits in pending.json, the most recent exam."""
		self.write(self.store.history_file, [{"exam": "rank03", "end": "passed", "grade": 100, "started_at": 1.0}])
		self.write(self.store.pending_file, [{"exam": "rank02", "end": "time is up", "grade": 37.5, "started_at": 1000.0}])
		lines = dict(report(ROOT, self.store))
		self.assertEqual(lines["waiting"], "1 exam end not in history.json yet: kept in pending.json")
		self.assertEqual(lines["last exam"], "rank02, time is up, 37.5/100 (not in history.json yet: kept in pending.json)")
		self.assertEqual(lines["exam"], "none in progress")

	def test_two_exam_ends_waiting_the_last_one_is_the_last_exam(self):
		self.write(self.store.pending_file, [{"exam": "rank02", "end": "passed", "grade": 100, "started_at": 1000.0},
			{"exam": "rank03", "end": "given up", "grade": 0, "started_at": 2000.0}])
		lines = dict(report(ROOT, self.store))
		self.assertEqual(lines["waiting"], "2 exam ends not in history.json yet: kept in pending.json")
		self.assertEqual(lines["last exam"], "rank03, given up, 0/100 (not in history.json yet: kept in pending.json)")

	def test_a_session_json_whose_end_waits_in_pending_json_is_not_in_progress(self):
		self.store.save(self.session())
		self.write(self.store.pending_file, [{"exam": "rank02", "end": "passed", "grade": 100, "started_at": 1000.0}])
		self.assertEqual(dict(report(ROOT, self.store))["exam"],
			"none in progress (the session.json of a finished exam is left)")

	def test_a_pending_json_that_cannot_be_read_is_said(self):
		"""Ends of exams may be lost there: worth knowing in an issue. The history still gives the last exam."""
		self.write(self.store.history_file, [{"exam": "rank03", "end": "passed", "grade": 100, "started_at": 1.0}])
		self.write(self.store.pending_file, '[{"exam": "rank02", "end"')
		lines = dict(report(ROOT, self.store))
		self.assertEqual(lines["waiting"], "pending.json is broken: the exam ends in it cannot be read")
		self.assertEqual(lines["last exam"], "rank03, passed, 100/100")
		if os.geteuid() != 0:
			self.store.pending_file.write_text("[]")
			# No permission: unreadable for now (the folder still lets tearDown remove it).
			self.store.pending_file.chmod(0)
			self.assertEqual(dict(report(ROOT, self.store))["waiting"], "pending.json cannot be read for now")

	def test_nothing_waits_no_line(self):
		self.write(self.store.history_file, [{"exam": "rank03", "end": "passed", "grade": 100, "started_at": 1.0}])
		self.assertNotIn("waiting", dict(report(ROOT, self.store)))

	def test_odd_entries_of_the_history_are_no_crash(self):
		"""history.json written by hand: a last entry that is not an object, a grade that is not a number."""
		self.store.folder.mkdir(parents=True, exist_ok=True)
		self.store.history_file.write_text(json.dumps([{"exam": "rank02", "end": "passed", "grade": "full"}]))
		self.assertEqual(dict(report(ROOT, self.store))["last exam"], "rank02, passed, full/100")
		self.store.history_file.write_text(json.dumps([{"exam": "rank02", "end": "passed", "grade": "full"},
			"not an exam"]))
		self.assertEqual(dict(report(ROOT, self.store))["last exam"], "rank02, passed, full/100")

	def test_nothing_personal_in_it(self):
		"""No login, no home folder: it goes to a public issue."""
		text = report_text(ROOT, self.store)
		self.assertNotIn(getpass.getuser(), text)
		self.assertNotIn(str(Path.home()), text)
		self.assertTrue(text.startswith("42pal report"))

	def test_the_option_prints_it(self):
		result = subprocess.run([sys.executable, "-m", "pal42", "--report"], capture_output=True, text=True,
			cwd=ROOT)
		self.assertEqual(result.returncode, 0, result.stderr)
		self.assertIn(f"version     {__version__}", result.stdout)

class TestBytesThatAreNotUtf8(unittest.TestCase):
	"""What the machine says may hold bytes UTF-8 cannot read (latin-1): never an exception, a \ufffd instead."""

	def setUp(self):
		self.tmp = tempfile.TemporaryDirectory()
		self.store = SessionStore(Path(self.tmp.name) / "state")
		self.folder = os.fsencode(self.tmp.name)

	def tearDown(self):
		self.tmp.cleanup()

	def test_a_branch_whose_name_is_not_utf8(self):
		repo = self.folder + b"/repo"
		os.mkdir(repo)
		for args in ([b"init", b"-q"], [b"-c", b"user.name=x", b"-c", b"user.email=x@x", b"commit", b"-q",
				b"--allow-empty", b"-m", b"first"], [b"checkout", b"-q", b"-b", b"caf\xe9"]):
			subprocess.run([b"git", *args], cwd=repo, check=True, capture_output=True)
		install = dict(report(Path(os.fsdecode(repo)), self.store))["install"]
		self.assertTrue(install.startswith("git clone, caf\ufffd at "), install)

	def test_a_tool_that_prints_latin1(self):
		tools = self.folder + b"/bin"
		os.mkdir(tools)
		with open(tools + b"/cc", "wb") as cc:
			cc.write(b"#!/bin/sh\nprintf 'cc version caf\\351\\n'\n")
		os.chmod(tools + b"/cc", 0o755)
		with mock.patch.dict(os.environ, PATH=f"{os.fsdecode(tools)}:{os.environ['PATH']}"):
			self.assertIn("cc: cc version caf\ufffd", dict(report(ROOT, self.store))["tools"])

	def test_a_system_named_in_latin1(self):
		"""/etc/os-release in latin-1, a kernel whose name came with surrogateescape: the report can be written."""
		release = Path(self.tmp.name) / "os-release"
		release.write_bytes(b'NAME=x\nPRETTY_NAME="Debi\xe9n 12"\n')
		with mock.patch.object(report_module, "OS_RELEASE", release), \
				mock.patch("platform.release", return_value="6.1-caf\udce9"):
			system = dict(report(ROOT, self.store))["system"]
			text = report_text(ROOT, self.store)
		self.assertIn("6.1-caf?", system)
		self.assertIn("Debi\ufffdn 12", system)
		text.encode("utf-8")

class TestHomeAsTilde(unittest.TestCase):
	"""home_as_tilde: the home folder written ~, its real path too, the rule of a report."""

	def setUp(self):
		self.tmp = tempfile.TemporaryDirectory()

	def tearDown(self):
		self.tmp.cleanup()

	def test_the_home_folder_and_its_real_path_behind_a_symlink(self):
		real = Path(self.tmp.name) / "nfs" / "homes" / "student"
		real.mkdir(parents=True)
		home = Path(self.tmp.name) / "home"
		home.symlink_to(real)
		with mock.patch.object(Path, "home", return_value=home):
			self.assertEqual(home_as_tilde(f"{real}/.42pal/testers and {home}/.42pal"), "~/.42pal/testers and ~/.42pal")

	def test_only_a_letter_a_digit_or_an_underscore_after_it_makes_it_another_folder(self):
		home = Path(self.tmp.name) / "home" / "jdoe"
		with mock.patch.object(Path, "home", return_value=home):
			text = home_as_tilde(f"cannot read {home}. {home}-backup {home}/a {home}_old {home}2")
		self.assertEqual(text, f"cannot read ~. ~-backup ~/a {home}_old {home}2")

	def test_a_home_folder_that_is_the_root_changes_nothing(self):
		with mock.patch.object(Path, "home", return_value=Path("/")):
			self.assertEqual(home_as_tilde("/tmp/x"), "/tmp/x")

class TestFullReport(unittest.TestCase):
	"""full_report: the report of an issue about one subject, with the code and the last trace."""

	def setUp(self):
		self.tmp = tempfile.TemporaryDirectory()
		self.store = SessionStore(Path(self.tmp.name) / "state")

	def tearDown(self):
		self.tmp.cleanup()

	def test_the_system_the_subject_the_code_and_the_trace(self):
		text = full_report("shift_letters#5 (forward_shift_3)", "Assignment name  : forward_shift_3\n",
			{"forward_shift_3.c": "int\tmain(void)\n{\n}\n", "other.h": None}, "= Test 1 ===\nDiff KO\n", "c",
			ROOT, self.store)
		self.assertTrue(text.startswith("# 42pal report\n"))
		self.assertIn(f"version     {__version__}", text)
		self.assertIn("## Subject: shift_letters#5 (forward_shift_3)", text)
		self.assertIn("```text\nAssignment name  : forward_shift_3\n```", text)
		self.assertIn("### forward_shift_3.c\n\n```c\nint\tmain(void)\n{\n}\n```", text)
		self.assertIn("### other.h\n\nmissing", text)
		self.assertIn("## Last trace\n\n```text\n= Test 1 ===\nDiff KO\n```", text)

	def test_no_trace_yet(self):
		text = full_report("x#1 (x)", "s", {"x.py": "pass\n"}, None, "python", ROOT, self.store)
		self.assertIn("```python\npass\n```", text)
		self.assertIn("## Last trace\n\nno grademe yet", text)
