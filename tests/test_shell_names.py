"""The names of a Shell that code kept outside this repository relies on.

The cheat menu (pal42/cheat.py) is sealed in pal42/cheat.pack: its code
cannot be changed without the passphrase, and it uses these names of the
examshell. A rename would break it in silence, so they are pinned here,
with the ExamSession behind them.

Run all the tests from the project root with: python3 -m unittest -v
"""

import io
import tempfile
import unittest
from pathlib import Path
from random import Random

from pal42.catalog import Catalog
from pal42.cli.shell import Shell
from pal42.cli.workspace import Workspace
from pal42.exam import load_exam
from pal42.retry import RetryPolicy
from pal42.session import SessionStore
from pal42.themes import Theme
from tests.helpers import ECHO
# After pal42.cli, which puts the rich of vendor/ on the path.
from rich.console import Console

THEMES = {"char_sets": Theme("char_sets", "Compare characters", {"rank02": (1, 2)})}
CATALOG = Catalog({"echo_first": ECHO.exercise}, [])

class TestShellNames(unittest.TestCase):
	"""Each name read, written or called as the sealed code does."""

	def setUp(self):
		self.tmp = tempfile.TemporaryDirectory()
		console = Console(file=io.StringIO(), width=100, color_system=None)
		self.shell = Shell(console, None, None, Workspace(Path(self.tmp.name)), rng=Random(1),
			sleep=lambda seconds: None, catalog=CATALOG, themes=THEMES)
		self.exam = load_exam("rank02", catalog=CATALOG, themes=THEMES)
		self.shell.start(self.exam, 1)

	def tearDown(self):
		self.tmp.cleanup()

	def test_these_names_can_be_written_and_read_back(self):
		shell = self.shell
		values = {
			"level": 2,
			"variant": self.exam.draw(2, Random(3)),
			"failures": 3,
			"next_grademe_at": 1234.5,
			"retry": RetryPolicy((1, 2)),
			"cheated": True,
			"cheat_kept_retry": RetryPolicy((0,)),
		}
		for name, value in values.items():
			with self.subTest(name):
				setattr(shell, name, value)
				self.assertIs(getattr(shell, name), value)

	def test_the_state_written_on_the_shell_is_the_state_of_its_exam(self):
		"""Written on the shell, seen by the session that applies the rules."""
		self.shell.failures = 4
		self.shell.next_grademe_at = 99.0
		self.assertEqual(self.shell.session.failures, 4)
		self.assertEqual(self.shell.session.next_grademe_at, 99.0)

	def test_these_names_can_be_read(self):
		self.assertIs(self.shell.exam, self.exam)
		self.assertIsInstance(self.shell.rng, Random)

	def test_these_methods_can_be_called(self):
		for name in ("_level_passed", "_save", "show_subject", "_catalog"):
			with self.subTest(name):
				self.assertTrue(callable(getattr(self.shell, name)))
		self.assertEqual(self.shell._catalog(), (CATALOG, THEMES))

class TestSessionOfTheShell(unittest.TestCase):
	"""The ExamSession behind those names: each new exam keeps what the shell was given."""

	def test_a_new_exam_keeps_the_clock_the_draws_the_mode_and_the_store(self):
		"""_reset (back to the menus, an exam forgotten) starts afresh with the same clock, rng, mode and store.

		start() draws through session.rng: a new Random there would change
		the subjects of a seeded shell.
		"""
		tmp = tempfile.TemporaryDirectory()
		self.addCleanup(tmp.cleanup)
		clock, rng = (lambda: 5000.0), Random(2)
		store = SessionStore(Path(tmp.name) / ".42pal")
		console = Console(file=io.StringIO(), width=100, color_system=None)
		shell = Shell(console, None, None, Workspace(Path(tmp.name) / "42pal_exam"), rng=rng, clock=clock,
			sleep=lambda seconds: None, mode="revision", store=store, catalog=CATALOG, themes=THEMES)
		exam = load_exam("rank02", catalog=CATALOG, themes=THEMES)
		shell.start(exam, 1)
		before = shell.session
		shell._reset()
		self.assertIsNot(shell.session, before)
		self.assertIsNone(shell.exam)
		self.assertIsNone(shell.started_at)
		self.assertIs(shell.rng, rng)
		self.assertIs(shell.clock, clock)
		self.assertEqual(shell.mode, "revision")
		self.assertIs(shell.store, store)
		shell.start(exam, 1)
		self.assertEqual(shell.started_at, 5000.0)
