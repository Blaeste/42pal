"""Tests of 42pal stopped by its terminal closed (SIGHUP) or by SIGTERM.

The student program runs in its own session: the SIGHUP of the terminal
never reaches it, and asleep it never reaches its CPU limit. 42pal must
kill it, and its children, before it ends, in the text shell and in the
full screen (where the grading runs in a thread). Outside a grademe, 42pal
ends cleanly, the exam kept to be resumed, and Ctrl-C works as before.

Run all the tests from the project root with: python3 -m unittest -v
"""

import asyncio
import json
import os
import pty
import re
import select
import shutil
import signal
import subprocess
import sys
import tempfile
import termios
import threading
import time
import unittest
from pathlib import Path

from pal42.runners import base
from tests.test_runner_c import gone_within, stop_if_alive

ROOT = Path(__file__).resolve().parent.parent

def default_signals():
	"""The signals as a new terminal gives them: the tests may run with some ignored (in the background, nohup)."""
	for signum in (signal.SIGINT, signal.SIGHUP, signal.SIGTERM):
		signal.signal(signum, signal.SIG_DFL)

class PseudoTerminalTest(unittest.TestCase):
	"""A program in a pseudo-terminal, HOME in a temporary folder."""

	def setUp(self):
		self.tmp = tempfile.TemporaryDirectory()
		self.addCleanup(self.tmp.cleanup)
		self.folder = Path(self.tmp.name)
		self.screen = b""
		self.fd = None

	def launch(self, path, argv, cwd=None):
		"""Run the program `path` with `argv` in a pseudo-terminal."""
		self.pid, self.fd = pty.fork()
		if self.pid == 0:
			default_signals()
			os.environ.update(HOME=str(self.folder), PAL42_NO_UPDATE="1")
			if cwd:
				os.chdir(cwd)
			os.execv(path, argv)
		self.addCleanup(stop_if_alive, self.pid)

	def read_screen(self, wait=0.05):
		"""Read what the program shows: a full pseudo-terminal would block it."""
		if self.fd is None:
			time.sleep(wait)
		elif select.select([self.fd], [], [], wait)[0]:
			try:
				self.screen += os.read(self.fd, 65536)
			except OSError:
				time.sleep(wait)

	def wait_for(self, text, seconds=15):
		"""Wait until the screen shows `text`, from what it has not shown yet."""
		start = len(self.screen)
		deadline = time.monotonic() + seconds
		while text.encode() not in self.screen[start:] and time.monotonic() < deadline:
			self.read_screen()
		self.assertIn(text.encode(), self.screen[start:], self.shown())

	def shown(self):
		"""The end of what the screen shows, as text, without its color codes."""
		return re.sub(r"\x1b\[[0-9;?]*[a-zA-Z]", "", self.screen.decode(errors="replace"))[-2000:]

	def close_terminal(self):
		"""What closing the window does: the kernel sends SIGHUP (and SIGCONT) to 42pal."""
		os.close(self.fd)
		self.fd = None

	def exit_code(self, seconds=5):
		"""The exit code of the program once ended, or None if it still runs after `seconds`."""
		deadline = time.monotonic() + seconds
		while time.monotonic() < deadline:
			pid, status = os.waitpid(self.pid, os.WNOHANG)
			if pid:
				# What it showed last may still wait in the pseudo-terminal.
				while self.fd is not None and select.select([self.fd], [], [], 0.1)[0]:
					try:
						self.screen += os.read(self.fd, 65536)
					except OSError:
						break
				return os.waitstatus_to_exitcode(status)
			self.read_screen()
		return None

@unittest.skipUnless(hasattr(os, "fork") and shutil.which("cc"), "needs a pseudo-terminal and cc")
class TestStoppedDuringAGrademe(PseudoTerminalTest):
	"""SIGHUP or SIGTERM while the program of the student sleeps: nothing of it stays."""

	def start(self, mode):
		"""tests/signal_driver.py grading in `mode`; return the pids of the program and of its child."""
		self.launch(sys.executable, [sys.executable, "-m", "tests.signal_driver", mode, str(self.folder)], cwd=ROOT)
		pids = self.folder / "pids"
		deadline = time.monotonic() + 20
		while not pids.exists() and time.monotonic() < deadline:
			self.read_screen()
		self.assertTrue(pids.exists(), "the program never started:\n" + self.shown())
		program, child = map(int, pids.read_text(encoding="utf-8").split())
		self.addCleanup(stop_if_alive, program)
		self.addCleanup(stop_if_alive, child)
		return program, child

	def check_stopped(self, program, child, code):
		# The driver gives 42pal a long grace: this is the end it makes by itself.
		self.assertEqual(self.exit_code(), code, self.shown())
		self.assertTrue(gone_within(program, seconds=1), f"the program {program} is still running")
		self.assertTrue(gone_within(child, seconds=1), f"its child {child} is still running")
		self.assertNotIn(b"Traceback", self.screen)
		# The grademe stopped this way never counts: no KO, no grade.
		session = json.loads((self.folder / ".42pal" / "session.json").read_text(encoding="utf-8"))
		self.assertEqual((session["attempts"], session["failures"]), (0, 0))
		self.assertFalse((self.folder / ".42pal" / "grades.json").exists())

	def test_terminal_closed_in_the_text_shell(self):
		program, child = self.start("plain")
		self.close_terminal()
		self.check_stopped(program, child, 128 + signal.SIGHUP)

	def test_sigterm_in_the_text_shell(self):
		program, child = self.start("plain")
		os.kill(self.pid, signal.SIGTERM)
		self.check_stopped(program, child, 128 + signal.SIGTERM)

	def test_terminal_closed_in_the_full_screen(self):
		program, child = self.start("full")
		self.close_terminal()
		self.check_stopped(program, child, 128 + signal.SIGHUP)

	def test_sigterm_in_the_full_screen(self):
		program, child = self.start("full")
		os.kill(self.pid, signal.SIGTERM)
		self.check_stopped(program, child, 128 + signal.SIGTERM)
		# The terminal is given back: out of the full screen, the cursor shown.
		self.assertIn(b"\x1b[?1049l", self.screen)
		self.assertIn(b"\x1b[?25h", self.screen)

@unittest.skipUnless(hasattr(os, "fork"), "needs a pseudo-terminal (Linux, macOS)")
class TestStoppedOutsideAGrademe(PseudoTerminalTest):
	"""./42pal itself, stopped at its prompt: it ends cleanly, the exam kept to be resumed."""

	# As in tests/test_cli.py TestRealTerminal: the Exam Rank 02, at its prompt.
	TO_THE_PROMPT = [("login:", ""), ("password:", "x"), ("choice:", "2"), ("Exam:", "1"), ("Mode:", ""),
		("level:", ""), ("examshell>", "")]

	def at_the_prompt(self):
		self.launch(str(ROOT / "42pal"), ["42pal", "--plain"])
		for prompt, answer in self.TO_THE_PROMPT:
			self.wait_for(prompt)
			os.write(self.fd, answer.encode() + b"\r")
		self.wait_for("examshell>")

	def saved_exam(self):
		return json.loads((self.folder / ".42pal" / "session.json").read_text(encoding="utf-8"))["exam"]

	def test_terminal_closed_at_the_prompt(self):
		self.at_the_prompt()
		self.close_terminal()
		self.assertEqual(self.exit_code(), 128 + signal.SIGHUP)
		self.assertEqual(self.saved_exam(), "rank02")

	def test_sigterm_at_the_prompt(self):
		self.at_the_prompt()
		os.kill(self.pid, signal.SIGTERM)
		self.assertEqual(self.exit_code(), 128 + signal.SIGTERM, self.shown())
		self.assertNotIn(b"Traceback", self.screen)
		self.assertEqual(self.saved_exam(), "rank02")

	def test_ctrl_c_at_the_prompt_as_before(self):
		self.at_the_prompt()
		os.write(self.fd, b"\x03")
		self.assertEqual(self.exit_code(), 130, self.shown())
		self.assertIn("Exam stopped (Ctrl-C): run ./42pal again to resume it.", self.shown())
		self.assertNotIn(b"Traceback", self.screen)
		self.assertEqual(self.saved_exam(), "rank02")

	def test_sigterm_in_the_full_screen_gives_the_terminal_back(self):
		self.launch(str(ROOT / "42pal"), ["42pal"])
		self.wait_for("login")
		os.kill(self.pid, signal.SIGTERM)
		self.assertEqual(self.exit_code(), 128 + signal.SIGTERM, self.shown())
		self.assertNotIn(b"Traceback", self.screen)
		self.assertIn(b"\x1b[?1049l", self.screen)

	def test_terminal_closed_in_the_full_screen(self):
		self.launch(str(ROOT / "42pal"), ["42pal"])
		self.wait_for("login")
		self.close_terminal()
		self.assertEqual(self.exit_code(), 128 + signal.SIGHUP)

	def test_a_signal_in_a_handler_of_the_full_screen(self):
		"""On a slow machine the signal comes while textual runs a handler (a task), not while it waits."""
		for name in ("TERM", "HUP"):
			with self.subTest(name):
				self.screen = b""
				self.launch(sys.executable, [sys.executable, "-m", "tests.signal_driver", "handler", str(self.folder),
					name], cwd=ROOT)
				self.assertEqual(self.exit_code(seconds=15), 128 + signal.Signals["SIG" + name], self.shown())
				self.assertNotIn(b"Traceback", self.screen)
				self.assertNotIn(b"never retrieved", self.screen)
				self.assertIn(b"\x1b[?1049l", self.screen)
				os.close(self.fd)

	def test_sigterm_while_the_visualizer_runs(self):
		"""The visualizer of a tester runs on the terminal of 42pal, in its process group: SIGTERM kills it too, at once."""
		self.launch(sys.executable, [sys.executable, "-m", "tests.signal_driver", "visualizer", str(self.folder)],
			cwd=ROOT)
		pids = self.folder / "pids"
		deadline = time.monotonic() + 20
		while not pids.exists() and time.monotonic() < deadline:
			self.read_screen()
		self.assertTrue(pids.exists(), "the visualizer never started:\n" + self.shown())
		visualizer = int(pids.read_text(encoding="utf-8"))
		self.addCleanup(stop_if_alive, visualizer)
		os.kill(self.pid, signal.SIGTERM)
		# The driver gives 42pal a grace of 60 s: this is the end it makes by itself.
		self.assertEqual(self.exit_code(), 128 + signal.SIGTERM, self.shown())
		self.assertTrue(gone_within(visualizer, seconds=1), f"the visualizer {visualizer} is still running")
		self.assertNotIn(b"Traceback", self.screen)
		self.assertIn(b"\x1b[?1049l", self.screen)
		# Killed in raw mode, the visualizer could not put the terminal back: 42pal did, echo and lines as before.
		modes = int((self.folder / "modes").read_text(encoding="utf-8"))
		self.assertEqual(modes & (termios.ECHO | termios.ICANON), termios.ECHO | termios.ICANON)

class DriverTest(unittest.TestCase):
	"""tests/signal_driver.py in a mode that needs no terminal, HOME in a temporary folder."""

	def setUp(self):
		tmp = tempfile.TemporaryDirectory()
		self.addCleanup(tmp.cleanup)
		self.folder = Path(tmp.name)

	def start(self, *args):
		"""Start the driver; return it and the pids it writes in <folder>/pids."""
		env = dict(os.environ, HOME=str(self.folder), PAL42_NO_UPDATE="1")
		process = subprocess.Popen([sys.executable, "-m", "tests.signal_driver", args[0], str(self.folder), *args[1:]],
			cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, preexec_fn=default_signals)
		self.addCleanup(process.communicate)
		self.addCleanup(stop_if_alive, process.pid)
		pids = self.folder / "pids"
		deadline = time.monotonic() + 20
		while not pids.exists() and process.poll() is None and time.monotonic() < deadline:
			time.sleep(0.01)
		self.assertTrue(pids.exists(), "nothing started")
		started = [int(pid) for pid in pids.read_text(encoding="utf-8").split()]
		for pid in started:
			self.addCleanup(stop_if_alive, pid)
		return process, started

	def assertStopped(self, process, started, code):
		self.assertEqual(process.wait(timeout=10), code, process.stderr.read().decode(errors="replace"))
		for pid in started:
			self.assertTrue(gone_within(pid, seconds=1), f"{pid} is still running")

@unittest.skipUnless(hasattr(signal, "pthread_kill"), "needs pthread_kill")
class TestStoppedWhileAProgramStarts(DriverTest):
	"""A signal in the instant between the start of a program and its record, with another thread alive.

	The kernel gives a signal to any thread that does not block it; Python
	runs the handler in the main thread, at its next instruction, wherever
	it is: in the text shell, the spinner of the grademe is that other thread.
	"""

	def test_sigterm_to_the_main_thread(self):
		process, started = self.start("start", "main", "TERM")
		self.assertStopped(process, started, 128 + signal.SIGTERM)

	def test_sigterm_to_another_thread(self):
		process, started = self.start("start", "thread", "TERM")
		self.assertStopped(process, started, 128 + signal.SIGTERM)

	def test_ctrl_c_to_another_thread(self):
		process, started = self.start("start", "thread", "INT")
		self.assertStopped(process, started, 130)

class TestATesterInAThread(DriverTest):
	"""The full-screen Testers screen runs the tester in a thread: SIGTERM stops it too, with what it started."""

	def test_sigterm(self):
		process, started = self.start("tester")
		self.assertEqual(len(started), 2)
		os.kill(process.pid, signal.SIGTERM)
		self.assertStopped(process, started, 128 + signal.SIGTERM)

class TestStoppedInAnAsyncioTask(unittest.TestCase):
	"""The full screen runs the handlers of textual in asyncio tasks: a signal there is raised by the loop, after the step."""

	def test_the_task_ends_by_itself_and_the_loop_raises(self):
		steps, tasks = [], []

		async def handler():
			base.interrupt(SystemExit(143))
			# The step goes on: the task never holds the exception, asyncio has nothing to print.
			steps.append("after")

		async def app():
			tasks.append(asyncio.ensure_future(handler()))
			await asyncio.sleep(10)

		with self.assertRaises(SystemExit) as raised:
			asyncio.run(app())
		self.assertEqual(raised.exception.code, 143)
		self.assertEqual(steps, ["after"])
		self.assertTrue(tasks[0].done())
		self.assertIsNone(tasks[0].exception())

	def test_out_of_a_task_it_is_raised_at_once(self):
		"""The text shell has no loop; a loop that waits, or runs a callback, raises it out of itself as well."""
		with self.assertRaises(KeyboardInterrupt):
			base.interrupt(KeyboardInterrupt())
		loop = asyncio.new_event_loop()
		self.addCleanup(loop.close)
		loop.call_soon(base.interrupt, KeyboardInterrupt())
		with self.assertRaises(KeyboardInterrupt):
			loop.run_forever()

class TestAProgramInTheGroupOf42pal(unittest.TestCase):
	"""run_program(session=False), for the visualizer of a tester: it keeps the terminal, stop_programs kills it all the same."""

	def setUp(self):
		self.addCleanup(setattr, base, "_stopping", False)

	def test_it_ends_by_itself(self):
		self.assertEqual(base.run_program(["sh", "-c", "exit 3"], lambda process: process.wait(), session=False), 3)
		self.assertEqual(base._in_our_group, set())

	def test_stop_programs_kills_it_alone(self):
		started, ended = [], []

		def use(process):
			started.append(process.pid)
			return process.wait()

		def visualize():
			try:
				ended.append(base.run_program(["sleep", "60"], use, session=False))
			except base.Stopped:
				ended.append("Stopped")

		thread = threading.Thread(target=visualize)
		thread.start()
		deadline = time.monotonic() + 10
		while not started and time.monotonic() < deadline:
			time.sleep(0.01)
		self.addCleanup(stop_if_alive, started[0])
		# No session of its own: the group of the tests, which stop_programs leaves alone.
		self.assertEqual(os.getpgid(started[0]), os.getpgrp())
		base.stop_programs()
		thread.join(timeout=5)
		self.assertEqual(ended, ["Stopped"])
		self.assertTrue(gone_within(started[0], seconds=1), f"{started[0]} is still running")
		self.assertEqual(base._in_our_group, set())

class TestTheEndAfterTheSignal(unittest.TestCase):
	"""stop_on_signals: 42pal ends, even if something of it goes on."""

	# A thread that goes on 30 s (not a daemon: Python waits for it at the end).
	GOES_ON = ("import sys, threading, time; from pal42.__main__ import stop_on_signals; "
		"stop_on_signals(grace={grace}); threading.Thread(target=time.sleep, args=(30,)).start(); "
		"print('ready', flush=True); time.sleep(30)")

	def start(self, grace, before=default_signals):
		process = subprocess.Popen([sys.executable, "-c", self.GOES_ON.format(grace=grace)], cwd=ROOT,
			stdout=subprocess.PIPE, stderr=subprocess.PIPE, preexec_fn=before)
		self.addCleanup(process.communicate)
		self.addCleanup(stop_if_alive, process.pid)
		self.assertEqual(process.stdout.readline(), b"ready\n")
		return process

	def test_ended_after_the_grace(self):
		process = self.start(grace=0.5)
		started = time.monotonic()
		process.send_signal(signal.SIGTERM)
		self.assertEqual(process.wait(timeout=10), 128 + signal.SIGTERM)
		self.assertLess(time.monotonic() - started, 5)

	def test_a_sighup_ignored_by_nohup_stays_ignored(self):
		"""nohup ./42pal: whoever started it asked for it to outlive its terminal."""
		def nohup():
			default_signals()
			signal.signal(signal.SIGHUP, signal.SIG_IGN)

		process = self.start(grace=0.5, before=nohup)
		process.send_signal(signal.SIGHUP)
		time.sleep(1)
		self.assertIsNone(process.poll())
		process.send_signal(signal.SIGTERM)
		self.assertEqual(process.wait(timeout=10), 128 + signal.SIGTERM)

	def test_a_stop_lost_on_its_way_out_still_gives_its_exit_code(self):
		"""./42pal itself: a SystemExit of the handler lost on its way (the very end of the full screen) is not an exit 0."""
		lost = ("import runpy, signal\n"
			"import pal42.cli.shell\n"
			"def lost(full_screen, update_check):\n"
			"\ttry:\n"
			"\t\tsignal.raise_signal(signal.SIGTERM)\n"
			"\texcept SystemExit:\n"
			"\t\tpass\n"
			"\treturn 0\n"
			"pal42.cli.shell.main = lost\n"
			"runpy.run_module('pal42', run_name='__main__')\n")
		with tempfile.TemporaryDirectory() as home:
			result = subprocess.run([sys.executable, "-c", lost], cwd=ROOT, capture_output=True, text=True, timeout=30,
				stdin=subprocess.DEVNULL, env=dict(os.environ, HOME=home, PAL42_NO_UPDATE="1"), preexec_fn=default_signals)
		self.assertEqual(result.returncode, 128 + signal.SIGTERM, result.stderr)
		self.assertNotIn("Traceback", result.stderr)

	def test_a_second_signal_ends_it_at_once(self):
		process = self.start(grace=60)
		process.send_signal(signal.SIGTERM)
		time.sleep(0.3)
		self.assertIsNone(process.poll())
		process.send_signal(signal.SIGHUP)
		self.assertEqual(process.wait(timeout=5), 128 + signal.SIGHUP)

if __name__ == "__main__":
	unittest.main()
