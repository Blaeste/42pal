"""Testers in the first menu: a tester downloaded when the student agrees, the folder asked, the results shown.

The tester is the fake one of tests/test_testers.py, cloned from a git
repository in a temporary folder: no network.
"""

import asyncio
import io
import json
import os
import re
import tempfile
import threading
import unittest
from dataclasses import replace
from pathlib import Path
from random import Random
from unittest import mock

import pal42.cli  # noqa: F401  (puts vendor/ in Python's path)
from pal42 import i18n, testers
from pal42.cli.shell import TESTERS as TESTERS_CHOICE, Shell, suggest_folder
from pal42.cli.tui import FolderScreen, MenuScreen, TesterScreen
from pal42.cli.workspace import Workspace
from pal42.runners import base
from rich.console import Console
from tests.test_cli import ECHO_CATALOG, ECHO_THEMES, FakeClock, Script
from tests.test_testers import LINGERING, DefaultState, fake_tester, locked_folder, new_tag, results
from tests.test_tui import (
	FullScreenTest, gone_within, held_at_unmount, kill_if_alive, log_text, screen_test, toasts, wait_left, wait_set,
)

# Never the real ~/.42pal: a test that forgets its settings_file or its testers root fails loudly (tests/test_testers.py).
DEFAULT_STATE = DefaultState()

def setUpModule():
	DEFAULT_STATE.start()

def tearDownModule():
	DEFAULT_STATE.stop()

# The first menu with the catalog of the tests: 1 the students, 2 Practice,
# 3 Testers, 4 Settings, 5 Quit. The menu of the testers: 1 libfterator, 2 Back.
TESTERS, QUIT = "3", "5"
LIBFTERATOR, BACK = "1", "2"
# The menu after the results: 1 Run again, 2 Another folder, 3 Back.
AGAIN, ANOTHER, DONE = "1", "2", "3"

class TestersTestCase(unittest.TestCase):

	def setUp(self):
		folder = tempfile.TemporaryDirectory()
		self.addCleanup(folder.cleanup)
		self.folder = Path(folder.name)
		self.tester, self.repo = fake_tester(self.folder)
		self.testers_root = self.folder / "testers"
		self.settings = self.folder / "settings.json"
		self.project = self.folder / "libft"
		self.project.mkdir()
		(self.project / "libft.h").write_text("")
		(self.project / "result.json").write_text(json.dumps(results()))

	def configure(self, shell, tester=None):
		"""The testers of the test, kept in its folder; the settings too; the projects looked for in it."""
		shell.settings_file = self.settings
		shell.testers_root = self.testers_root
		shell.tester_list = (tester or self.tester,)
		shell.testers_environ = {"PATH": os.environ["PATH"]}
		shell.projects_root = self.folder

class TestTheTextMenus(TestersTestCase):

	def run_shell(self, *answers, tester=None):
		console = Console(file=io.StringIO(), width=100, color_system=None)
		self.script = Script(*answers)
		shell = Shell(console, self.script.ask, self.script.ask_password, Workspace(self.folder / "exam"),
			rng=Random(1), clock=FakeClock(), sleep=lambda seconds: None, catalog=ECHO_CATALOG, themes=ECHO_THEMES)
		self.configure(shell, tester)
		shell.run()
		return console.file.getvalue()

	def asked(self, words):
		return any(words in prompt for prompt in self.script.prompts)

	def test_testers_in_the_first_menu_then_back(self):
		text = self.run_shell("", "pw", TESTERS, BACK, QUIT)
		self.assertIn("3. Testers", text)
		self.assertIn("test your projects", text)
		self.assertIn("1. libfterator", text)
		self.assertEqual(text.count("What do you want to do?"), 2)
		self.assertIn("Goodbye!", text)

	def test_a_tester_this_system_cannot_run_is_offered_but_says_so(self):
		"""The menus stay the same on every system: macOS has no ld --wrap for libfterator."""
		with mock.patch.object(testers, "available", lambda tester: False):
			text = self.run_shell("", "pw", TESTERS, LIBFTERATOR, BACK, QUIT)
		self.assertIn("3. Testers", text)
		self.assertIn("(Linux only)", text)
		self.assertIn("libfterator runs on Linux only.", text)
		self.assertFalse(self.testers_root.exists())

	def test_the_download_refused(self):
		text = self.run_shell("", "pw", TESTERS, LIBFTERATOR, "n", BACK, QUIT)
		self.assertTrue(self.asked("Download it now? (y/n)"))
		self.assertIn(self.tester.tag, text)
		self.assertEqual(testers.state(self.tester, self.testers_root), testers.MISSING)

	def test_downloaded_then_run_on_the_folder_given(self):
		text = self.run_shell("", "pw", TESTERS, LIBFTERATOR, "y", str(self.project), DONE, BACK, QUIT)
		self.assertEqual(testers.state(self.tester, self.testers_root), testers.READY)
		self.assertIn("Where is your libft?", text)
		self.assertIn("The subject 1/2", text)
		self.assertIn("No useless relink", text)
		self.assertIn("a second make rebuilds files", text)
		self.assertIn("The functions 3/4", text)
		self.assertIn("ft_strlcat", text)
		self.assertIn("dst_not_terminated", text)
		self.assertIn("read 1 byte(s) past the end", text)
		self.assertIn("Undefined cases, not counted", text)
		self.assertIn("✗ KO  subject 1/2 · tests 3/4", text)
		self.assertIn("Full log:", text)
		self.assertEqual(testers.last_project(self.tester, self.settings), str(self.project))

	def test_the_folder_of_the_last_time_is_offered(self):
		testers.install(self.tester, self.testers_root, environ={})
		testers.remember_project(self.tester, str(self.project), self.settings)
		text = self.run_shell("", "pw", TESTERS, LIBFTERATOR, "", DONE, BACK, QUIT)
		self.assertIn("✗ KO", text)

	def test_a_folder_that_does_not_exist_is_asked_again(self):
		testers.install(self.tester, self.testers_root, environ={})
		text = self.run_shell("", "pw", TESTERS, LIBFTERATOR, str(self.folder / "nothing"), str(self.project), DONE,
			BACK, QUIT)
		self.assertIn("No folder here", text)
		self.assertIn("✗ KO", text)

	def test_a_folder_that_cannot_be_read_nor_a_strange_path_is_never_an_error(self):
		"""ls, cd, test, a path: a folder that cannot be read, a NUL, ~ of nobody, a loop of links are no folder."""
		locked = locked_folder(self, self.folder)
		# Its names are read, but not what they are: listed with no folder.
		listed = locked_folder(self, self.folder, "listed", 0o444, ["inside"])
		(self.folder / "loop").symlink_to("loop")
		testers.install(self.tester, self.testers_root, environ={})
		testers.remember_project(self.tester, str(locked / "libft"), self.settings)
		text = self.run_shell("", "pw", TESTERS, LIBFTERATOR, f"ls {self.folder}", f"cd {locked}/x",
			f"test {locked}/x", f"{locked}/x", "cd ~no-such-user-42pal", f"cd {self.folder}/a\0b",
			f"ls {self.folder}/a\0b", f"{self.folder}/loop", "cd ~a\0b", "~\0", f"ls {listed}",
			str(self.project), DONE, BACK, QUIT)
		self.assertIn("  locked/", text)
		self.assertNotIn("last tested", text)
		self.assertEqual(text.count("No folder here"), 9, text)
		self.assertIn("(no folder)", text)
		self.assertNotIn("inside/", text)
		self.assertIn("✗ KO", text)

	def test_back_goes_back_to_the_testers(self):
		testers.install(self.tester, self.testers_root, environ={})
		text = self.run_shell("", "pw", TESTERS, LIBFTERATOR, "back", BACK, QUIT)
		self.assertEqual(text.count("1. libfterator"), 2)
		self.assertNotIn("✗ KO", text)

	def test_the_projects_found_by_their_number(self):
		testers.install(self.tester, self.testers_root, environ={})
		text = self.run_shell("", "pw", TESTERS, LIBFTERATOR, "1", DONE, BACK, QUIT)
		self.assertIn("Where is your libft?", text)
		self.assertIn("1. " + str(self.project), text)
		self.assertIn("✗ KO", text)

	def test_cd_ls_then_test(self):
		testers.install(self.tester, self.testers_root, environ={})
		(self.folder / "plain").mkdir()
		text = self.run_shell("", "pw", TESTERS, LIBFTERATOR, f"cd {self.folder}", "ls", "cd libft", "ls", "test",
			DONE, BACK, QUIT)
		self.assertIn("★ libft/", text)
		self.assertIn("plain/", text)
		self.assertIn("✓ a libft here", text)
		self.assertTrue(self.asked(f"{self.project} $"))
		self.assertIn("✗ KO", text)

	def test_cd_up_and_test_a_folder_named(self):
		testers.install(self.tester, self.testers_root, environ={})
		text = self.run_shell("", "pw", TESTERS, LIBFTERATOR, f"cd {self.project}", "cd ..", "test libft",
			DONE, BACK, QUIT)
		self.assertTrue(self.asked(f"{self.folder} $"))
		self.assertIn("✗ KO", text)

	def test_enter_alone_tests_the_folder_of_the_project_you_are_in(self):
		testers.install(self.tester, self.testers_root, environ={})
		text = self.run_shell("", "pw", TESTERS, LIBFTERATOR, f"cd {self.project}", "", DONE, BACK, QUIT)
		self.assertIn("✗ KO", text)

	def test_it_starts_in_the_home_folder_with_no_folder_tested_yet(self):
		testers.install(self.tester, self.testers_root, environ={})
		with mock.patch("pal42.cli.shell.Path.home", return_value=self.folder):
			text = self.run_shell("", "pw", TESTERS, LIBFTERATOR, "ls", "back", BACK, QUIT)
		self.assertTrue(self.asked("~ $"))
		self.assertIn("★ libft/", text)

	def test_a_number_not_in_the_list(self):
		testers.install(self.tester, self.testers_root, environ={})
		text = self.run_shell("", "pw", TESTERS, LIBFTERATOR, "7", "back", BACK, QUIT)
		self.assertIn("No folder number 7", text)

	def test_a_run_that_stops_says_the_tests_it_planned(self):
		"""The plain shell streams: 3 passed out of the 4 counted and the 2 that never ran."""
		(self.project / "result.json").write_text(json.dumps(results(stream_plans=[7], error={
			"title": "The tests stopped before the end: 5 result(s) for 7 test(s).", "detail": ""})))
		text = self.run_shell("", "pw", TESTERS, LIBFTERATOR, "y", str(self.project), DONE, BACK, QUIT)
		self.assertIn("✗ The tests stopped before the end: 5 result(s) for 7 test(s).", text)
		self.assertIn("The functions 3/6", text)
		self.assertIn("✗ KO  subject 1/2 · tests 3/6", text)

	def test_a_run_that_stops_says_the_tests_that_count(self):
		"""The plan says 5 of its 7 tests count: 3 passed out of the 4 counted and the 1 that counts and never ran."""
		(self.project / "result.json").write_text(json.dumps(results(stream_plans=[{"tests": 7, "counted": 5}], error={
			"title": "The tests stopped before the end: 5 result(s) for 7 test(s).", "detail": ""})))
		text = self.run_shell("", "pw", TESTERS, LIBFTERATOR, "y", str(self.project), DONE, BACK, QUIT)
		self.assertIn("The functions 3/5", text)
		self.assertIn("✗ KO  subject 1/2 · tests 3/5", text)

	def test_mistakes_are_said(self):
		testers.install(self.tester, self.testers_root, environ={})
		text = self.run_shell("", "pw", TESTERS, LIBFTERATOR, "cd nowhere", "dance", "help", "back", BACK, QUIT)
		self.assertIn("No folder here", text)
		self.assertIn("Unknown command: dance", text)
		self.assertIn("ls", text)
		self.assertNotIn("✗ KO", text)

	def test_run_again_then_another_folder(self):
		other = self.folder / "other"
		other.mkdir()
		(other / "result.json").write_text(json.dumps(results(conformity=[], tests=results()["tests"][:3])))
		text = self.run_shell("", "pw", TESTERS, LIBFTERATOR, "y", str(self.project), AGAIN, ANOTHER, str(other),
			DONE, BACK, QUIT)
		self.assertEqual(text.count("✗ KO"), 2)
		self.assertIn("✓ OK  tests 3/3", text)
		self.assertEqual(testers.last_project(self.tester, self.settings), str(other))

	def test_a_download_that_fails(self):
		text = self.run_shell("", "pw", TESTERS, LIBFTERATOR, "y", BACK, QUIT,
			tester=replace(self.tester, tag="v0.0.0"))
		self.assertIn("The download failed", text)
		self.assertEqual(text.count("1. libfterator"), 2)

	def test_the_note_of_an_install_is_shown_as_it_is(self):
		"""install() can succeed with a note (the student's changes kept aside): said after the ready line."""
		ready = f"libfterator is ready ({self.tester.tag})."
		for note, last_lines in (("note [x] and [/y]", [ready, "note [x] and [/y]"]), ("", [ready])):
			console = Console(file=io.StringIO(), width=100, color_system=None)
			shell = Shell(console, Script("y").ask, None, Workspace(self.folder / "exam"),
				catalog=ECHO_CATALOG, themes=ECHO_THEMES)
			self.configure(shell)
			with mock.patch.object(testers, "install", lambda *args: (True, note)):
				self.assertTrue(shell._tester_ready(self.tester))
			lines = console.file.getvalue().splitlines()
			self.assertEqual(lines[-len(last_lines):], last_lines, note)

	def test_a_new_version_offered_and_refused_runs_the_one_installed(self):
		testers.install(self.tester, self.testers_root, environ={})
		newer = replace(self.tester, tag="v9.9.10", commit=new_tag(self.repo, "v9.9.10"))
		text = self.run_shell("", "pw", TESTERS, LIBFTERATOR, "n", str(self.project), DONE, BACK, QUIT, tester=newer)
		self.assertTrue(self.asked("Update it now? (y/n)"))
		self.assertEqual(testers.state(newer, self.testers_root), testers.OUTDATED)
		self.assertIn("✗ KO", text)

	def test_a_new_version_accepted(self):
		testers.install(self.tester, self.testers_root, environ={})
		newer = replace(self.tester, tag="v9.9.10", commit=new_tag(self.repo, "v9.9.10"))
		self.run_shell("", "pw", TESTERS, LIBFTERATOR, "y", str(self.project), DONE, BACK, QUIT, tester=newer)
		self.assertEqual(testers.state(newer, self.testers_root), testers.READY)

	def test_the_tester_speaks_the_language_of_42pal(self):
		testers.install(self.tester, self.testers_root, environ={})
		languages = []
		real_run = testers.run

		def run(tester, project, lang, root, on_progress=None):
			languages.append(lang)
			return real_run(tester, project, lang, root, on_progress=on_progress)

		self.addCleanup(i18n.set_language, "en")
		i18n.set_language("fr")
		with mock.patch.object(testers, "run", run):
			text = self.run_shell("", "pw", TESTERS, LIBFTERATOR, str(self.project), DONE, BACK, QUIT)
		self.assertEqual(languages, ["fr"])
		self.assertIn("Testeurs", text)

class TestTheScreens(FullScreenTest, TestersTestCase):

	def setUp(self):
		FullScreenTest.setUp(self)
		TestersTestCase.setUp(self)

	def app(self, tester=None):
		app = self.exam_app()
		self.configure(app.shell, tester)
		app.settings_file = self.settings
		return app

	async def to_testers(self, pilot):
		"""Log in, then Testers in the first menu."""
		await self.login(pilot)
		values = [item[0] for item in pilot.app.screen.items]
		await pilot.press(*["down"] * values.index(TESTERS_CHOICE), "enter")
		await pilot.pause()
		self.assertEqual(pilot.app.screen.title, "Testers")

	async def wait_for(self, pilot, kind):
		"""Wait until the screen is a `kind` (10 seconds at most)."""
		for _ in range(200):
			await pilot.pause(0.05)
			if isinstance(pilot.app.screen, kind):
				return pilot.app.screen
		self.fail(f"no {kind.__name__}: {pilot.app.screen!r}")

	async def wait_report(self, pilot, screen):
		for _ in range(200):
			await pilot.pause(0.05)
			if not screen.busy:
				return log_text(screen)
		self.fail("the tester never ended")

	async def give_folder(self, pilot, path):
		screen = await self.wait_for(pilot, FolderScreen)
		screen.query_one("#folder").value = str(path)
		await pilot.press("enter")
		await pilot.pause()

	@screen_test
	async def test_testers_comes_before_settings_in_the_first_menu(self):
		async with self.app().run_test(size=(100, 40)) as pilot:
			await self.login(pilot)
			titles = [item[1] for item in pilot.app.screen.items]
			self.assertEqual(titles[-3:], ["Practice", "Testers", "Settings"])

	@screen_test
	async def test_downloaded_then_the_folder_then_the_results(self):
		app = self.app()
		async with app.run_test(size=(100, 40)) as pilot:
			await self.to_testers(pilot)
			await pilot.press("enter")
			await pilot.pause()
			self.assertEqual(app.screen.title, "Download libfterator?")
			await pilot.press("enter")
			await self.give_folder(pilot, self.project)
			screen = await self.wait_for(pilot, TesterScreen)
			text = await self.wait_report(pilot, screen)
			self.assertIn("No useless relink", text)
			self.assertIn("ft_strlcat", text)
			self.assertIn("read 1 byte(s) past the end", text)
			self.assertIn("✗ KO  subject 1/2 · tests 3/4", text)
			# The verdict in the header too: the log opens at its top.
			self.assertIn("✗ KO  subject 1/2 · tests 3/4", str(screen.query_one("#header").render()))
			self.assertEqual(testers.state(self.tester, self.testers_root), testers.READY)
			self.assertEqual(testers.last_project(self.tester, self.settings), str(self.project))
			# Another folder: the one of the last time comes first in the list.
			await pilot.press("f")
			folder = await self.wait_for(pilot, FolderScreen)
			self.assertEqual(folder.entry_labels()[0][1], self.project)
			await pilot.press("escape")
			await pilot.pause()
			self.assertEqual(app.screen.title, "Testers")
			await pilot.press("escape")
			await pilot.pause()
			self.assertEqual(app.screen.title, "What do you want to do?")

	@screen_test
	async def test_run_again(self):
		testers.install(self.tester, self.testers_root, environ={})
		app = self.app()
		async with app.run_test(size=(100, 40)) as pilot:
			await self.to_testers(pilot)
			await pilot.press("enter")
			await self.give_folder(pilot, self.project)
			screen = await self.wait_for(pilot, TesterScreen)
			await self.wait_report(pilot, screen)
			(self.project / "result.json").write_text(json.dumps(results(conformity=[], tests=results()["tests"][:3])))
			await pilot.press("r")
			text = await self.wait_report(pilot, screen)
			self.assertIn("✓ OK  tests 3/3", text)
			self.assertNotIn("✗ KO", text)

	@screen_test
	async def test_a_folder_that_does_not_exist_stays_on_the_folder(self):
		testers.install(self.tester, self.testers_root, environ={})
		app = self.app()
		async with app.run_test(size=(100, 40)) as pilot:
			await self.to_testers(pilot)
			await pilot.press("enter")
			await self.give_folder(pilot, self.folder / "nothing")
			self.assertIsInstance(app.screen, FolderScreen)
			self.assertIn("No folder here", str(app.screen.query_one("#folder-status").render()))

	@screen_test
	async def test_the_note_of_an_install_is_a_notification(self):
		for note in ("note [x] and [/y]", ""):
			app = self.app()
			with mock.patch.object(testers, "install", lambda *args: (True, note)):
				async with app.run_test(size=(100, 40), notifications=True) as pilot:
					await self.to_testers(pilot)
					await pilot.press("enter")
					await pilot.pause()
					await pilot.press("enter")
					await self.wait_for(pilot, FolderScreen)
					await pilot.pause()
					shown = toasts(app)
			self.assertIn(f"libfterator is ready ({self.tester.tag}).", shown)
			self.assertEqual(note in shown, bool(note))
			self.assertEqual(len(shown), 3 if note else 2, shown)

	@screen_test
	async def test_the_download_refused(self):
		app = self.app()
		async with app.run_test(size=(100, 40)) as pilot:
			await self.to_testers(pilot)
			await pilot.press("enter")
			await pilot.pause()
			await pilot.press("escape")
			await pilot.pause()
			self.assertEqual(app.screen.title, "Testers")
			self.assertEqual(testers.state(self.tester, self.testers_root), testers.MISSING)

	@screen_test
	async def test_a_download_that_fails_comes_back_to_the_testers(self):
		app = self.app(tester=replace(self.tester, tag="v0.0.0"))
		async with app.run_test(size=(100, 40)) as pilot:
			await self.to_testers(pilot)
			await pilot.press("enter")
			await pilot.pause()
			await pilot.press("enter")
			screen = await self.wait_for(pilot, MenuScreen)
			for _ in range(100):
				await pilot.pause(0.05)
				if app.screen.title == "Testers":
					break
			self.assertEqual(app.screen.title, "Testers")

	@screen_test
	async def test_a_tester_this_system_cannot_run(self):
		app = self.app()
		with mock.patch.object(testers, "available", lambda tester: False):
			async with app.run_test(size=(100, 40)) as pilot:
				await self.to_testers(pilot)
				self.assertEqual(app.screen.items[0][2], "Linux only")
				await pilot.press("enter")
				await pilot.pause()
				self.assertEqual(app.screen.title, "Testers")
		self.assertFalse(self.testers_root.exists())

class TestTheFolderScreen(FullScreenTest, TestersTestCase):
	"""The folder: those found first, as they are found; then typed, with the folders below it, live."""

	def setUp(self):
		FullScreenTest.setUp(self)
		TestersTestCase.setUp(self)
		(self.project / "libft.h").write_text("")
		(self.folder / "plain").mkdir()

	async def open_screen(self, pilot, default=None, last=None):
		await self.login(pilot)
		screen = FolderScreen(self.tester, default, root=self.folder, last=last)
		self.chosen = []
		pilot.app.push_screen(screen, self.chosen.append)
		await pilot.pause()
		return screen

	def entries(self, screen):
		return [label for label, _ in screen.entry_labels()]

	async def wait_entries(self, pilot, screen, label):
		for _ in range(100):
			await pilot.pause(0.05)
			if any(label in entry for entry in self.entries(screen)):
				return
		self.fail(f"{label} never shown: {self.entries(screen)}")

	@screen_test
	async def test_the_projects_found_come_first_and_one_is_chosen(self):
		async with self.exam_app().run_test(size=(100, 40)) as pilot:
			screen = await self.open_screen(pilot)
			await self.wait_entries(pilot, screen, "libft")
			await pilot.press("down", "enter")
			await pilot.pause()
			self.assertEqual(self.chosen, [self.project])

	@screen_test
	async def test_typing_a_folder_shows_its_folders_live(self):
		async with self.exam_app().run_test(size=(100, 40)) as pilot:
			screen = await self.open_screen(pilot)
			screen.query_one("#folder").value = f"{self.folder}/"
			await pilot.pause()
			entries = self.entries(screen)
			self.assertEqual(entries[0], "..")
			self.assertIn("★ libft/", entries)
			self.assertIn("plain/", entries)
			screen.query_one("#folder").value = f"{self.folder}/pl"
			await pilot.pause()
			self.assertEqual(self.entries(screen), ["plain/"])

	@screen_test
	async def test_enter_on_a_folder_opens_it_and_on_a_project_tests_it(self):
		async with self.exam_app().run_test(size=(100, 40)) as pilot:
			screen = await self.open_screen(pilot)
			folder = screen.query_one("#folder")
			folder.value = f"{self.folder}/"
			await pilot.pause()
			plain = self.entries(screen).index("plain/")
			await pilot.press(*["down"] * (plain + 1), "enter")
			await pilot.pause()
			self.assertEqual(folder.value.rstrip("/"), str(self.folder / "plain"))
			self.assertEqual(self.chosen, [])
			# .. goes up, then the project is tested.
			await pilot.press("down", "enter")
			await pilot.pause()
			self.assertEqual(folder.value.rstrip("/"), str(self.folder))
			project = self.entries(screen).index("★ libft/")
			await pilot.press(*["down"] * (project + 1), "enter")
			await pilot.pause()
			self.assertEqual(self.chosen, [self.project])

	@screen_test
	async def test_the_folder_typed_says_when_it_is_the_project(self):
		async with self.exam_app().run_test(size=(100, 40)) as pilot:
			screen = await self.open_screen(pilot)
			screen.query_one("#folder").value = str(self.project)
			await pilot.pause()
			self.assertIn("a libft here", str(screen.query_one("#folder-status").render()))
			await pilot.press("enter")
			await pilot.pause()
			self.assertEqual(self.chosen, [self.project])

	@screen_test
	async def test_tab_opens_the_folder_highlighted(self):
		async with self.exam_app().run_test(size=(100, 40)) as pilot:
			screen = await self.open_screen(pilot)
			folder = screen.query_one("#folder")
			folder.value = f"{self.folder}/pl"
			await pilot.pause()
			await pilot.press("tab")
			await pilot.pause()
			self.assertEqual(folder.value, f"{self.folder}/plain/")

	@screen_test
	async def test_typing_slash_lists_the_folders_of_the_root(self):
		"""/ froze 42pal: pushterator's marker raised on a folder of / that cannot be read (lost+found)."""
		self.tester = replace(self.tester, marker="Makefile", marker_text="push_swap")
		async with self.exam_app().run_test(size=(100, 40)) as pilot:
			screen = await self.open_screen(pilot)
			await pilot.press("/")
			await pilot.pause()
			expected = [name + "/" for name in sorted(os.listdir("/"))
				if not name.startswith(".") and os.path.isdir("/" + name)][:FolderScreen.SHOWN]
			self.assertEqual([label.removeprefix("★ ") for label in self.entries(screen)], expected)
			self.assertIs(pilot.app.screen, screen)

	@screen_test
	async def test_a_folder_that_cannot_be_read_nor_a_strange_path_is_never_an_error(self):
		"""Such a folder is listed but never a project, and nothing is listed in it; a strange path lists nothing."""
		locked = locked_folder(self, self.folder)
		# Its names are read, but not what they are: nothing listed in it.
		listed = locked_folder(self, self.folder, "listed", 0o444, ["inside"])
		async with self.exam_app().run_test(size=(100, 40)) as pilot:
			screen = await self.open_screen(pilot, last=locked / "libft")
			folder = screen.query_one("#folder")
			for typed, entries in ((f"{self.folder}/", "locked/"), (f"{locked}/", [".."]), (f"{locked}/x", []),
					(f"{listed}/", [".."]), (f"{listed}/in", []),
					(f"{self.folder}/a\0b/c", []), (f"{self.folder}/{'x' * 300}/", []),
					("~no-such-user-42pal/", []), ("~no-such-user-42pal", []), ("~\0", []), ("~a\0b/", []),
					("~\0/x", [])):
				folder.value = typed
				await pilot.pause()
				if isinstance(entries, str):
					self.assertIn(entries, self.entries(screen), typed)
				else:
					self.assertEqual(self.entries(screen), entries, typed)
			for typed in (f"{locked}/x", "~no-such-user-42pal", f"{self.folder}/a\0b", "~a\0b", "~\0"):
				folder.value = typed
				await pilot.pause()
				await pilot.press("enter")
				await pilot.pause()
				self.assertIn("No folder here", str(screen.query_one("#folder-status").render()), typed)
			self.assertIs(pilot.app.screen, screen)
			self.assertEqual(self.chosen, [])

	@screen_test
	async def test_escape_goes_back(self):
		async with self.exam_app().run_test(size=(100, 40)) as pilot:
			await self.open_screen(pilot)
			await pilot.press("escape")
			await pilot.pause()
			self.assertEqual(self.chosen, [None])

	@screen_test
	async def test_escape_during_the_search_stops_the_walk(self):
		"""Esc while the projects are looked for: no more folder of the home folder is read."""
		home = self.folder / "home"
		for name in "abcdef":
			(home / name).mkdir(parents=True)
		started, release, walked = threading.Event(), threading.Event(), threading.Event()
		self.addCleanup(release.set)
		read = []
		scandir = os.scandir

		def counted(path):
			"""os.scandir, which waits in the first folder below home until the screen is gone."""
			if Path(path).is_relative_to(home):
				read.append(Path(path))
				if Path(path) == home / "a":
					started.set()
					release.wait(10)
			return scandir(path)

		walk = testers.iter_projects

		def iter_projects(*args, **kwargs):
			try:
				yield from walk(*args, **kwargs)
			finally:
				walked.set()

		with mock.patch.object(testers.os, "scandir", counted), mock.patch.object(testers, "iter_projects", iter_projects):
			async with self.exam_app().run_test(size=(100, 40)) as pilot:
				await self.login(pilot)
				screen = FolderScreen(self.tester, root=home)
				chosen = []
				pilot.app.push_screen(screen, chosen.append)
				await wait_set(pilot, started, "the search")
				await pilot.press("escape")
				for _ in range(200):
					await pilot.pause(0.05)
					if screen.parent is None:
						break
				self.assertIsNone(screen.parent)
				release.set()
				self.assertTrue(await asyncio.to_thread(walked.wait, 10), "the walk never ended")
		self.assertEqual(chosen, [None])
		self.assertEqual(read, [home, home / "a"])

class TestLive(FullScreenTest, TestersTestCase):
	"""The results of the tester as they come: a counter, the checks and the failed tests, then the report."""

	def setUp(self):
		FullScreenTest.setUp(self)
		TestersTestCase.setUp(self)

	@screen_test
	async def test_the_results_come_as_they_are_found(self):
		release = threading.Event()
		self.addCleanup(release.set)

		def run(tester, project, on_progress):
			progress = testers.Progress()
			for event in ({"event": "step", "step": "subject"},
					{"event": "check", "key": "make.relink", "group": "Makefile", "label": "No useless relink",
						"status": "KO", "detail": "a second make rebuilds"},
					{"event": "plan", "tests": 4}, {"event": "step", "step": "tests"},
					{"event": "test", "name": "strlcat/dst", "status": "OOB", "detail": "read 1 byte past", "ms": 1}):
				on_progress(progress, progress.update(event))
			release.wait(10)
			return testers.parse(results(), tester)

		app = self.exam_app()
		async with app.run_test(size=(100, 40)) as pilot:
			await self.login(pilot)
			screen = TesterScreen(self.tester, self.project, run)
			app.push_screen(screen)
			for _ in range(100):
				await pilot.pause(0.05)
				if "1/4" in str(screen.query_one("#activity").render()):
					break
			activity = str(screen.query_one("#activity").render())
			self.assertIn("1/4", activity)
			self.assertIn("1 KO", activity)
			text = log_text(screen)
			self.assertIn("No useless relink", text)
			self.assertIn("ft_strlcat", text)
			self.assertIn("read 1 byte past", text)
			self.assertTrue(screen.busy)
			release.set()
			for _ in range(100):
				await pilot.pause(0.05)
				if not screen.busy:
					break
			self.assertIn("✗ KO  subject 1/2 · tests 3/4", log_text(screen))

	@screen_test
	async def test_odd_values_end_in_a_report_never_a_crash(self):
		"""Values of every type, a NUL in the log and in the texts, no title to the error: a report on the screen."""
		def run(tester, project, on_progress):
			data = results(conformity=[{"key": 1, "group": None, "label": 5, "status": "KO", "detail": ["x"]}],
				tests=[{"name": "a\x00b/c", "status": 3, "detail": "x\x00y"}], notes=[1, None], error={"title": ""},
				suites=[{"key": "a", "tests": True, "levels": [{"key": "y", "under": 0}]}, "x"])
			return replace(testers.parse(data, tester), log="/tmp/a\x00b.log")

		app = self.exam_app()
		async with app.run_test(size=(100, 40)) as pilot:
			await self.login(pilot)
			screen = TesterScreen(self.tester, self.project, run)
			app.push_screen(screen)
			for _ in range(100):
				await pilot.pause(0.05)
				if not screen.busy:
					break
			self.assertFalse(screen.busy)
			text = log_text(screen)
			self.assertIn("✗ libfterator stopped before the end.", text)
			self.assertIn("['x']", text)
			self.assertIn("Full log:", text)

# The suites as a tester like Linerator names and draws them.
GNL_SUITES = [
	{"key": "buffer_1", "name": "BUFFER_SIZE=1", "group": "BUFFER_SIZE", "label": "1", "tests": 3},
	{"key": "read_errors", "name": "read() fails", "group": "The other tests", "label": "read() fails", "tests": 2},
]
GNL_TESTS = [
	{"name": "buffer_1/one_line", "status": "PASS", "detail": "1 line", "ms": 1},
	{"name": "buffer_1/empty", "status": "PASS", "detail": "0 lines", "ms": 1},
	{"name": "buffer_1/long_line", "status": "LEAK", "detail": "1 block(s) not freed", "ms": 1},
	{"name": "read_errors/first_read", "status": "PASS", "detail": "NULL", "ms": 1},
	{"name": "read_errors/reopen", "status": "PASS", "detail": "NULL", "ms": 1},
]

# The suites as Pushterator gives them: a row of benchmarks has its levels.
BENCH_ROW = {"key": "bench_100", "name": "100 numbers", "group": "Benchmarks", "label": "100 numbers", "tests": 3,
	"levels": [{"key": "excellent", "name": "excellent", "under": 700}, {"key": "good", "name": "good", "under": 1500},
		{"key": "pass", "name": "pass", "under": 2000}], "unit": "operations", "short": "100"}
SWAP_SUITES = [{"key": "size_3", "name": "3 numbers", "group": "Suites", "label": "3 numbers", "tests": 2}, BENCH_ROW]
SWAP_TESTS = [
	{"name": "size_3/1_2_3", "status": "PASS", "detail": "no operation", "ms": 1, "ops": 0},
	{"name": "size_3/3_2_1", "status": "PASS", "detail": "2 operations", "ms": 1, "ops": 2},
	{"name": "bench_100/run_1", "status": "PASS", "detail": "650 operations: excellent", "ms": 1, "ops": 650},
	{"name": "bench_100/run_2", "status": "PASS", "detail": "1100 operations: good", "ms": 1, "ops": 1100},
	{"name": "bench_100/run_3", "status": "CRASH", "detail": "SIGSEGV", "ms": 1},
]

class TestTheBenchmarksOfATester(unittest.TestCase):
	"""A tester whose suites have levels (the benchmarks of Pushterator): bars, their own section, the verdict."""

	def report(self):
		return testers.parse(results(conformity=[], tests=SWAP_TESTS, suites=SWAP_SUITES), testers.find("pushterator"))

	def text(self, lines):
		console = Console(file=io.StringIO(), width=100, color_system=None)
		for line in lines:
			console.print(line)
		return console.file.getvalue()

	def test_the_levels_and_the_operations_read(self):
		report = self.report()
		self.assertEqual(report.suites[1]["short"], "100")
		self.assertEqual([test.ops for test in report.tests], [0, 2, 650, 1100, None])

	def test_their_section_in_the_report_and_their_level_in_the_verdict(self):
		from pal42.cli import display
		text = self.text(display.tester_report(self.report(), testers.find("pushterator"), Path("/tmp/push_swap")))
		self.assertIn("Benchmarks", text)
		self.assertIn("best 650 · average 875 · worst 1100", text)
		self.assertIn("excellent under 700 operations", text)
		# A run without operations: its failure under the benchmarks; the suite not listed with the tests.
		self.assertIn("run_3", text)
		self.assertNotIn("100 numbers ....", text)
		verdict = next(line for line in text.splitlines() if line.startswith("✗ KO"))
		self.assertEqual(verdict, "✗ KO  tests 4/5 · 100: good")

	def test_their_bars_in_the_panel(self):
		from pal42.cli import display
		report = self.report()
		done = {}
		for test in report.tests:
			done.setdefault(test.function, []).append((not test.bad, test.ops))
		panel = display.tester_panel(report.suites, done)
		lines = panel.plain.splitlines()
		self.assertEqual(lines[:2], ["Suites", " 3 numbers ■■ 2/2"])
		self.assertIn(" 100 numbers   good", lines)
		self.assertIn(" excellent <700 · good <1500 · pass <2000", lines)
		self.assertIn("waiting…", display.tester_panel([BENCH_ROW], {}).plain)

	def test_levels_of_any_limit_are_drawn(self):
		"""A level under 0 or below, levels in any order, runs of 0 or fewer operations: drawn, never a crash."""
		from pal42.cli import display
		tests = [{"name": f"bench_100/run_{ops}", "status": "PASS", "detail": "", "ms": 1, "ops": ops}
			for ops in (0, 5, -3, 50)]
		for levels in ([{"key": "zero", "under": 0}], [{"key": "below", "under": -5}],
				[{"key": "a", "under": 0}, {"key": "b", "under": 10}], [{"key": "b", "under": 10}, {"key": "a", "under": 1}]):
			with self.subTest(levels=levels):
				report = testers.parse(results(conformity=[], tests=tests, suites=[{**BENCH_ROW, "levels": levels}]),
					testers.find("pushterator"))
				done = {"bench_100": [(True, test.ops) for test in report.tests]}
				self.assertIn("100 numbers", display.tester_panel(report.suites, done).plain)
				self.assertIn("100:", self.text(display.tester_report(report, testers.find("pushterator"), Path("/tmp/p"))))

class TestTheSuitesOfATester(FullScreenTest, TestersTestCase):
	"""A tester that names and draws its suites: 42pal shows the same names and the same panel as the tester."""

	def setUp(self):
		FullScreenTest.setUp(self)
		TestersTestCase.setUp(self)

	@screen_test
	async def test_the_panel_and_the_names_live_then_in_the_report(self):
		release = threading.Event()
		self.addCleanup(release.set)

		def run(tester, project, on_progress):
			progress = testers.Progress()
			for event in ({"event": "plan", "tests": 5, "suites": GNL_SUITES}, {"event": "step", "step": "tests"},
					*({"event": "test", **test} for test in GNL_TESTS[:3])):
				on_progress(progress, progress.update(event))
			release.wait(10)
			return testers.parse(results(conformity=[], tests=GNL_TESTS, suites=GNL_SUITES), tester)

		app = self.exam_app()
		async with app.run_test(size=(120, 40)) as pilot:
			await self.login(pilot)
			screen = TesterScreen(self.tester, self.project, run)
			app.push_screen(screen)
			for _ in range(100):
				await pilot.pause(0.05)
				panel = getattr(screen, "suites_panel", None)
				if panel is not None and "2/3" in str(panel.render()):
					break
			self.assertTrue(panel.has_class("-shown"))
			self.assertIn("BUFFER_SIZE", str(panel.render()))
			self.assertIn("BUFFER_SIZE=1 · long_line", log_text(screen))
			release.set()
			for _ in range(100):
				await pilot.pause(0.05)
				if not screen.busy:
					break
			text = log_text(screen)
			self.assertIn("BUFFER_SIZE=1", text)
			self.assertIn("read() fails", text)
			self.assertNotIn("buffer_1 ", text)
			self.assertIn("2/2", str(panel.render()))
			# The report takes the place of what came live.
			self.assertEqual(text.count("long_line"), 1)

	@screen_test
	async def test_no_panel_for_a_tester_that_gives_no_suites(self):
		def run(tester, project, on_progress):
			return testers.parse(results(), tester)

		app = self.exam_app()
		async with app.run_test(size=(120, 40)) as pilot:
			await self.login(pilot)
			screen = TesterScreen(self.tester, self.project, run)
			app.push_screen(screen)
			for _ in range(100):
				await pilot.pause(0.05)
				if not screen.busy:
					break
			self.assertFalse(screen.suites_panel.has_class("-shown"))

	@screen_test
	async def test_no_title_of_failures_while_everything_passes(self):
		release = threading.Event()
		self.addCleanup(release.set)

		def run(tester, project, on_progress):
			progress = testers.Progress()
			for event in ({"event": "plan", "tests": 5}, {"event": "step", "step": "tests"},
					*({"event": "test", **test} for test in GNL_TESTS[:2])):
				on_progress(progress, progress.update(event))
			release.wait(10)
			return testers.parse(results(), tester)

		app = self.exam_app()
		async with app.run_test(size=(120, 40)) as pilot:
			await self.login(pilot)
			screen = TesterScreen(self.tester, self.project, run)
			screen.PROGRESS_EVERY = 0
			app.push_screen(screen)
			for _ in range(100):
				await pilot.pause(0.05)
				if "2/5" in str(screen.query_one("#activity").render()):
					break
			self.assertIn("2/5", str(screen.query_one("#activity").render()))
			self.assertNotIn("Failed so far", log_text(screen))
			release.set()

class TestAScreenGoneBeforeItsThread(FullScreenTest, TestersTestCase):
	"""A thread that ends once its screen is taken down fails on widgets already gone: no crash (crash_if_alive).

	CI run 47121491161 crashed on NoMatches '#activity': the report of a
	tester came while the test was leaving. held_at_unmount makes that
	moment certain.
	"""

	def setUp(self):
		FullScreenTest.setUp(self)
		TestersTestCase.setUp(self)
		self.started = threading.Event()
		self.release = threading.Event()
		self.addCleanup(self.release.set)

	@screen_test
	async def test_a_report_once_the_test_leaves_is_no_crash(self):
		"""The run of CI: the tester ends while the screens are taken down; its report finds no widgets."""
		def run(tester, project, on_progress):
			self.started.set()
			self.release.wait(10)
			return testers.parse(results(), tester)

		app = self.exam_app()
		async with app.run_test(size=(120, 40)) as pilot:
			await self.login(pilot)
			screen = held_at_unmount(TesterScreen, self.release)(self.tester, self.project, run)
			app.push_screen(screen)
			await wait_set(pilot, self.started, "the tester")
		# show_report began, then found no widgets.
		self.assertIsNotNone(screen.report)
		self.assertTrue(screen.busy)
		self.assertNotEqual(app.return_code, 1)
		self.assertIsNone(app.crash)

	@screen_test
	async def test_progress_once_the_test_leaves_is_no_crash(self):
		"""What the tester finds next has no screen to go to."""
		def run(tester, project, on_progress):
			progress = testers.Progress()
			self.started.set()
			self.release.wait(10)
			on_progress(progress, progress.update({"event": "plan", "tests": 5}))
			return testers.parse(results(), tester)

		app = self.exam_app()
		async with app.run_test(size=(120, 40)) as pilot:
			await self.login(pilot)
			screen = held_at_unmount(TesterScreen, self.release)(self.tester, self.project, run)
			app.push_screen(screen)
			await wait_set(pilot, self.started, "the tester")
		# The progress failed: no report came.
		self.assertIsNone(screen.report)
		self.assertNotEqual(app.return_code, 1)
		self.assertIsNone(app.crash)

	@screen_test
	async def test_esc_while_projects_are_looked_for_is_no_crash(self):
		"""Esc during the search: the next project found has no list to go to."""
		def iter_projects(tester, root=None, stop=None):
			self.started.set()
			self.release.wait(10)
			yield self.project

		app = self.exam_app()
		chosen = []
		with mock.patch.object(testers, "iter_projects", iter_projects):
			async with app.run_test(size=(100, 40)) as pilot:
				await self.login(pilot)
				screen = held_at_unmount(FolderScreen, self.release)(self.tester, root=self.folder)
				app.push_screen(screen, chosen.append)
				await wait_set(pilot, self.started, "the search")
				await pilot.press("escape")
				for _ in range(200):
					await pilot.pause(0.05)
					if not screen.is_attached:
						break
				self.assertFalse(screen.is_attached)
				self.assertTrue(app.is_running)
		self.assertEqual(chosen, [None])
		# add_found began, then found no list.
		self.assertIn(self.project, screen.found)
		self.assertNotEqual(app.return_code, 1)
		self.assertIsNone(app.crash)

class TestLeavingWhileATesterRuns(FullScreenTest, TestersTestCase):
	"""Ctrl+Q while a tester runs: it is stopped at once with all it started; 42pal does not wait for its end."""

	def setUp(self):
		FullScreenTest.setUp(self)
		TestersTestCase.setUp(self)
		# A tester that starts a child, then hangs 60 s on a project with a file hang.
		(self.folder / "lingering").mkdir()
		self.tester, _ = fake_tester(self.folder / "lingering", script=LINGERING)
		ok, why = testers.install(self.tester, self.testers_root, environ={})
		self.assertTrue(ok, why)
		(self.project / "hang").write_text("")

	@screen_test
	async def test_ctrl_q_stops_the_tester_with_its_child(self):
		app = self.exam_app()
		self.configure(app.shell)
		app.settings_file = self.settings
		ended = threading.Event()

		def run(*args, **kwargs):
			try:
				return app.run_tester(*args, **kwargs)
			finally:
				ended.set()

		async with app.run_test(size=(120, 40)) as pilot:
			await self.login(pilot)
			screen = TesterScreen(self.tester, self.project, run)
			app.push_screen(screen)
			# The tester can write its child's number before the thread of 42pal records it: both are awaited.
			for _ in range(400):
				if (self.project / "child.pid").exists() and base._running:
					break
				await pilot.pause(0.05)
			self.assertTrue(base._running, "the tester never started")
			tester = next(iter(base._running))
			child = int((self.project / "child.pid").read_text())
			self.addCleanup(kill_if_alive, tester)
			self.addCleanup(kill_if_alive, child)
			await pilot.press("ctrl+q")
			await wait_left(app)
		self.assertTrue(await asyncio.to_thread(ended.wait, 2), "42pal waited for the tester")
		self.assertTrue(gone_within(tester), f"the tester {tester} still runs")
		self.assertTrue(gone_within(child), f"its child {child} still runs")
		# No report, and the folder is not kept for the next time.
		self.assertIsNone(screen.report)
		self.assertIsNone(testers.last_project(self.tester, self.settings))
		self.assertEqual(app.return_code, 0)
		self.assertIsNone(app.crash)

class TestNoHorizontalScroll(FullScreenTest, TestersTestCase):
	"""The long lines of the results wrap: no horizontal scroll bar, even in a narrow terminal."""

	def setUp(self):
		FullScreenTest.setUp(self)
		TestersTestCase.setUp(self)

	@screen_test
	async def test_a_long_detail_wraps(self):
		long = "word " * 60
		data = results(tests=[{"name": "strlcat/long", "status": "FAIL", "detail": long, "ms": 1}])

		def run(tester, project, on_progress):
			return testers.parse(data, tester)

		app = self.exam_app()
		async with app.run_test(size=(70, 30)) as pilot:
			await self.login(pilot)
			screen = TesterScreen(self.tester, self.project, run)
			app.push_screen(screen)
			for _ in range(100):
				await pilot.pause(0.05)
				if not screen.busy:
					break
			log = screen.query_one("#log")
			self.assertLessEqual(log.virtual_size.width, log.scrollable_content_region.width)
			self.assertIn("word word", log_text(screen))

class TestNoHorizontalScrollInTheExam(FullScreenTest):

	@screen_test
	async def test_a_long_command_wraps_in_the_log_of_the_exam(self):
		app = self.exam_app()
		async with app.run_test(size=(70, 30)) as pilot:
			await self.login_to_exams(pilot)
			await pilot.press("enter", "enter")
			await pilot.pause()
			# Put in the command line at once: 150 key presses one by one took 14 s.
			command = app.screen.query_one("#command")
			command.value = "x" * 150
			await pilot.press("enter")
			await pilot.pause()
			self.assertIn("x" * 60, log_text(app.screen))
			log = app.screen.query_one("#log")
			self.assertLessEqual(log.virtual_size.width, log.scrollable_content_region.width)

class TestTheFramesOfTheExam(FullScreenTest):
	"""The frames the shell prints (a trace) keep their lines in the log: none is cut in two."""

	@screen_test
	async def test_a_trace_in_the_log_of_the_exam(self):
		from pal42.cli import display
		app = self.exam_app()
		async with app.run_test(size=(176, 42)) as pilot:
			await self.login_to_exams(pilot)
			await pilot.press("enter", "enter")
			await pilot.pause()
			screen = app.screen
			screen.fit_console()
			trace = "= Test 4 " + "=" * 71 + "\n$> ./x \"Hello World\" | cat -e\n--- student\n+++ moulinette\nDiff KO\n"
			console = screen.shell.console
			console.begin_capture()
			console.print(display.trace_panel(trace))
			screen.finish_command(False, console.end_capture())
			await pilot.pause()
			lines = [line.text.rstrip() for line in screen.query_one("#log").lines if line.text.strip()]
			frame = [line for line in lines if line.startswith(("│", "╭", "╰"))]
			self.assertTrue(frame[0].startswith("╭") and frame[-1].startswith("╰"), frame)
			self.assertTrue(all(line.endswith(("│", "╮", "╯")) for line in frame), frame)
			self.assertIn("Diff KO", "\n".join(frame))
			# The log is under 84 columns here: the title line is cut, not wrapped.
			self.assertFalse([line for line in frame if set(line.strip("│ ")) == {"="}], frame)

class TestTheProgressText(unittest.TestCase):

	def test_what_the_tester_is_doing(self):
		from pal42.cli import display
		tester = testers.find("libfterator")
		progress = testers.Progress()
		self.assertIn("starting", display.tester_progress(tester, progress))
		progress.update({"event": "step", "step": "subject"})
		progress.update({"event": "check", "key": "a", "group": "g", "label": "l", "status": "OK", "detail": ""})
		self.assertIn("the subject: 1 check", display.tester_progress(tester, progress))
		progress.update({"event": "step", "step": "build"})
		self.assertIn("building", display.tester_progress(tester, progress))
		progress.update({"event": "plan", "tests": 4})
		progress.update({"event": "step", "step": "tests"})
		progress.update({"event": "test", "name": "a/b", "status": "PASS", "detail": "", "ms": 1})
		text = display.tester_progress(tester, progress)
		self.assertIn("tests 1/4", text)
		self.assertIn("0 KO", text)
		self.assertIn("━", text)

	def test_the_bar_stays_its_width(self):
		from pal42.cli import display
		for done, total in ((0, 0), (3, -1), (5, 2), (-1, 4), (2, 4)):
			with self.subTest(done=done, total=total):
				self.assertEqual(len(display.progress_bar(done, total, width=10)), 10)

class TestTheCompletionOfAFolder(unittest.TestCase):

	def test_the_folders_that_start_with_what_is_typed(self):
		with tempfile.TemporaryDirectory() as folder:
			root = Path(folder)
			(root / "libft").mkdir()
			(root / "libft_old").mkdir()
			(root / "libft.txt").write_text("")
			(root / ".hidden").mkdir()
			self.assertEqual(suggest_folder(f"{folder}/lib"), f"{folder}/libft/")
			self.assertEqual(suggest_folder(f"{folder}/libft_"), f"{folder}/libft_old/")
			self.assertIsNone(suggest_folder(f"{folder}/nothing"))
			# Hidden folders only when a dot is typed.
			self.assertEqual(suggest_folder(f"{folder}/."), f"{folder}/.hidden/")
			self.assertIsNone(suggest_folder(""))

	def test_never_an_error(self):
		"""A NUL, a name too long, ~ of nobody: no suggestion (it is asked at each key of the full screen)."""
		for typed in ("a\0b/c", "a\0b", "x" * 300 + "/", "~no-such-user-42pal/", "~\0", "~\0/x", "~a\0b/",
				"~a\0b/c"):
			self.assertIsNone(suggest_folder(typed), typed)

def named_like(tester, name):
	"""The fake `tester` with the visualizer of the real tester `name`, named as that one names it."""
	real = testers.find(name)
	return replace(tester, visualizer=real.visualizer, visualizer_label=real.visualizer_label,
		visualizer_hint=real.visualizer_hint, visualizer_summary=real.visualizer_summary)

class TestTheVisualizerOfATester(FullScreenTest, TestersTestCase):
	"""v in the results: 42pal pauses and opens the visualizer of the tester in the terminal, then comes back."""

	def setUp(self):
		FullScreenTest.setUp(self)
		TestersTestCase.setUp(self)
		self.tester = replace(self.tester, visualizer=("--visualize",))
		testers.install(self.tester, self.testers_root, environ={})

	async def results(self, pilot, app):
		await self.login(pilot)
		app.push_screen(TesterScreen(self.tester, self.project, app.run_tester))
		for _ in range(200):
			await pilot.pause(0.05)
			if isinstance(app.screen, TesterScreen) and not app.screen.busy and app.screen.report is not None:
				return app.screen
		self.fail("no results")

	@screen_test
	async def test_v_opens_the_visualizer_in_the_terminal(self):
		app = self.exam_app()
		self.configure(app.shell, self.tester)
		app.settings_file = self.settings
		commands = []
		app.run_in_terminal = commands.append
		async with app.run_test(size=(100, 40)) as pilot:
			screen = await self.results(pilot, app)
			self.assertIn("visualize", str(screen.query_one("#session-hints").render()))
			await pilot.press("v")
			await pilot.pause()
			self.assertEqual(len(commands), 1)
			self.assertIn("--visualize", commands[0])
			self.assertIn(str(self.project), commands[0])
			self.assertIs(app.screen, screen)

	@screen_test
	async def test_the_v_key_says_what_the_tester_calls_its_visualizer(self):
		for name, hint, other in (("printerator", "v compare", "visualize"), ("pushterator", "v visualize", "compare")):
			with self.subTest(tester=name):
				self.tester = named_like(self.tester, name)
				app = self.exam_app()
				self.configure(app.shell, self.tester)
				app.settings_file = self.settings
				app.run_in_terminal = lambda command: None
				async with app.run_test(size=(100, 40)) as pilot:
					screen = await self.results(pilot, app)
					shown = str(screen.query_one("#session-hints").render())
					self.assertIn(hint, shown)
					self.assertNotIn(other, shown)

	@screen_test
	async def test_the_v_key_in_french(self):
		"""In French the v key is translated like the rest of the footer: comparer for Printerator."""
		self.addCleanup(i18n.set_language, "en")
		i18n.set_language("fr")
		for name, hint, other in (
				("printerator", "v comparer", "visualiser"),
				("pushterator", "v visualiser", "comparer"),
				("linerator", "v visualiser", "comparer")):
			with self.subTest(tester=name):
				self.tester = named_like(self.tester, name)
				app = self.exam_app()
				self.configure(app.shell, self.tester)
				app.settings_file = self.settings
				app.run_in_terminal = lambda command: None
				async with app.run_test(size=(100, 40)) as pilot:
					screen = await self.results(pilot, app)
					shown = str(screen.query_one("#session-hints").render())
					self.assertIn(hint, shown)
					self.assertNotIn(other, shown)
					self.assertIn("esc retour", shown)

	@screen_test
	async def test_no_visualizer_no_v(self):
		self.tester = replace(self.tester, visualizer=())
		app = self.exam_app()
		self.configure(app.shell, self.tester)
		app.settings_file = self.settings
		commands = []
		app.run_in_terminal = commands.append
		async with app.run_test(size=(100, 40)) as pilot:
			screen = await self.results(pilot, app)
			self.assertNotIn("visualize", str(screen.query_one("#session-hints").render()))
			await pilot.press("v")
			await pilot.pause()
			self.assertEqual(commands, [])

class TestTheVisualizerInText(TestersTestCase):

	def menu(self, tester, choices=("3", "4")):
		"""What the text shell prints when the student opens the visualizer of `tester` after its results; its commands.

		choices: what is chosen in What now? (3 Visualize, 4 Back).
		"""
		testers.install(tester, self.testers_root, environ={})
		console = Console(file=io.StringIO(), width=100, color_system=None)
		script = Script("", "pw", TESTERS, LIBFTERATOR, str(self.project), *choices, BACK, QUIT)
		shell = Shell(console, script.ask, script.ask_password, Workspace(self.folder / "exam"), rng=Random(1),
			clock=FakeClock(), sleep=lambda seconds: None, catalog=ECHO_CATALOG, themes=ECHO_THEMES)
		self.configure(shell, tester)
		commands = []
		shell.run_command = commands.append
		shell.run()
		return console.file.getvalue(), commands

	def test_visualize_in_the_menu_after_the_results(self):
		text, commands = self.menu(replace(self.tester, visualizer=("--visualize",)))
		# What now? 1 Run again, 2 Another folder, 3 Visualize, 4 Back: no words of a tester that gives none.
		self.assertRegex(text, r"(?m)^  3\. Visualize *$")
		self.assertNotIn("operation", text)
		self.assertEqual(len(commands), 1)
		self.assertIn("--visualize", commands[0])

	def test_leaving_the_visualizer_runs_nothing_again(self):
		"""What now? comes back under the results: the tester does not run again, not even twice in a row.

		Only Run again runs it again. Before, the student saw a spinner and
		the same report again each time the visualizer was left.
		"""
		runs = []
		real = testers.run

		def run(*args, **kwargs):
			runs.append(args)
			return real(*args, **kwargs)

		with mock.patch.object(testers, "run", run):
			text, commands = self.menu(replace(self.tester, visualizer=("--visualize",)), ("3", "3", "4"))
		self.assertEqual(len(commands), 2)
		self.assertEqual(len(runs), 1)
		self.assertEqual(text.count("✗ KO  subject 1/2 · tests 3/4"), 1)
		self.assertEqual(text.count("What now?"), 3)

	def test_each_tester_names_its_visualizer_in_the_menu(self):
		for name, line in (
				("pushterator", "3. Visualize        the sort, operation by operation"),
				("linerator", "3. Visualize        the reads of get_next_line, read() after read()"),
				("printerator", "3. Compare          ft_printf beside printf, conversion by conversion")):
			with self.subTest(tester=name):
				text, commands = self.menu(named_like(self.tester, name))
				self.assertIn(f"  {line}\n", text)
				self.assertEqual(len(commands), 1)

	def test_in_french(self):
		self.addCleanup(i18n.set_language, "en")
		i18n.set_language("fr")
		for name, label, summary in (
				("pushterator", "Visualiser", "le tri, opération par opération"),
				("linerator", "Visualiser", "les lectures de get_next_line, read() après read()"),
				("printerator", "Comparer", "ft_printf à côté de printf, conversion par conversion")):
			with self.subTest(tester=name):
				text, _ = self.menu(named_like(self.tester, name))
				self.assertRegex(text, rf"(?m)^  3\. {label} +{re.escape(summary)}$")

class TestTheReportOfATester(unittest.TestCase):
	"""What 42pal shows of the results of a tester: its own title, and the same failure once."""

	def report(self, tests):
		data = results(conformity=[], tests=tests)
		return testers.parse(data, testers.find("pushterator"))

	def text(self, report, tester):
		from pal42.cli import display
		console = Console(file=io.StringIO(), width=100, color_system=None)
		for line in display.tester_report(report, tester, Path("/tmp/push_swap")):
			console.print(line)
		return console.file.getvalue()

	def test_the_title_of_the_tests_of_each_tester(self):
		tests = results()["tests"][:3]
		self.assertIn("The functions", self.text(self.report(tests), testers.find("libfterator")))
		self.assertIn("The tests", self.text(self.report(tests), testers.find("pushterator")))

	def test_the_same_failure_of_a_whole_suite_once(self):
		tests = [{"name": f"strategy_simple/case_{n}", "status": "FAIL", "detail": "Error with --simple", "ms": 0}
			for n in range(8)]
		text = self.text(self.report(tests), testers.find("pushterator"))
		self.assertIn("all 8", text)
		self.assertEqual(text.count("Error with --simple"), 1)

	def test_the_names_the_tester_gives_its_suites(self):
		data = results(conformity=[], tests=GNL_TESTS, suites=GNL_SUITES)
		report = testers.parse(data, testers.find("linerator"))
		text = self.text(report, testers.find("linerator"))
		self.assertIn("BUFFER_SIZE=1", text)
		self.assertIn("read() fails", text)
		self.assertNotIn("buffer_1", text.replace("buffer_1/", ""))

	def test_an_undefined_case_in_a_suite_is_not_counted(self):
		tests = [{"name": "malloc_failures/malloc_1", "status": "PASS", "detail": "", "ms": 0},
			{"name": "malloc_failures/malloc_9", "status": "INFO", "detail": "only 8 calls to malloc", "ms": 0}]
		report = self.report(tests)
		self.assertEqual(report.test_score, (1, 1))
		self.assertEqual((report.functions[0].passed, report.functions[0].total), (1, 1))

	def test_a_suite_of_undefined_cases_only_not_measured(self):
		tests = [{"name": "malloc_failures/no_malloc", "status": "INFO", "detail": "ft_printf never calls malloc", "ms": 0}]
		text = self.text(self.report(tests), testers.find("pushterator"))
		self.assertIn("not measured", text)
		self.assertIn("ft_printf never calls malloc", text)
		line = next(line for line in text.splitlines() if "malloc_failures" in line)
		self.assertNotIn("0/0", line)

	def test_the_suites_checked(self):
		data = {"suites": [{"key": "a", "tests": 3}, {"name": "no key"}, "nonsense", {"key": "b", "tests": -1}]}
		self.assertEqual(testers.suites_of(data), [
			{"key": "a", "name": "a", "group": "", "label": "a", "tests": 3},
			{"key": "b", "name": "b", "group": "", "label": "b", "tests": 0}])
		self.assertEqual(testers.suites_of({"suites": "nonsense"}), [])
		self.assertEqual(testers.suites_of({}), [])

	def test_an_error_with_the_results_before_it(self):
		"""A tester stopped before the end: its error as it says it, then the results it gave (never "could not run")."""
		libfterator = testers.find("libfterator")
		data = results(conformity=[], tests=results()["tests"][:2], error={
			"title": "The tests stopped before the end: 2 result(s) for 10 test(s).",
			"detail": "The test runner: killed by SIGKILL."})
		text = self.text(testers.parse(data, libfterator), libfterator)
		self.assertIn("✗ The tests stopped before the end: 2 result(s) for 10 test(s).", text)
		self.assertIn("killed by SIGKILL", text)
		self.assertIn("ft_isalpha", text)
		self.assertNotIn("could not run", text)
		# Its plan streamed: the tests out of those it planned, the 8 that never ran not passed.
		text = self.text(replace(testers.parse(data, libfterator), planned=10), libfterator)
		self.assertIn("The functions 2/10", text)
		self.assertIn("✗ KO  tests 2/10", text)
		# Stopped before its first test: none of them passed.
		report = replace(testers.parse(dict(data, tests=[]), libfterator), planned=10)
		text = self.text(report, libfterator)
		self.assertIn("The functions 0/10", text)
		self.assertIn("✗ KO  tests 0/10", text)
		# No plan, or not streamed: no tests, no total.
		for planned in (0, None):
			text = self.text(replace(report, planned=planned), libfterator)
			self.assertNotIn("The functions", text)
			self.assertIn("\n✗ KO\n", text)
		# The plan says 7 of its 10 tests count: the 5 of them that never ran are not passed, the 3 undefined cases
		# are not counted.
		text = self.text(replace(testers.parse(data, libfterator), planned=10, counted=7), libfterator)
		self.assertIn("The functions 2/7", text)
		self.assertIn("✗ KO  tests 2/7", text)
		text = self.text(replace(report, planned=10, counted=7), libfterator)
		self.assertIn("The functions 0/7", text)
		self.assertIn("✗ KO  tests 0/7", text)

	def test_an_error_of_42pal_as_it_is(self):
		libfterator = testers.find("libfterator")
		text = self.text(testers.failed("libfterator gave no results.", "boom"), libfterator)
		self.assertIn("✗ libfterator gave no results.", text)

	def test_odd_values_are_shown(self):
		"""Results of format 1 with values of every type: shown as texts, never a crash."""
		libfterator = testers.find("libfterator")
		data = results(conformity=[{"key": 1, "group": None, "label": 5, "status": "KO", "detail": ["x"]}],
			tests=[{"name": None, "status": 3, "detail": None}, {"name": "a/b", "status": "FAIL", "ops": "12"}],
			notes=[1, None], log=5, suites=[{"key": "a", "tests": True, "levels": [{"key": "y", "under": 0}]}, "x"])
		text = self.text(testers.parse(data, libfterator), libfterator)
		self.assertIn("['x']", text)
		self.assertIn("✗ KO", text)

	def test_a_log_that_is_no_path_is_shown_without_a_link(self):
		"""A NUL in the path of the log, a loop of links: the path as it is, never a crash."""
		libfterator = testers.find("libfterator")
		folder = tempfile.TemporaryDirectory()
		self.addCleanup(folder.cleanup)
		loop = Path(folder.name)
		(loop / "a").symlink_to(loop / "b")
		(loop / "b").symlink_to(loop / "a")
		report = testers.parse(results(tests=[{"name": "a\x00b/c", "status": "FAIL", "detail": "x\x00y"}]), libfterator)
		for log, shown in (("a\x00b.log", "b.log"), (str(loop / "a" / "out.log"), "a/out.log")):
			with self.subTest(log=log):
				text = self.text(replace(report, log=log), libfterator)
				self.assertIn("Full log:", text)
				self.assertIn(shown, text)

	def test_a_lone_surrogate_on_a_strict_terminal(self):
		"""The terminal of the shell writes UTF-8 strictly: a surrogate of the JSON ("caf\\udce9") never reaches it."""
		from pal42.cli import display
		libfterator = testers.find("libfterator")
		data = json.loads(json.dumps(results(error={"title": "stopped at caf\udce9.c"}, log="/tmp/caf\udce9.log",
			conformity=[{"key": "k", "group": "G", "label": "caf\udce9.c", "status": "KO", "detail": "caf\udce9"}])))
		event = testers._event(json.dumps({"event": "check", "group": "G", "label": "caf\udce9.h", "status": "KO"}))
		live, _ = display.tester_live_lines(libfterator, testers.Progress().update(event), None)
		stream = io.TextIOWrapper(io.BytesIO(), encoding="utf-8", errors="strict")
		console = Console(file=stream, width=100, color_system=None)
		for line in live + display.tester_report(testers.parse(data, libfterator), libfterator, Path("/tmp/p")):
			console.print(line)
		stream.flush()
		text = stream.buffer.getvalue().decode("utf-8")
		for shown in ("caf?.h", "✗ stopped at caf?.c", "caf?.c", "Full log: /tmp/caf?.log"):
			self.assertIn(shown, text)

	def test_an_error_without_a_title(self):
		libfterator = testers.find("libfterator")
		text = self.text(testers.parse({"format": 1, "error": {"title": ""}}, libfterator), libfterator)
		self.assertIn("✗ libfterator stopped before the end.", text)
		self.assertNotIn("✗ \n", text)

	def test_different_failures_each_shown(self):
		tests = [{"name": f"size_5/case_{n}", "status": "FAIL", "detail": f"not sorted {n}", "ms": 0} for n in range(3)]
		text = self.text(self.report(tests), testers.find("pushterator"))
		self.assertNotIn("all 3", text)
		self.assertIn("not sorted 2", text)

class TestTheDisclaimer(FullScreenTest):
	"""Each launcher says it is a helper tool: it does not cover every test of the evaluation."""

	@screen_test
	async def test_at_the_bottom_of_the_login(self):
		app = self.exam_app()
		async with app.run_test(size=(100, 40)) as pilot:
			await pilot.pause()
			self.assertIn("not an oracle", str(app.screen.query_one(".disclaimer").render()))

	def test_in_the_text_interface(self):
		console = Console(file=io.StringIO(), width=120, color_system=None)
		script = Script("", "pw", "5")
		with tempfile.TemporaryDirectory() as root:
			shell = Shell(console, script.ask, script.ask_password, Workspace(root), rng=Random(1), clock=FakeClock(),
				sleep=lambda seconds: None, catalog=ECHO_CATALOG, themes=ECHO_THEMES)
			shell.run()
		self.assertIn("not an oracle", console.file.getvalue())

	def test_at_the_end_of_the_results_of_a_tester(self):
		from pal42.cli import display
		report = testers.parse(results(), testers.find("libfterator"))
		console = Console(file=io.StringIO(), width=120, color_system=None)
		for line in display.tester_report(report, testers.find("libfterator"), Path("/tmp/libft")):
			console.print(line)
		self.assertIn("not an oracle", console.file.getvalue().splitlines()[-1])

if __name__ == "__main__":
	unittest.main()
