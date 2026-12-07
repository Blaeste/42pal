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
from tests.helpers import SuitePython, wait_until_reading
from tests.signal_driver import VISUALIZER_SHOWN
from tests.test_runner_c import gone_within, stop_if_alive

ROOT = Path(__file__).resolve().parent.parent

# ./42pal runs the python3 first in PATH: the one of the tests (tests/helpers.py).
SUITE_PYTHON = SuitePython()

def setUpModule():
	SUITE_PYTHON.start()

def tearDownModule():
	SUITE_PYTHON.stop()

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
			if cwd:
				os.chdir(cwd)
			os.execve(path, argv, SUITE_PYTHON.environ(HOME=str(self.folder), PAL42_NO_UPDATE="1"))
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
		# Waiting for a key: a signal now is not lost between the prompt and that wait.
		wait_until_reading(self.pid)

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

@unittest.skipUnless(hasattr(os, "fork") and shutil.which("bash"), "needs a pseudo-terminal and bash")
class TestTheVisualizer(PseudoTerminalTest):
	"""The visualizer of a tester runs on the terminal of 42pal, as a job: it has the keyboard, then 42pal again.

	As a job of a shell: in a process group of its own, in the foreground of
	the terminal, so that 42pal can kill it with all it started (the
	program of the student, make), and never kills itself.
	"""

	def start(self, kind, job=True):
		"""The full screen and the fake visualizer `kind` (tests/signal_driver.py); return the pid of 42pal and theirs.

		job: 42pal is a job of bash with job control, as from a real
		terminal; otherwise it leads the session of the pseudo-terminal
		(its end then sends SIGHUP to what is in the foreground).
		"""
		argv = [sys.executable, "-m", "tests.signal_driver", "visualizer", str(self.folder), kind]
		if job:
			# exit $?: bash must not become the last command (exec), 42pal would lead the session.
			argv = ["bash", "-c", 'set -m; "$@"; exit $?', "bash", *argv]
		self.launch(shutil.which(argv[0]), argv, cwd=ROOT)
		pids = self.folder / "pids"
		deadline = time.monotonic() + 20
		while not pids.exists() and time.monotonic() < deadline:
			self.read_screen()
		self.assertTrue(pids.exists(), "the visualizer never started:\n" + self.shown())
		started = [int(pid) for pid in pids.read_text(encoding="utf-8").split()]
		pal = int((self.folder / "pal").read_text(encoding="utf-8"))
		for pid in (pal, *started):
			self.addCleanup(stop_if_alive, pid)
		return pal, started

	def assertStopped(self, started, code):
		# The driver gives 42pal a grace of 60 s: this is the end it makes by itself.
		ended = self.exit_code()
		if ended is None:
			self.fail(f"42pal still runs 5 s after the signal:\n{self.stacks()}\n{self.shown()}")
		self.assertEqual(ended, code, self.shown())
		for pid in started:
			self.assertTrue(gone_within(pid, seconds=1), f"{pid} is still running")
		self.assertNotIn(b"Traceback", self.screen)
		if self.fd is None:
			# The terminal closed: no modes left to see.
			return
		# Killed in raw mode, the visualizer could not put the terminal back: 42pal did, echo and lines as before.
		modes = int((self.folder / "modes").read_text(encoding="utf-8"))
		self.assertEqual(modes & (termios.ECHO | termios.ICANON), termios.ECHO | termios.ICANON)

	def stacks(self):
		"""The stacks of all the threads of 42pal, still running: the driver writes them on SIGUSR1."""
		pal = int((self.folder / "pal").read_text(encoding="utf-8"))
		stacks = self.folder / "stacks"
		try:
			os.kill(pal, signal.SIGUSR1)
		except ProcessLookupError:
			return "(42pal ended meanwhile: no stacks)"
		deadline = time.monotonic() + 3
		while not stacks.stat().st_size and time.monotonic() < deadline:
			# Read on: 42pal could be stuck writing to a full terminal.
			self.read_screen()
		# Written in one go by the handler: a moment for it to end.
		time.sleep(0.2)
		return stacks.read_text(encoding="utf-8") or "(no stacks written)"

	def assertScreenBack(self):
		"""After the visualizer killed in its alternate screen: the screen of the shell, the mouse off, the cursor shown."""
		shown = self.screen.find(VISUALIZER_SHOWN)
		self.assertNotEqual(shown, -1, "the visualizer never showed its screen:\n" + self.shown())
		for mode in (b"\x1b[?1049l", b"\x1b[?1000l", b"\x1b[?25h"):
			self.assertIn(mode, self.screen[shown:], f"{mode} never came after the visualizer:\n" + self.shown())

	def test_sigterm_kills_the_visualizer_and_what_it_started(self):
		"""Its child, the program of the student, has a timeout only the visualizer counts: it must not outlive it."""
		pal, started = self.start("sleeps")
		os.kill(pal, signal.SIGTERM)
		self.assertStopped(started, 128 + signal.SIGTERM)
		self.assertScreenBack()

	def test_sigterm_with_42pal_leading_the_session(self):
		pal, started = self.start("sleeps", job=False)
		os.kill(pal, signal.SIGTERM)
		self.assertStopped(started, 128 + signal.SIGTERM)
		self.assertScreenBack()

	def test_sighup_kills_the_visualizer_and_what_it_started(self):
		"""The terminal closed, bash sends SIGHUP to its jobs: 42pal, never the visualizer, which is not one."""
		pal, started = self.start("sleeps")
		os.kill(pal, signal.SIGHUP)
		self.assertStopped(started, 128 + signal.SIGHUP)
		self.assertScreenBack()

	def test_terminal_closed_with_42pal_leading_the_session(self):
		"""The kernel sends SIGHUP to 42pal alone, the leader: the visualizer in the foreground goes with it."""
		pal, started = self.start("sleeps", job=False)
		self.close_terminal()
		self.assertStopped(started, 128 + signal.SIGHUP)

	def test_the_visualizer_has_the_keyboard_then_42pal_again(self):
		"""It reads the terminal (no SIGTTIN); after it, 42pal takes the terminal back (no SIGTTOU) and its screen."""
		pal, started = self.start("reads")
		start = len(self.screen)
		os.write(self.fd, b"k")
		key = self.folder / "pids.key"
		deadline = time.monotonic() + 10
		while not key.exists() and time.monotonic() < deadline:
			self.read_screen()
		self.assertEqual(key.read_text(encoding="utf-8"), "k")
		self.assertTrue(gone_within(started[0], seconds=5), "the visualizer did not end")
		# The screen comes back: the full screen entered again.
		deadline = time.monotonic() + 10
		while b"\x1b[?1049h" not in self.screen[start:] and time.monotonic() < deadline:
			self.read_screen()
		self.assertIn(b"\x1b[?1049h", self.screen[start:], self.shown())
		# Alive, never stopped (SIGTTOU): it handles a signal at once.
		os.kill(pal, signal.SIGTERM)
		self.assertStopped([pal], 128 + signal.SIGTERM)

	def test_ctrl_c_ends_the_visualizer_not_42pal(self):
		"""As in a shell: Ctrl-C goes to the job in the foreground, the visualizer, and 42pal shows its screen again."""
		pal, started = self.start("cooked")
		start = len(self.screen)
		os.write(self.fd, b"\x03")
		for pid in started:
			self.assertTrue(gone_within(pid, seconds=5), f"{pid} is still running")
		deadline = time.monotonic() + 10
		while b"\x1b[?1049h" not in self.screen[start:] and time.monotonic() < deadline:
			self.read_screen()
		self.assertIn(b"\x1b[?1049h", self.screen[start:], self.shown())
		self.assertIsNone(self.exit_code(seconds=0.5), "42pal ended with Ctrl-C:\n" + self.shown())
		os.kill(pal, signal.SIGTERM)
		self.assertStopped([pal], 128 + signal.SIGTERM)

@unittest.skipUnless(hasattr(os, "fork"), "needs a pseudo-terminal (Linux, macOS)")
class TestTheWatchdog(PseudoTerminalTest):
	"""42pal that does not end within its grace after the signal: the watchdog ends it (os._exit)."""

	def stuck(self, *grace):
		"""tests/signal_driver.py stuck: the full screen, stuck after SIGTERM in a step of textual."""
		self.launch(sys.executable, [sys.executable, "-m", "tests.signal_driver", "stuck", str(self.folder), *grace],
			cwd=ROOT)

	def assertTerminalBack(self, code):
		self.assertEqual(self.exit_code(seconds=15), code, self.shown())
		self.assertNotIn(b"Traceback", self.screen)
		entered = self.screen.rfind(b"\x1b[?1049h")
		self.assertNotEqual(entered, -1, "the full screen never started:\n" + self.shown())
		for mode in (b"\x1b[?1049l", b"\x1b[?1000l", b"\x1b[?25h"):
			self.assertIn(mode, self.screen[entered:], f"{mode} never came after the full screen:\n" + self.shown())
		# Echo and lines as before: read on the terminal itself, 42pal gone.
		terminal = os.open((self.folder / "tty").read_text(encoding="utf-8"), os.O_RDWR | os.O_NOCTTY)
		try:
			modes = termios.tcgetattr(terminal)[3]
		finally:
			os.close(terminal)
		self.assertEqual(modes & (termios.ECHO | termios.ICANON), termios.ECHO | termios.ICANON)

	def test_the_terminal_given_back_from_the_full_screen(self):
		"""textual never gives the terminal back then: the watchdog does, as the shell needs it."""
		self.stuck()
		self.assertTerminalBack(128 + signal.SIGTERM)

	def test_a_second_signal_gives_it_back_too(self):
		"""A second signal ends 42pal at once, without waiting for the grace (60 s here)."""
		self.stuck("60")
		signalled = self.folder / "signalled"
		deadline = time.monotonic() + 15
		while not signalled.exists() and time.monotonic() < deadline:
			self.read_screen()
		self.assertTrue(signalled.exists(), "the full screen never got the first signal:\n" + self.shown())
		os.kill(self.pid, signal.SIGHUP)
		self.assertTerminalBack(128 + signal.SIGHUP)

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

class TestAJob(unittest.TestCase):
	"""wait_job, for the visualizer run in the foreground of the terminal (the tests of TestTheVisualizer)."""

	@unittest.skipUnless(hasattr(os, "waitid"), "needs os.waitid")
	def test_a_job_stopped_by_ctrl_z_is_continued(self):
		"""Stopped, it waits for a terminal 42pal cannot take: continued, it goes on to its end."""
		process = subprocess.Popen(["sh", "-c", "kill -STOP $$; exit 7"], start_new_session=True)
		self.addCleanup(process.wait)
		self.addCleanup(stop_if_alive, process.pid)
		ended = []
		thread = threading.Thread(target=lambda: ended.append(base.wait_job(process)), daemon=True)
		thread.start()
		thread.join(timeout=10)
		self.assertEqual(ended, [7])
		self.assertEqual(process.returncode, 7)

	def test_its_group_then_the_preexec_fn_of_the_caller(self):
		"""Python 3.10, without process_group: a preexec_fn given to run_program(terminal=) still runs, after the group."""
		with tempfile.TemporaryDirectory() as folder:
			start = base._own_group_then(lambda: os.chdir(folder))
			shown = subprocess.run([sys.executable, "-c", "import os; print(os.getpgrp() == os.getpid(), os.getcwd())"],
				preexec_fn=start, capture_output=True, text=True, check=True).stdout.split()
			self.assertEqual(shown, ["True", os.path.realpath(folder)])

@unittest.skipUnless(hasattr(os, "fork"), "needs a pseudo-terminal (Linux, macOS)")
class TestAJobOnTheTerminal(PseudoTerminalTest):
	"""run_program(terminal=), from a process whose terminal it is: the visualizer of a tester, without textual."""

	# run_program with the preexec_fn of a caller, which goes to <folder>; the job writes in <folder>/job its
	# folder, if it leads its group, and if its group is the foreground of the terminal.
	JOB = r"""
import os, sys
from pal42.runners import base
folder = sys.argv[1]
show = ("import os, sys; open(sys.argv[1] + '/job', 'w').write("
	"f'{os.getcwd()} {os.getpgrp() == os.getpid()} {os.tcgetpgrp(0) == os.getpgrp()}')")
sys.exit(base.run_program([sys.executable, "-c", show, folder], base.wait_job, terminal=0,
	preexec_fn=lambda: os.chdir(folder)))
"""

	def test_the_preexec_fn_of_the_caller_runs_too(self):
		"""Python 3.10 makes the group with a preexec_fn of its own: the one of the caller runs after it."""
		self.launch(sys.executable, [sys.executable, "-c", self.JOB, str(self.folder)], cwd=ROOT)
		self.assertEqual(self.exit_code(seconds=15), 0, self.shown())
		job = (self.folder / "job").read_text(encoding="utf-8")
		self.assertEqual(job, f"{os.path.realpath(self.folder)} True True")

class TestGiveTheTerminalBack(unittest.TestCase):
	"""give_terminal_back: the end of a full screen, written where textual draws."""

	def test_nothing_on_an_output_that_is_not_a_terminal(self):
		"""./42pal 2>file: no full screen was drawn there, no escape sequence goes in the file."""
		read, write = os.pipe()
		try:
			base.give_terminal_back(write)
			os.close(write)
			write = None
			self.assertEqual(os.read(read, 1000), b"")
		finally:
			os.close(read)
			if write is not None:
				os.close(write)

	@unittest.skipUnless(hasattr(os, "openpty"), "needs a pseudo-terminal")
	def test_on_a_terminal(self):
		main, terminal = os.openpty()
		try:
			base.give_terminal_back(terminal)
			shown = b""
			while select.select([main], [], [], 0.5)[0] and len(shown) < len(base.TERMINAL_BACK):
				shown += os.read(main, 1000)
			self.assertEqual(shown, base.TERMINAL_BACK)
		finally:
			os.close(main)
			os.close(terminal)

@unittest.skipUnless(hasattr(os, "fork"), "needs a pseudo-terminal (Linux, macOS)")
class TestGiveTheTerminalBackFromTheBackground(PseudoTerminalTest):
	"""The watchdog may give the terminal back from its background: the visualizer kept the foreground."""

	# The session leader of the terminal sets tostop (stty tostop: a job in the background that writes is
	# stopped), then starts a job in the background of the terminal: in a group of its own, its parent in
	# the session (an orphaned group would get EIO, not a stop). The job gives the terminal back; the leader
	# ends with 0 if it ended, 1 if the system stopped it (SIGTTOU), 2 if it still runs.
	BACKGROUND = r"""
import os, signal, sys, termios, time
from pal42.runners import base
modes = termios.tcgetattr(0)
modes[3] |= termios.TOSTOP
termios.tcsetattr(0, termios.TCSANOW, modes)
job = os.fork()
if job == 0:
	os.setpgid(0, 0)
	base.give_terminal_back(1)
	os._exit(0)
deadline = time.monotonic() + 5
while time.monotonic() < deadline:
	done, status = os.waitpid(job, os.WNOHANG | os.WUNTRACED)
	if done:
		break
	time.sleep(0.01)
else:
	status = None
if status is None or os.WIFSTOPPED(status):
	os.kill(job, signal.SIGKILL)
	os.waitpid(job, 0)
sys.exit(2 if status is None else 1 if os.WIFSTOPPED(status) else os.waitstatus_to_exitcode(status))
"""

	def test_with_tostop_it_is_written_not_stopped(self):
		"""Stopped, the watchdog would never end 42pal: SIGTTOU blocked, the write goes through."""
		self.launch(sys.executable, [sys.executable, "-c", self.BACKGROUND], cwd=ROOT)
		self.assertEqual(self.exit_code(seconds=15), 0, "the job was stopped (1) or still runs (2):\n" + self.shown())
		self.assertIn(base.TERMINAL_BACK, self.screen)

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
