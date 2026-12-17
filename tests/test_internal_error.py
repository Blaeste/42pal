"""Tests of an internal error of 42pal during a grademe: the exam goes on.

Whatever fails in 42pal while grading (a bug, a tool that answers in an
unexpected way), the student is told, the traceback is kept in traces/, the
grademe does not count, and the examshell (plain or full screen) stays.

Run all the tests from the project root with: python3 -m unittest -v
"""

import getpass
import io
import json
import tempfile
import unittest
from pathlib import Path
from random import Random
from unittest import mock

from pal42.cli import display
from pal42.cli.practice import PracticeShell
from pal42.cli.shell import Shell, without_personal
from pal42.cli.workspace import Workspace
from pal42.exam import load_exam
from pal42.session import SessionStore
from tests.helpers import ECHO_OK, unfolded
from tests.test_cli import ECHO_CATALOG, ECHO_THEMES, FakeClock, Script, output
from tests.test_tui import FullScreenTest, log_text, screen_test

# After pal42.cli: it puts the rich of vendor/ in Python's path.
from rich.console import Console  # noqa: E402

def broken_grade(*args, **kwargs):
	"""A grade() with a bug in it."""
	raise RuntimeError("a bug of 42pal")

class TestPlainShell(unittest.TestCase):
	"""The text examshell, with a grademe that fails inside 42pal."""

	def setUp(self):
		self.tmp = tempfile.TemporaryDirectory()
		self.root = Path(self.tmp.name) / "42pal_exam"
		self.store = SessionStore(Path(self.tmp.name) / ".42pal")
		console = Console(file=io.StringIO(), width=100, color_system=None)
		self.shell = Shell(console, Script().ask, None, Workspace(self.root), rng=Random(1),
			clock=FakeClock(), sleep=lambda seconds: None, store=self.store)
		self.shell.start(load_exam("rank02", catalog=ECHO_CATALOG, themes=ECHO_THEMES), 1)
		rendu = self.root / "rendu" / self.shell.variant.name
		(rendu / "echo_first.c").write_text(ECHO_OK, encoding="utf-8")

	def tearDown(self):
		self.tmp.cleanup()

	def test_the_student_is_told_and_the_exam_goes_on(self):
		with mock.patch("pal42.cli.shell.grade", broken_grade):
			self.assertFalse(self.shell.handle("grademe"))
		text = output(self.shell)
		self.assertIn("Internal error of 42pal: this grademe was not graded.", text)
		# The console wraps it at 100 columns.
		self.assertIn("Type report, then open an issue with the file it writes.", " ".join(text.split()))
		self.assertNotIn("KO", text.split("Internal error")[1])

	def test_the_grademe_does_not_count(self):
		"""No KO: no failure, no wait before the next grademe, nothing in grades.json."""
		with mock.patch("pal42.cli.shell.grade", broken_grade):
			self.shell.handle("grademe")
		self.assertEqual((self.shell.failures, self.shell.attempts), (0, 0))
		self.assertIsNone(self.shell.next_grademe_at)
		self.assertFalse(self.store.grades_file.exists()
			and json.loads(self.store.grades_file.read_text(encoding="utf-8")))
		# The next grademe is graded at once, and passes.
		self.shell.handle("grademe")
		self.assertEqual(self.shell.level, 2)
		self.assertEqual(self.shell.attempts, 1)

	def test_the_traceback_is_kept_in_traces(self):
		with mock.patch("pal42.cli.shell.grade", broken_grade):
			self.shell.handle("grademe")
		traces = list((self.root / "traces").glob("internal_error_*.trace"))
		self.assertEqual(len(traces), 1)
		text = traces[0].read_text(encoding="utf-8")
		self.assertIn("RuntimeError: a bug of 42pal", text)
		self.assertIn(self.shell.variant.id, text)
		# Its whole path, cut by rich when it is wider than the console (a long TMPDIR).
		self.assertIn(f"Details: {display.short_path(traces[0])}", unfolded(output(self.shell)))

	def test_nothing_personal_in_the_traceback_file(self):
		"""It goes to a public issue: the home folder as ~, no login (the rule of ./42pal --report)."""
		def personal_grade(*args, **kwargs):
			raise RuntimeError(f"cannot read {Path.home()}/notes as {getpass.getuser()}")

		# The workspace in the home folder, as ~/42pal_exam is.
		with mock.patch.object(Path, "home", return_value=Path(self.tmp.name)):
			with mock.patch("pal42.cli.shell.grade", personal_grade):
				self.shell.handle("grademe")
			text = next((self.root / "traces").glob("internal_error_*.trace")).read_text(encoding="utf-8")
			self.assertNotIn(str(Path.home()), text)
		self.assertNotIn(getpass.getuser(), text)
		self.assertIn("RuntimeError: cannot read ~/notes as <login>", text)
		self.assertIn("rendu: ~/42pal_exam/rendu/echo_first", text)
		self.assertIn('pal42/cli/shell.py", line', text)

	def test_the_real_path_of_a_home_folder_behind_a_symlink_is_also_written_home(self):
		"""./42pal runs from the real path (cd -P in its launcher), and a home folder can be a symlink to it."""
		real = Path(self.tmp.name) / "nfs" / "homes" / "student"
		real.mkdir(parents=True)
		home = Path(self.tmp.name) / "home"
		home.symlink_to(real)
		with mock.patch.object(Path, "home", return_value=home):
			text = without_personal(f'File "{real}/42pal/pal42/cli/shell.py", line 1\nrendu: {home}/42pal_exam')
		self.assertEqual(text, 'File "~/42pal/pal42/cli/shell.py", line 1\nrendu: ~/42pal_exam')

	def test_the_home_folder_is_written_home_before_a_dot_or_a_dash(self):
		"""Too much is safe: the end of a sentence, or ~-backup, rather than the path of a home folder."""
		home = Path(self.tmp.name) / "home" / "jdoe"
		# A login with dashes: never in the name of a temporary folder.
		with mock.patch.object(Path, "home", return_value=home), mock.patch("getpass.getuser", return_value="no-one"):
			text = without_personal(f"cannot read {home}. {home}-backup {home}/a {home}_old {home}2")
		self.assertEqual(text, f"cannot read ~. ~-backup ~/a {home}_old {home}2")

	def test_the_login_is_hidden_between_dashes_underscores_and_dots(self):
		"""A folder out of the home folder can hold the login next to them: /goinfre/<login>-exam."""
		with mock.patch("getpass.getuser", return_value="jdoe"):
			text = without_personal("/goinfre/jdoe-exam /tmp/42pal_jdoe/ jdoe.trace jdoe@student jdoe2 xjdoe")
		self.assertEqual(text, "/goinfre/<login>-exam /tmp/42pal_<login>/ <login>.trace <login>@student jdoe2 xjdoe")

	def test_two_errors_in_the_same_second_keep_both_files(self):
		"""The second one gets -2 after the time: its name still ends with the subject, as report wants."""
		with mock.patch("pal42.cli.shell.grade", broken_grade):
			self.shell.handle("grademe")
			self.shell.handle("grademe")
		traces = list((self.root / "traces").glob("internal_error_*.trace"))
		first = min(traces, key=lambda trace: len(trace.name))
		stamp = first.name.removesuffix("_echo_first.trace")
		self.assertEqual({trace.name for trace in traces}, {first.name, f"{stamp}-2_echo_first.trace"})
		for trace in traces:
			self.assertIn("RuntimeError: a bug of 42pal", trace.read_text(encoding="utf-8"))

	def test_report_then_holds_the_traceback(self):
		"""report, as the student is told: the file for the issue has the traceback as its last trace."""
		with mock.patch("pal42.cli.shell.grade", broken_grade):
			self.shell.handle("grademe")
		self.shell.handle("report")
		text = self.shell.last_report.read_text(encoding="utf-8")
		last_trace = text.split("## Last trace", 1)[1]
		self.assertIn("Internal error of 42pal while grading", last_trace)
		self.assertIn("RuntimeError: a bug of 42pal", last_trace)
		# The text of the file, nothing personal in it: the report adds nothing to it.
		trace = next((self.root / "traces").glob("internal_error_*.trace"))
		self.assertIn(trace.read_text(encoding="utf-8").rstrip("\n"), last_trace)

	def test_ctrl_c_still_stops_the_exam(self):
		"""Only the errors of 42pal are caught: Ctrl-C still stops it, to be resumed later."""
		with mock.patch("pal42.cli.shell.grade", side_effect=KeyboardInterrupt):
			with self.assertRaises(KeyboardInterrupt):
				self.shell.handle("grademe")

class TestPractice(unittest.TestCase):
	def test_a_practice_grademe_that_fails_inside_42pal_is_not_passed(self):
		with tempfile.TemporaryDirectory() as tmp:
			console = Console(file=io.StringIO(), width=100, color_system=None)
			shell = PracticeShell(console, Script().ask, Workspace(Path(tmp) / "42pal_exam"), rng=Random(1),
				sleep=lambda seconds: None, catalog=ECHO_CATALOG, themes=ECHO_THEMES)
			shell.theme = "char_sets"
			shell.next_subject()
			with mock.patch("pal42.cli.shell.grade", broken_grade):
				self.assertFalse(shell.handle("grademe"))
			self.assertEqual((shell.passed, shell.attempts), (0, 0))
			self.assertIn("Internal error of 42pal", output(shell))

class TestFullScreen(FullScreenTest):
	@screen_test
	async def test_the_full_screen_stays_alive(self):
		"""The grading thread of the full screen ends the app on an error: none comes out of it."""
		app = self.exam_app()
		async with app.run_test(size=(100, 40)) as pilot:
			await self.login_to_exams(pilot)
			await pilot.press("enter", "enter")
			await pilot.pause()
			with mock.patch("pal42.cli.shell.grade", broken_grade):
				await self.type(pilot, "grademe")
				await self.wait_grading(pilot, app.screen)
			self.assertTrue(app.is_running)
			self.assertIn("Internal error of 42pal", log_text(app.screen))
			# The exam goes on: a right rendu then passes.
			rendu = self.root / "rendu" / app.shell.variant.name
			(rendu / "echo_first.c").write_text(ECHO_OK, encoding="utf-8")
			await self.type(pilot, "grademe")
			await self.wait_grading(pilot, app.screen)
			self.assertEqual(app.shell.level, 2)

if __name__ == "__main__":
	unittest.main()
