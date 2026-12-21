"""Tests of the full-screen interface (pal42.cli.tui), driven by textual's pilot.

The pilot runs the app in a virtual terminal and presses keys in it; the
shells behind are the same as in the text interface.

Run all the tests from the project root with: python3 -m unittest -v
"""

import asyncio
import contextlib
import functools
import io
import os
import signal
import sys
import tempfile
import threading
import time
import unittest
from dataclasses import replace
from pathlib import Path
from random import Random
from unittest import mock

import pal42.cli  # noqa: F401  (puts vendor/ in Python's path, for textual)
from pal42 import settings
from pal42 import testers as testers_core
from pal42.catalog import Catalog
from pal42.grader import grade as real_grade
from pal42.runners import base
from pal42.cli import display
from pal42.cli.tui import (
	FolderScreen, LoginScreen, MenuScreen, Pal42App, ScreenPracticeShell, ScreenShell, SessionScreen, TesterScreen,
	capture_console, crashes_app, run_exam, run_practice,
)
from rich.cells import cell_len
from textual.widgets._toast import Toast
from pal42.cli.workspace import Workspace
from pal42.session import Session, SessionStore
from tests.helpers import ECHO, ECHO_OK, unfolded
from tests.test_cli import ECHO_CATALOG, ECHO_THEMES, FakeClock
from tests.test_testers import alive

def log_text(screen):
	"""Everything the session screen wrote in its log."""
	return "\n".join(line.text for line in screen.query_one("#log").lines)

def link_cells(widget, target):
	"""The cells of `widget` that open `target` when clicked, as offsets in it, in reading order.

	Where the screen draws the link: on the line of its label, or below it
	and over several lines when the path is long (a long TMPDIR).
	"""
	region = widget.region
	return [(x - region.x, y - region.y) for y in range(region.y, region.bottom) for x in range(region.x, region.right)
		if target in str(widget.screen.get_style_at(x, y).meta.get("@click", ""))]

def screen_test(method):
	"""Run an async test with asyncio.run.

	unittest's IsolatedAsyncioTestCase runs its loop in debug mode, which
	makes textual several times slower.
	"""
	@functools.wraps(method)
	def run(self):
		asyncio.run(method(self))
	return run

def quiet(app):
	"""The app without its animations: the pilot would wait for each one."""
	app.animation_level = "none"
	return app

class FullScreenTest(unittest.TestCase):
	"""A temporary workspace and store for each test."""

	def setUp(self):
		self.tmp = tempfile.TemporaryDirectory()
		self.root = Path(self.tmp.name) / "42pal_exam"
		self.store = SessionStore(Path(self.tmp.name) / ".42pal")
		self.clock = FakeClock()
		# A screen that goes away while its thread runs a program stops the programs of 42pal for good
		# (stop_programs, as on SIGTERM): the next tests run theirs.
		self.addCleanup(setattr, base, "_stopping", False)

	def tearDown(self):
		self.tmp.cleanup()

	def exam_app(self, catalog=ECHO_CATALOG, themes=ECHO_THEMES):
		shell = ScreenShell(capture_console(), None, None, Workspace(self.root), rng=Random(1),
			clock=self.clock, sleep=lambda seconds: None, store=self.store,
			catalog=catalog, themes=themes)
		return quiet(Pal42App(shell, user="student"))

	async def type(self, pilot, text):
		"""Type `text` in the command line, then Enter."""
		await pilot.press(*text, "enter")
		await pilot.pause()

	async def wait_grading(self, pilot, screen):
		"""Wait until the grading thread is done (10 seconds at most)."""
		for _ in range(200):
			await pilot.pause(0.05)
			if not screen.busy:
				return
		self.fail("the grading never ended")

	async def login(self, pilot):
		"""Enter twice: the login given, then any password."""
		await pilot.pause()
		await pilot.press("enter", "enter")
		await pilot.pause()

	async def login_to_exams(self, pilot):
		"""Log in, then Enter in the first menu: the exams (practice comes after them)."""
		await self.login(pilot)
		self.assertEqual(self.app_title(pilot), "What do you want to do?")
		await pilot.press("enter")
		await pilot.pause()

	def app_title(self, pilot):
		return pilot.app.screen.title

class TestExamScreens(FullScreenTest):
	"""Login, menus, then the session screen."""

	@screen_test
	async def test_login_then_mode_and_level_then_the_subject(self):
		"""One exam only: the mode menu comes first; revision asks the level."""
		app = self.exam_app()
		async with app.run_test(size=(100, 40)) as pilot:
			await pilot.pause()
			self.assertIsInstance(app.screen, LoginScreen)
			await self.login_to_exams(pilot)
			self.assertIsInstance(app.screen, MenuScreen)
			self.assertEqual(app.screen.title, "Exam Rank 02 · mode")
			await pilot.press("enter")
			await pilot.pause()
			self.assertEqual(app.screen.title, "Exam Rank 02 · starting level")
			await pilot.press("enter")
			await pilot.pause()
			self.assertIsInstance(app.screen, SessionScreen)
			self.assertEqual((app.shell.mode, app.shell.level), ("revision", 1))
			self.assertEqual(app.shell.user, "student")

	@screen_test
	async def test_commands_go_to_the_shell_and_their_output_to_the_log(self):
		"""status shows the level; a grademe of a right rendu passes, in a thread."""
		app = self.exam_app()
		async with app.run_test(size=(100, 40)) as pilot:
			await self.login_to_exams(pilot)
			await pilot.press("enter", "enter")
			await pilot.pause()
			await self.type(pilot, "s")
			self.assertRegex(log_text(app.screen), r"Level\s+1 of 4")
			rendu = self.root / "rendu" / app.shell.variant.name
			(rendu / "echo_first.c").write_text(ECHO_OK, encoding="utf-8")
			await self.type(pilot, "grademe")
			await self.wait_grading(pilot, app.screen)
			self.assertIn("OK", log_text(app.screen))
			self.assertEqual(app.shell.level, 2)

	@screen_test
	async def test_up_and_down_go_through_the_commands_typed(self):
		"""Up brings back status, then grademe... ; down goes back to what was being typed."""
		app = self.exam_app()
		async with app.run_test(size=(100, 40)) as pilot:
			await self.login_to_exams(pilot)
			await pilot.press("enter", "enter")
			await pilot.pause()
			command = app.screen.query_one("#command")
			await self.type(pilot, "help")
			await self.type(pilot, "status")
			await self.type(pilot, "status")
			await pilot.press("h", "e")
			await pilot.press("up")
			self.assertEqual(command.value, "status")
			await pilot.press("up")
			self.assertEqual(command.value, "help")
			await pilot.press("up")
			self.assertEqual(command.value, "help")
			await pilot.press("down", "down")
			self.assertEqual(command.value, "he")
			await pilot.press("backspace", "backspace", "up", "enter")
			await pilot.pause()
			self.assertEqual(log_text(app.screen).count("examshell> status"), 3)

	@screen_test
	async def test_exam_mode_skips_the_level_menu_and_finish_ends(self):
		"""Exam mode starts at level 1; finish, then Enter leaves with the summary."""
		app = self.exam_app()
		async with app.run_test(size=(100, 40)) as pilot:
			await self.login_to_exams(pilot)
			await pilot.press("up", "enter")
			await pilot.pause()
			self.assertIsInstance(app.screen, SessionScreen)
			self.assertEqual(app.shell.mode, "exam")
			await self.type(pilot, "finish")
			self.assertIn("End of the exam", log_text(app.screen))
			await pilot.press("enter")
			await pilot.pause()
		self.assertIn("End of the exam", app.return_value)
		self.assertEqual(self.store.history()[0]["end"], "finish")

	@screen_test
	async def test_the_menu_does_not_move_when_the_details_change(self):
		"""Exam, Revision and Back have details of different lengths: the card stays."""
		app = self.exam_app()
		async with app.run_test(size=(100, 40)) as pilot:
			await self.login(pilot)
			card = app.screen.query_one(".card")
			places = set()
			for key in ["up", "down", "down", "up"]:
				await pilot.press(key)
				await pilot.pause()
				places.add((card.region.y, app.screen.query_one(".details").region.height))
			self.assertEqual(len(places), 1, places)

	@screen_test
	async def test_the_password_field_says_nothing(self):
		app = self.exam_app()
		async with app.run_test(size=(100, 40)) as pilot:
			await pilot.pause()
			self.assertEqual(app.screen.query_one("#password").placeholder, "")

	@screen_test
	async def test_escape_in_the_first_menu_quits(self):
		app = self.exam_app()
		async with app.run_test(size=(100, 40)) as pilot:
			await self.login(pilot)
			await pilot.press("escape")
			await pilot.pause()
		self.assertIsNone(app.return_value)
		self.assertIsNone(app.shell.exam)

	@screen_test
	async def test_back_goes_to_the_menu_before(self):
		"""The real exams: piscine, then Back from the exams: who are you again."""
		app = self.exam_app(catalog=None, themes=None)
		async with app.run_test(size=(100, 40)) as pilot:
			await self.login(pilot)
			self.assertEqual(app.screen.title, "What do you want to do?")
			await pilot.press("enter")
			await pilot.pause()
			self.assertEqual(app.screen.title, "Choose your exam")
			await pilot.press("escape")
			await pilot.pause()
			self.assertEqual(app.screen.title, "What do you want to do?")

	@screen_test
	async def test_practice_from_the_first_menu(self):
		"""Practice, Back from the languages, Practice again, C, a theme: the practice screen."""
		app = self.exam_app(catalog=None, themes=None)
		async with app.run_test(size=(100, 40)) as pilot:
			await self.login(pilot)
			self.assertEqual(app.screen.title, "What do you want to do?")
			await pilot.press("down", "down", "enter")
			await pilot.pause()
			self.assertEqual(app.screen.title, "Choose a language")
			await pilot.press("escape")
			await pilot.pause()
			self.assertEqual(app.screen.title, "What do you want to do?")
			await pilot.press("down", "down", "enter")
			await pilot.pause()
			await pilot.press("enter")
			await pilot.pause()
			self.assertEqual(app.screen.title, "Choose a theme to practise")
			await pilot.press("enter")
			await pilot.pause()
			self.assertIsInstance(app.screen, SessionScreen)
			self.assertTrue(app.practice)
			self.assertEqual(app.shell.variant.exercise.language, "c")
			await self.type(pilot, "f")
			self.assertIn("Practice summary", log_text(app.screen))

	@screen_test
	async def test_a_saved_exam_can_be_resumed(self):
		"""Resume: the same level and subject as when the terminal was closed."""
		self.store.save(Session(
			exam="rank02", level=2, variant="echo_first#5", started_at=self.clock.now - 600,
			mode="exam", attempts=2, oks=1, failures=0, passed_levels=[1],
		))
		app = self.exam_app()
		async with app.run_test(size=(100, 40)) as pilot:
			await self.login(pilot)
			self.assertEqual(app.screen.title, "Resume your exam?")
			await pilot.press("enter")
			await pilot.pause()
			self.assertIsInstance(app.screen, SessionScreen)
			self.assertEqual((app.shell.level, app.shell.variant.id), (2, "echo_first#5"))

class TestUpdateScreen(FullScreenTest):
	"""The update found at launch, offered after the login."""

	@screen_test
	async def test_update_now_pulls_then_restarts(self):
		from pal42.cli.tui import RESTART
		from pal42.update import Update
		from tests.test_cli import FakeCheck
		app = self.exam_app()
		app.update_check = FakeCheck(Update(3, ("feat: add a",)))
		pulls = []
		app.updater = lambda: pulls.append(1) or (True, "")
		async with app.run_test(size=(100, 40)) as pilot:
			await self.login(pilot)
			self.assertEqual(app.screen.title, "A new version of 42pal")
			await pilot.press("enter")
			for _ in range(100):
				await pilot.pause(0.05)
				if pulls and app.return_value is RESTART:
					break
		self.assertEqual(pulls, [1])
		self.assertIs(app.return_value, RESTART)

	@screen_test
	async def test_the_update_is_said_in_the_language_of_42pal(self):
		"""Updating… is translated like the rest: in French while the pull runs (here, then fails)."""
		from pal42 import i18n
		from pal42.update import Update
		from tests.test_cli import FakeCheck
		self.addCleanup(i18n.set_language, "en")
		i18n.set_language("fr")
		app = self.exam_app()
		app.update_check = FakeCheck(Update(3, ("feat: add a",)))
		app.updater = lambda: (False, "no network")
		async with app.run_test(size=(100, 40), notifications=True) as pilot:
			await self.login(pilot)
			await pilot.press("enter")
			for _ in range(100):
				await pilot.pause(0.05)
				if len(toasts(app)) >= 2:
					break
			self.assertIn("Mise à jour…", toasts(app))

	@screen_test
	async def test_not_now_goes_to_the_menus(self):
		from pal42.update import Update
		from tests.test_cli import FakeCheck
		app = self.exam_app()
		app.update_check = FakeCheck(Update(1, ("fix: b",)))
		async with app.run_test(size=(100, 40)) as pilot:
			await self.login(pilot)
			await pilot.press("down", "enter")
			await pilot.pause()
			self.assertEqual(app.screen.title, "What do you want to do?")
			await pilot.press("enter")
			await pilot.pause()
			self.assertEqual(app.screen.title, "Exam Rank 02 · mode")

class TestPracticeScreens(FullScreenTest):
	"""./42pal practice in full screen."""

	@screen_test
	async def test_theme_menu_then_next_subject(self):
		shell = ScreenPracticeShell(capture_console(), None, Workspace(self.root), rng=Random(1),
			catalog=ECHO_CATALOG, themes=ECHO_THEMES, sleep=lambda seconds: None)
		app = quiet(Pal42App(shell, practice=True))
		async with app.run_test(size=(100, 40)) as pilot:
			await pilot.pause()
			self.assertEqual(app.screen.title, "Choose a theme to practise")
			await pilot.press("enter")
			await pilot.pause()
			self.assertIsInstance(app.screen, SessionScreen)
			first = shell.variant.id
			await self.type(pilot, "n")
			self.assertNotEqual(shell.variant.id, first)
			await self.type(pilot, "f")
			self.assertIn("Practice summary", log_text(app.screen))

	@screen_test
	async def test_language_menu_then_back_from_the_themes(self):
		"""C and Python themes: the language first; Back from the themes goes back to it."""
		from pal42.catalog import Catalog
		from pal42.themes import Theme
		from tests.helpers import ECHO, make_exercise
		python_exo = make_exercise(name="py_echo", language="python", allowed_functions=(),
			themes=("py_sets",), expected_files=("py_echo.py",))
		catalog = Catalog({"echo_first": ECHO.exercise, "py_echo": python_exo}, [])
		themes = dict(ECHO_THEMES, py_sets=Theme("py_sets", "Compare in Python", {"rank03": (1,)}))
		shell = ScreenPracticeShell(capture_console(), None, Workspace(self.root), rng=Random(1),
			catalog=catalog, themes=themes, sleep=lambda seconds: None)
		app = quiet(Pal42App(shell, practice=True))
		async with app.run_test(size=(100, 40)) as pilot:
			await pilot.pause()
			self.assertEqual(app.screen.title, "Choose a language")
			await pilot.press("down", "enter")
			await pilot.pause()
			self.assertEqual(app.screen.title, "Choose a theme to practise")
			# py_sets, then Back.
			await pilot.press("down", "enter")
			await pilot.pause()
			self.assertEqual(app.screen.title, "Choose a language")
			await pilot.press("enter")
			await pilot.pause()
			await pilot.press("enter")
			await pilot.pause()
			self.assertIsInstance(app.screen, SessionScreen)
			self.assertEqual(shell.variant.exercise.name, "echo_first")

class TestLinks(FullScreenTest):
	"""Paths and web addresses open with a click."""

	def test_rich_links_and_web_addresses_become_clickable(self):
		"""A file link of the shell, and an https address, get a click action."""
		from rich.text import Text
		from pal42.cli.tui import clickable
		text = clickable(Text.from_markup(
			"Trace: [link=file:///tmp/x/01_a.trace]~/x/01_a.trace[/link] see https://42.fr/en now"))
		actions = {span.style.meta.get("@click") for span in text.spans
			if not isinstance(span.style, str) and span.style.meta}
		self.assertIn("app.open_link('/tmp/x/01_a.trace')", actions)
		self.assertIn("app.open_link('https://42.fr/en')", actions)

	@screen_test
	async def test_open_link_runs_the_opener_of_the_system(self):
		"""xdg-open (open on macOS) gets the path; a notification says it."""
		app = self.exam_app()
		launched = []
		app.launch = launched.append
		async with app.run_test(size=(100, 40)) as pilot:
			app.action_open_link("/tmp/somewhere")
			await pilot.pause()
		self.assertEqual(launched[0][-1], "/tmp/somewhere")
		self.assertIn(launched[0][0], ("xdg-open", "open"))

	@screen_test
	async def test_the_paths_of_the_subject_are_clickable(self):
		"""Read it and Hand in open the subject file and the rendu folder."""
		app = self.exam_app()
		async with app.run_test(size=(100, 40)) as pilot:
			await self.login_to_exams(pilot)
			await pilot.press("enter", "enter")
			await pilot.pause()
			where = app.screen.query_one("#subject").content
			actions = [span.style.meta["@click"] for span in where.spans
				if not isinstance(span.style, str) and "@click" in span.style.meta]
			name = app.shell.variant.name
			self.assertTrue(any(f"subjects/{name}/subject.en.txt" in action for action in actions))
			self.assertTrue(any(f"rendu/{name}" in action for action in actions))
			# A real click on the path, at its first and its last cell (on the next line when the path is cut),
			# opens the subject.
			launched = []
			app.launch = launched.append
			cells = link_cells(app.screen.query_one("#subject"), f"subjects/{name}/subject.en.txt")
			self.assertTrue(cells)
			for offset in (cells[0], cells[-1]):
				await pilot.click("#subject", offset=offset)
				await pilot.pause()
			self.assertEqual(len(launched), 2, launched)
			self.assertTrue(all(command[-1].endswith(f"{name}/subject.en.txt") for command in launched), launched)
			# The link covers the whole path shown, on each line it takes, counted in cells (a wide character takes two).
			self.assertEqual(len(cells), cell_len(display.short_path(launched[0][-1])))

class TestPlainLinks(unittest.TestCase):
	"""The text interface: the paths of the subject panel are terminal links."""

	def test_subject_panel_links_its_paths(self):
		from rich.console import Console
		from pal42.cli import display
		from pal42.exam import load_exam
		from pal42.variant import draw
		exam = load_exam("rank02", catalog=ECHO_CATALOG, themes=ECHO_THEMES)
		variant = draw(ECHO_CATALOG.exercises["echo_first"], 1)
		panel = display.subject_panel(exam, 1, variant, Path("/tmp/s/subject.en.txt"), Path("/tmp/r"))
		console = Console(file=__import__("io").StringIO(), force_terminal=True, width=100)
		console.print(panel)
		output = console.file.getvalue()
		self.assertIn("file:///tmp/s/subject.en.txt", output)
		self.assertIn("file:///tmp/r", output)

class TestCopy(FullScreenTest):
	"""The subject and the log can be selected and copied."""

	async def start_session(self, pilot):
		await self.login_to_exams(pilot)
		await pilot.press("enter", "enter")
		await pilot.pause()

	@screen_test
	async def test_the_subject_can_be_selected_and_copied(self):
		"""Select all of the subject, Ctrl+C: it is in the clipboard; 42pal goes on."""
		app = self.exam_app()
		copied = []
		app.clipboard_commands = [["no-such-clipboard-program"]]
		app.copy_with_program = lambda text: copied.append(text)
		async with app.run_test(size=(100, 40)) as pilot:
			await self.start_session(pilot)
			app.screen.query_one("#subject").text_select_all()
			await pilot.pause()
			self.assertIn("Assignment name  : echo_first", app.screen.get_selected_text())
			await pilot.press("ctrl+c")
			await pilot.pause()
			self.assertIsInstance(app.screen, SessionScreen)
			self.assertIn("Assignment name  : echo_first", app.clipboard)
			self.assertEqual(copied, [app.clipboard])

	@screen_test
	async def test_the_hints_say_how_to_copy(self):
		app = self.exam_app()
		async with app.run_test(size=(100, 40)) as pilot:
			await self.start_session(pilot)
			hints = str(app.screen.query_one("#session-hints").render())
			self.assertIn("ctrl+c ctrl+shift+c", hints)
			self.assertIn("copy", hints)
			self.assertIn("report", hints)
			self.assertIn("r report", app.screen.query_one("#command").placeholder)

	@screen_test
	async def test_ctrl_shift_c_copies_too_and_never_leaves(self):
		"""Ctrl+Shift+C copies the selection like Ctrl+C; with nothing selected, it does nothing."""
		app = self.exam_app()
		copied = []
		app.copy_with_program = copied.append
		async with app.run_test(size=(100, 40)) as pilot:
			await self.start_session(pilot)
			await pilot.press("ctrl+shift+c")
			await pilot.pause()
			self.assertIsInstance(app.screen, SessionScreen)
			app.screen.query_one("#subject").text_select_all()
			await pilot.pause()
			await pilot.press("ctrl+shift+c")
			await pilot.pause()
			self.assertIsInstance(app.screen, SessionScreen)
			self.assertIn("Assignment name  : echo_first", app.clipboard)
			self.assertEqual(copied, [app.clipboard])

	@screen_test
	async def test_the_log_can_be_selected(self):
		app = self.exam_app()
		async with app.run_test(size=(100, 40)) as pilot:
			await self.start_session(pilot)
			await self.type(pilot, "s")
			app.screen.query_one("#log").text_select_all()
			await pilot.pause()
			self.assertRegex(app.screen.get_selected_text(), r"Level\s+1 of 4")

	@screen_test
	async def test_ctrl_c_with_nothing_selected_leaves(self):
		app = self.exam_app()
		async with app.run_test(size=(100, 40)) as pilot:
			await self.start_session(pilot)
			await pilot.press("ctrl+c")
			await pilot.pause()
		self.assertIsNone(app.return_value)

	def test_the_first_clipboard_program_found_gets_the_text(self):
		"""A program that is not there is skipped; the next one gets the text on its input."""
		import sys
		app = self.exam_app()
		target = Path(self.tmp.name) / "clipboard.txt"
		app.clipboard_commands = [["no-such-clipboard-program"],
			[sys.executable, "-c", f"import sys; open({str(target)!r}, 'w').write(sys.stdin.read())"]]
		app.copy_with_program("int\tft_x(int n);")
		self.assertEqual(target.read_text(), "int\tft_x(int n);")

class TestLogLinks(unittest.TestCase):
	"""A link in the selectable log still opens with a click."""

	@screen_test
	async def test_a_link_in_the_log_opens_with_a_click(self):
		from rich.text import Text
		from textual.app import App
		from pal42.cli.tui import SelectableLog, clickable

		class LogApp(App):
			def __init__(self):
				super().__init__()
				self.opened = []

			def compose(self):
				yield SelectableLog(id="log", wrap=False)

			def action_open_link(self, target):
				self.opened.append(target)

		app = LogApp()
		async with app.run_test(size=(80, 10)) as pilot:
			app.query_one("#log").write(clickable(Text.from_markup(
				"Trace: [link=file:///tmp/t/01.trace]~/t/01.trace[/link]")))
			await pilot.pause()
			await pilot.click("#log", offset=(10, 0))
			await pilot.pause()
		self.assertEqual(app.opened, ["/tmp/t/01.trace"])

class TestCheatScreens(FullScreenTest):
	"""cheat in the full screen: the passphrase in a card, then the menus of the pack."""

	async def start_session(self, pilot):
		await self.login_to_exams(pilot)
		await pilot.press("enter", "enter")
		await pilot.pause()

	def sealed_app(self):
		from pal42 import cheat
		from tests.test_cheat import MENU
		app = self.exam_app()
		pack = Path(self.root).parent / "cheat.pack"
		pack.write_bytes(cheat.seal(MENU, "pw", iterations=1000))
		app.shell.cheat_pack = pack
		return app

	async def wait_for(self, pilot, condition):
		for _ in range(100):
			await pilot.pause(0.02)
			if condition():
				return

	@screen_test
	async def test_the_passphrase_then_a_choice_then_back_to_the_exam(self):
		app = self.sealed_app()
		async with app.run_test(size=(100, 40)) as pilot:
			await self.start_session(pilot)
			session = app.screen
			await self.type(pilot, "cheat")
			self.assertEqual(app.screen.query_one(".card").border_title, " Cheat ")
			await self.type(pilot, "pw")
			await self.wait_for(pilot, lambda: app.screen.title == "Made-up menu")
			self.assertEqual(app.screen.title, "Made-up menu")
			await pilot.press("enter")
			await self.wait_for(pilot, lambda: app.screen is session)
			self.assertIs(app.screen, session)
			self.assertIn("hello from hello", log_text(session))
			self.assertTrue(app.shell.cheated)

	@screen_test
	async def test_a_wrong_passphrase_goes_back_to_the_exam(self):
		app = self.sealed_app()
		async with app.run_test(size=(100, 40)) as pilot:
			await self.start_session(pilot)
			session = app.screen
			await self.type(pilot, "cheat")
			await self.type(pilot, "nope")
			await self.wait_for(pilot, lambda: app.screen is session)
			self.assertIn("Wrong passphrase.", log_text(session))
			self.assertFalse(app.shell.cheated)

class TestReportScreen(FullScreenTest):
	"""report in the full screen: the file is written, and the report goes to the clipboard."""

	@screen_test
	async def test_report_writes_the_file_and_copies_it(self):
		app = self.exam_app()
		copied = []
		app.copy_to_clipboard = copied.append
		async with app.run_test(size=(100, 40)) as pilot:
			await self.login_to_exams(pilot)
			await pilot.press("enter", "enter")
			await pilot.pause()
			await self.type(pilot, "report")
			self.assertIn("Report written", log_text(app.screen))
			self.assertEqual(len(copied), 1)
			self.assertTrue(copied[0].startswith("# 42pal report"))


class TestProgressScreen(FullScreenTest):
	"""Progress in the first menu of the full screen: the weak themes, then practice on one."""

	@screen_test
	async def test_progress_then_a_weak_theme_to_practise(self):
		for passed in (False, True, False):
			self.store.add_grade({"variant": "word_pick#2", "themes": ["find_word"], "passed": passed,
				"source": "rank02"})
		app = self.exam_app(catalog=None, themes=None)
		async with app.run_test(size=(100, 40)) as pilot:
			await self.login(pilot)
			self.assertEqual(app.screen.title, "What do you want to do?")
			await pilot.press("down", "down", "down", "enter")
			await pilot.pause()
			self.assertEqual(app.screen.title, "Progress")
			self.assertIn("3 grademe · 1 OK (33%)", str(app.screen.query_one(".tagline").render()))
			await pilot.press("enter")
			for _ in range(50):
				await pilot.pause(0.02)
				if isinstance(app.screen, SessionScreen):
					break
			self.assertIsInstance(app.screen, SessionScreen)
			self.assertTrue(app.practice)
			self.assertEqual(app.shell.theme, "find_word")

def toasts(app):
	"""The text of each notification shown: run_test(notifications=True) shows them."""
	return [toast.render().plain for toast in app.screen.query(Toast)]

class TestNotifications(FullScreenTest):
	"""A notification shows its text as it is: an error of git, a path, a program's output can hold [...]."""

	@screen_test
	async def test_brackets_are_shown_not_read_as_markup(self):
		app = self.exam_app()
		async with app.run_test(size=(100, 40), notifications=True) as pilot:
			await pilot.pause()
			app.notify("The download failed: [bold] fatal: bad ref [/x]", severity="error")
			app.run_quietly(lambda: app.shell.console.print("[link] [/x] from a program", markup=False))
			await pilot.pause()
			shown = "\n".join(toasts(app))
			self.assertIn("The download failed: [bold] fatal: bad ref [/x]", shown)
			self.assertIn("[link] [/x] from a program", shown)

class TestStateFilesSaid(FullScreenTest):
	"""The state files set aside or not written are said in the full screen too, once each."""

	@unittest.skipIf(os.geteuid() == 0, "root writes even in a read-only folder")
	@screen_test
	async def test_in_the_log_of_the_session_once(self):
		app = self.exam_app()
		async with app.run_test(size=(100, 40)) as pilot:
			await self.login_to_exams(pilot)
			await pilot.press("enter", "enter")
			await pilot.pause()
			self.store.folder.chmod(0o500)
			try:
				await self.type(pilot, "status")
				await self.type(pilot, "status")
			finally:
				self.store.folder.chmod(0o700)
			text = " ".join(log_text(app.screen).split())
			self.assertEqual(text.count("session.json cannot be written"), 1)

	@screen_test
	async def test_at_the_next_menu(self):
		moved = self.store.folder / "settings.json.broken-20261202-100000"
		with mock.patch.object(settings, "moved_aside", [moved]):
			app = self.exam_app()
			async with app.run_test(size=(100, 40), notifications=True) as pilot:
				await self.login(pilot)
				self.assertEqual(app.screen.title, "What do you want to do?")
				# The path whole, cut by rich when it is wider than the console (a long TMPDIR).
				shown = " ".join(unfolded(" ".join(toasts(app))).split())
				self.assertEqual(shown.count("settings.json could not be read: it is kept as"), 1)
				self.assertIn(f"it is kept as {display.short_path(moved)},", shown)
				# A warning, like the yellow ! of the text shell.
				[toast] = [toast for toast in app.screen.query(Toast) if "settings.json" in toast.render().plain]
				self.assertTrue(toast.has_class("-warning"))

class TestExitCode(unittest.TestCase):
	"""A crash of textual gives an exit code that says so; the terminal is given back as before."""

	def setUp(self):
		self.tmp = tempfile.TemporaryDirectory()
		self.addCleanup(self.tmp.cleanup)
		self.workspace = Workspace(Path(self.tmp.name) / "42pal_exam")
		self.store = SessionStore(Path(self.tmp.name) / ".42pal")

	def app_ending_with(self, code):
		"""Pal42App as textual leaves it: run() gives nothing back after a crash, return_code says 1."""
		class Ended:
			practice = False
			update_check = None
			return_code = code
			crash = None
			def __init__(app, shell, practice=False, theme=None):
				app.shell = shell
			def run(app):
				return None
		return Ended

	def test_a_crash_gives_1_and_a_normal_end_0(self):
		for code, expected in ((1, 1), (0, 0), (None, 0)):
			with mock.patch("pal42.cli.tui.Pal42App", self.app_ending_with(code)), \
					mock.patch("pal42.cli.tui.finish_in_terminal") as finish:
				self.assertEqual(run_exam(self.workspace, self.store), expected, code)
				self.assertEqual(run_practice(self.workspace), expected, code)
			self.assertEqual(finish.call_count, 2)

	def test_the_traceback_of_a_crash_is_printed_whole_on_stderr(self):
		"""Once the terminal is given back, as it is: a long path is never cut, to be pasted in an issue."""
		crash = f"Traceback (most recent call last):\n  File \"/{'x' * 300}/tui.py\", line 1, in f\nValueError: boom\n"
		ended = self.app_ending_with(1)
		ended.crash = crash
		for run in (lambda: run_exam(self.workspace, self.store), lambda: run_practice(self.workspace)):
			stdout, stderr = io.StringIO(), io.StringIO()
			with mock.patch("pal42.cli.tui.Pal42App", ended), mock.patch("pal42.cli.tui.finish_in_terminal"), \
					contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
				self.assertEqual(run(), 1)
			self.assertEqual((stdout.getvalue(), stderr.getvalue()), ("", crash))

@contextlib.contextmanager
def without_modules(*names):
	"""Python as if the modules `names` were not installed: importing one fails, like pygments on campus."""
	saved = {name: sys.modules[name] for name in names if name in sys.modules}
	sys.modules.update(dict.fromkeys(names))
	try:
		yield
	finally:
		for name in names:
			sys.modules.pop(name, None)
		sys.modules.update(saved)

def held_at_unmount(screen_class, release):
	"""`screen_class`, whose thread is let go once the screen is taken down, before its worker is cancelled.

	The window of CI run 47121491161, made certain: at the Unmount of a
	screen its widgets are gone, and textual cancels its workers in its own
	handler, which comes after this one. The thread waiting for `release`
	ends right then, on widgets already gone; the screen waits for its
	workers to end (10 seconds at most). That moment comes with a screen
	dismissed, or with the end of run_test; never with app.exit() (Ctrl+Q),
	after which textual cancels every worker before it takes the screens down.
	"""
	class HeldAtUnmount(screen_class):
		async def on_unmount(self):
			release.set()
			for worker in [worker for worker in self.app.workers if worker.node is self]:
				await asyncio.wait_for(worker.wait(), 10)
	return HeldAtUnmount

async def wait_set(pilot, event, what):
	"""Wait until the threading.Event `event` is set (10 seconds at most)."""
	for _ in range(200):
		await pilot.pause(0.05)
		if event.is_set():
			return
	raise AssertionError(f"{what} never started")

async def wait_left(app):
	"""Wait until `app` has left (10 seconds at most)."""
	for _ in range(200):
		if not app.is_running:
			return
		await asyncio.sleep(0.05)
	raise AssertionError("the app never left")

class TestACrash(FullScreenTest):
	"""An error nobody expected leaves the full screen with a plain traceback and code 1, never frozen.

	textual's own traceback needs pygments, not vendored on purpose (vendor/README.md): its crash
	handler failed in turn, and nothing answered any more (typing / in the folder of a tester).
	"""

	@screen_test
	async def test_an_error_leaves_with_its_traceback_and_1(self):
		app = self.exam_app()

		long_path = f"/lost+found/{'x' * 200}/Makefile"

		def crash():
			raise PermissionError(13, "Permission denied", long_path)

		left = []

		async def run():
			async with app.run_test() as pilot:
				await pilot.pause()
				# In a handler of the screen, like the folder typed in FolderScreen.
				app.screen.call_later(crash)
				# The app leaves by itself: frozen, it would run until the timeout.
				while app.is_running:
					await asyncio.sleep(0.05)
				left.append(True)

		stderr = io.StringIO()
		with without_modules("pygments", "rich.traceback"), contextlib.redirect_stderr(stderr), \
				self.assertRaises(PermissionError):
			await asyncio.wait_for(run(), 20)
		self.assertTrue(left, "frozen: the app never left")
		self.assertEqual(app.return_code, 1)
		# Kept whole for run_exam and run_practice, which print it once the terminal is given back: textual prints
		# nothing (its console would cut the long lines).
		self.assertIn("Traceback (most recent call last)", app.crash)
		self.assertIn("in crash", app.crash)
		self.assertIn(f"\nPermissionError: [Errno 13] Permission denied: '{long_path}'\n", app.crash)
		self.assertEqual(stderr.getvalue(), "")

	async def crash_in_worker(self, app, start=None):
		"""Run `app` until it leaves by itself (20 seconds at most); start() is called once it runs."""
		left = []

		async def run():
			async with app.run_test() as pilot:
				await pilot.pause()
				if start:
					start()
				while app.is_running:
					await asyncio.sleep(0.05)
				left.append(True)

		stderr = io.StringIO()
		with without_modules("pygments", "rich.traceback"), contextlib.redirect_stderr(stderr), \
				self.assertRaises(PermissionError):
			await asyncio.wait_for(run(), 20)
		self.assertTrue(left, "frozen: the worker died in silence, the app never left")
		self.assertEqual(app.return_code, 1)
		self.assertIn("Traceback (most recent call last)", app.crash)
		self.assertIn("\nPermissionError: [Errno 13] Permission denied: '/lost+found'\n", app.crash)
		self.assertEqual(stderr.getvalue(), "")

	@screen_test
	async def test_an_error_in_a_thread_worker_leaves_with_its_traceback_and_1(self):
		app = self.exam_app()

		def iter_projects(tester, root=None, stop=None):
			raise PermissionError(13, "Permission denied", "/lost+found")
			yield

		# The search for the folders of a project runs in a thread.
		with mock.patch.object(testers_core, "iter_projects", iter_projects):
			await self.crash_in_worker(app, lambda: app.push_screen(
				FolderScreen(testers_core.TESTERS[0], root=Path(self.tmp.name))))
		self.assertIn("in iter_projects", app.crash)

	@screen_test
	async def test_an_error_in_the_thread_of_a_tester_leaves_with_its_traceback_and_1(self):
		"""Its screen still there: an error is no screen going away (crash_if_alive)."""
		app = self.exam_app()

		def tester_run(tester, project, on_progress):
			raise PermissionError(13, "Permission denied", "/lost+found")

		await self.crash_in_worker(app, lambda: app.push_screen(
			TesterScreen(testers_core.TESTERS[0], Path(self.tmp.name), tester_run)))
		self.assertIn("in tester_run", app.crash)

	@screen_test
	async def test_an_error_in_an_async_worker_leaves_with_its_traceback_and_1(self):
		app = self.exam_app()

		def login_screen(user):
			raise PermissionError(13, "Permission denied", "/lost+found")

		# exam_flow, an async worker, shows the login screen first.
		with mock.patch("pal42.cli.tui.LoginScreen", login_screen):
			await self.crash_in_worker(app)
		self.assertIn("in exam_flow", app.crash)
		self.assertIn("in login_screen", app.crash)

	@screen_test
	async def test_of_two_errors_the_traceback_kept_is_the_first(self):
		app = self.exam_app()

		def two_errors():
			for error in (PermissionError(13, "Permission denied", "/lost+found"), ValueError("second")):
				try:
					raise error
				except Exception as raised:
					app._handle_exception(raised)

		# textual raises the first one again: the traceback printed must be that one.
		await self.crash_in_worker(app, two_errors)
		self.assertNotIn("ValueError", app.crash)

class TestStoppedInAThread(unittest.TestCase):
	"""Stopped (42pal leaving: Ctrl+Q or SIGTERM mid-grademe) ends a thread worker in silence (crashes_app)."""

	def test_a_thread_method_that_gets_stopped_returns_none(self):
		"""No crash to show: neither the app nor the worker is even looked at (this screen has none)."""
		class Screen:
			@crashes_app
			def grade(self):
				raise base.Stopped

		self.assertIsNone(Screen().grade())

class TestAScreenGoneBeforeItsThread(FullScreenTest):
	"""A thread that ends once its screen is taken down fails on widgets already gone: no crash (crash_if_alive)."""

	@screen_test
	async def test_a_grading_that_ends_once_the_test_leaves_is_no_crash(self):
		"""What the grading printed finds no widgets: its spinner was hidden before (else: TestLeavingDuringAGrading)."""
		started, release = threading.Event(), threading.Event()
		self.addCleanup(release.set)

		class Grading(SessionScreen):
			def capture(self, command):
				if command != "grademe":
					return super().capture(command)
				with self.shell.spinner("Grading…"):
					pass
				started.set()
				release.wait(10)
				return False, "graded"

		app = self.exam_app()
		with mock.patch("pal42.cli.tui.SessionScreen", held_at_unmount(Grading, release)):
			async with app.run_test(size=(100, 40)) as pilot:
				await self.login_to_exams(pilot)
				await pilot.press("enter", "enter")
				await pilot.pause()
				screen = app.screen
				self.assertIsInstance(screen, Grading)
				await self.type(pilot, "grademe")
				await wait_set(pilot, started, "the grading")
		# finish_command began, then found no widgets.
		self.assertFalse(screen.busy)
		self.assertNotEqual(app.return_code, 1)
		self.assertIsNone(app.crash)

# The echo of a student whose first run writes its number and the one of its child in PIDS, then both sleep 30 s.
SLEEPING_ECHO = r"""#include <stdio.h>
#include <unistd.h>

int	main(int ac, char **av)
{
	FILE	*pids;
	pid_t	child;
	int		n;

	if (access("PIDS", F_OK) != 0)
	{
		child = fork();
		if (child == 0)
		{
			sleep(30);
			return (0);
		}
		pids = fopen("PIDS.tmp", "w");
		if (pids)
		{
			fprintf(pids, "%d %d\n", (int)getpid(), (int)child);
			fclose(pids);
			rename("PIDS.tmp", "PIDS");
		}
		sleep(30);
	}
	if (ac == 2)
	{
		n = 0;
		while (av[1][n])
			n++;
		write(1, av[1], n);
	}
	write(1, "\n", 1);
	return (0);
}
"""
# The echo exercise, with the functions SLEEPING_ECHO calls allowed.
SLEEPING_CATALOG = Catalog({"echo_first": replace(ECHO.exercise, allowed_functions=(
	"write", "access", "fork", "sleep", "fopen", "fprintf", "fclose", "rename", "getpid"))}, [])

def gone_within(pid, seconds=1):
	"""True once the process `pid` has ended (`seconds` at most): a killed child is reaped by someone else."""
	deadline = time.monotonic() + seconds
	while alive(pid):
		if time.monotonic() > deadline:
			return False
		time.sleep(0.02)
	return True

def kill_if_alive(pid):
	"""Kill the process `pid` if it still runs: what a failed test leaves."""
	try:
		os.kill(pid, signal.SIGKILL)
	except (ProcessLookupError, PermissionError):
		pass

class TestLeavingDuringAGrading(FullScreenTest):
	"""Ctrl+Q while grading stops the grading at once: it does not count, as Ctrl-C in the text shell.

	The program of the student is killed with all it started, and 42pal does
	not wait for the end of the grading. session.json, grades.json and the
	history keep what they had before the grademe; nothing in traces/.
	"""

	async def start_session(self, pilot):
		await self.login_to_exams(pilot)
		await pilot.press("enter", "enter")
		await pilot.pause()

	def when_graded(self, shell):
		"""A threading.Event set once the grading of `shell` ends, whatever its end."""
		graded = threading.Event()
		grade_and_show = shell._grade_and_show

		def grade_and_show_once(*args):
			try:
				return grade_and_show(*args)
			finally:
				graded.set()

		shell._grade_and_show = grade_and_show_once
		return graded

	def state_files(self):
		"""The files of ~/.42pal (session.json, grades.json, history.json...) and their bytes."""
		folder = self.store.folder
		return {path.name: path.read_bytes() for path in folder.iterdir()} if folder.is_dir() else {}

	def assertNothingCounted(self, app, before, level):
		shell = app.shell
		self.assertEqual((shell.attempts, shell.failures, shell.level), (0, 0, level))
		self.assertIsNone(shell.next_grademe_at)
		self.assertEqual(self.state_files(), before)
		self.assertEqual(list(shell.workspace.traces.glob("*")), [])
		self.assertEqual(app.return_code, 0)
		self.assertIsNone(app.crash)

	@screen_test
	async def test_ctrl_q_kills_the_program_of_the_student_and_counts_nothing(self):
		"""Its program sleeps 30 s, with a child: 42pal is done within 2 s, both are killed, nothing is kept."""
		pids = Path(self.tmp.name) / "pids"
		app = self.exam_app(catalog=SLEEPING_CATALOG)
		shell = app.shell
		graded = self.when_graded(shell)
		async with app.run_test(size=(100, 40)) as pilot:
			await self.start_session(pilot)
			(self.root / "rendu" / shell.variant.name / "echo_first.c").write_text(
				SLEEPING_ECHO.replace("PIDS", str(pids)), encoding="utf-8")
			before, level = self.state_files(), shell.level
			await self.type(pilot, "grademe")
			for _ in range(400):
				if pids.exists():
					break
				await pilot.pause(0.05)
			self.assertTrue(pids.exists(), "the program of the student never started")
			program, child = map(int, pids.read_text(encoding="utf-8").split())
			self.addCleanup(kill_if_alive, program)
			self.addCleanup(kill_if_alive, child)
			await pilot.press("ctrl+q")
			await wait_left(app)
		# The screens are taken down (here, at the end of run_test): the grading ends at once.
		self.assertTrue(await asyncio.to_thread(graded.wait, 2), "42pal waited for the program of the student")
		self.assertTrue(gone_within(program), f"the program {program} still runs")
		self.assertTrue(gone_within(child), f"its child {child} still runs")
		self.assertNothingCounted(app, before, level)

	async def leave_during(self, grade, started, release, screens_there=False):
		"""grademe with `grade` in place of the real one, Ctrl+Q once `started`; return what assertNothingCounted needs.

		`release` lets the grading end once the screens are taken down, or
		with screens_there before: the moment right after Ctrl+Q, the app
		leaving, its screens still there with their widgets.
		"""
		app = self.exam_app()
		shell = app.shell
		graded = self.when_graded(shell)
		async with app.run_test(size=(100, 40)) as pilot:
			await self.start_session(pilot)
			(self.root / "rendu" / shell.variant.name / "echo_first.c").write_text(ECHO_OK, encoding="utf-8")
			before, level, screen = self.state_files(), shell.level, app.screen
			with mock.patch("pal42.cli.shell.grade", grade):
				await self.type(pilot, "grademe")
				await wait_set(pilot, started, "the grading")
				await pilot.press("ctrl+q")
				await wait_left(app)
				if screens_there:
					release.set()
					self.assertTrue(await asyncio.to_thread(graded.wait, 10), "the grading never ended")
					self.assertIsNotNone(screen.query_one("#activity"))
		release.set()
		self.assertTrue(await asyncio.to_thread(graded.wait, 10), "the grading never ended")
		return app, before, level

	@screen_test
	async def test_a_grading_between_two_tests_stops_at_the_next_one(self):
		"""Its programs all ran before Ctrl+Q: the next step of the spinner stops it, its OK never counts."""
		started, release = threading.Event(), threading.Event()
		self.addCleanup(release.set)

		def grade(variant, rendu, runner, progress):
			result = real_grade(variant, rendu, runner)
			started.set()
			release.wait(10)
			progress(4, 4)
			return result

		self.assertNothingCounted(*await self.leave_during(grade, started, release))

	def ends_after_release(self, started, release):
		"""A grade() whose programs all run first, then which ends once `release` is set."""
		def grade(variant, rendu, runner, progress):
			result = real_grade(variant, rendu, runner)
			started.set()
			release.wait(10)
			return result
		return grade

	@screen_test
	async def test_a_grading_that_ends_once_42pal_leaves_does_not_count(self):
		"""Its end comes after Ctrl+Q: the spinner hidden at its end stops it, its OK never counts."""
		started, release = threading.Event(), threading.Event()
		self.addCleanup(release.set)
		self.assertNothingCounted(*await self.leave_during(self.ends_after_release(started, release), started, release))

	@screen_test
	async def test_a_grading_that_ends_before_the_screens_go_does_not_count(self):
		"""Right after Ctrl+Q the spinner could still show: the app leaving is enough to stop the grading."""
		started, release = threading.Event(), threading.Event()
		self.addCleanup(release.set)
		self.assertNothingCounted(*await self.leave_during(self.ends_after_release(started, release), started, release,
			screens_there=True))

class TestTheSpinnerOfAGrading(FullScreenTest):
	"""The spinner only shows how a grading goes: with its screen there, its error is a bug of 42pal."""

	async def start_session(self, pilot):
		await self.login_to_exams(pilot)
		await pilot.press("enter", "enter")
		await pilot.pause()

	@screen_test
	async def test_an_error_of_the_spinner_while_its_screen_is_there_is_an_internal_error(self):
		"""Not hidden: with its screen there, a spinner that fails is a bug of 42pal, kept in traces/."""
		show_activity = SessionScreen.show_activity

		def broken(screen, text):
			if text is not None:
				raise RuntimeError("a bug of the spinner")
			show_activity(screen, text)

		app = self.exam_app()
		async with app.run_test(size=(100, 40)) as pilot:
			await self.start_session(pilot)
			with mock.patch.object(SessionScreen, "show_activity", broken):
				await self.type(pilot, "grademe")
				await self.wait_grading(pilot, app.screen)
			self.assertTrue(app.is_running)
			self.assertIn("Internal error of 42pal", log_text(app.screen))
		traces = list(app.shell.workspace.traces.glob("internal_error_*"))
		self.assertEqual(len(traces), 1)
		self.assertIn("RuntimeError: a bug of the spinner", traces[0].read_text(encoding="utf-8"))
