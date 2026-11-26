"""Tests of pal42.runners.base: running a student's program, whatever happens to 42pal.

Run all the tests from the project root with: python3 -m unittest -v
"""

import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from pal42.runners.base import run_command
from tests.test_runner_c import gone_within, stop_if_alive

ROOT = Path(__file__).resolve().parent.parent

class TestStopped(unittest.TestCase):
	"""run_command never leaves the student's program running."""

	def test_ctrl_c_during_a_test_stops_the_program(self):
		"""Ctrl-C while the program runs: 42pal stops, the program too."""
		started = []
		wait = subprocess.Popen.wait

		def interrupted(process, timeout=None):
			# The first wait (with the timeout) is where Ctrl-C lands.
			if timeout is not None:
				started.append(process.pid)
				raise KeyboardInterrupt
			return wait(process)

		with mock.patch.object(subprocess.Popen, "wait", interrupted):
			with self.assertRaises(KeyboardInterrupt):
				run_command(["sleep", "83.25"], timeout=10)
		self.addCleanup(stop_if_alive, started[0])
		self.assertTrue(gone_within(started[0], seconds=2), f"sleep {started[0]} is still running")

	def test_an_error_during_a_test_stops_the_program(self):
		"""Any other error while waiting: the program is stopped as well."""
		started = []
		wait = subprocess.Popen.wait

		def failing(process, timeout=None):
			if timeout is not None:
				started.append(process.pid)
				raise RuntimeError("42pal failed")
			return wait(process)

		with mock.patch.object(subprocess.Popen, "wait", failing):
			with self.assertRaises(RuntimeError):
				run_command(["sleep", "83.25"], timeout=10)
		self.addCleanup(stop_if_alive, started[0])
		self.assertTrue(gone_within(started[0], seconds=2), f"sleep {started[0]} is still running")

	def test_the_program_gets_a_cpu_limit_just_above_its_timeout(self):
		"""About timeout + 1 s of computing: never reached before the timeout itself."""
		code = "import resource; print(resource.getrlimit(resource.RLIMIT_CPU))"
		result = run_command([sys.executable, "-c", code], timeout=2.5)
		self.assertEqual(result.stdout, b"(4, 4)\n")
		result = run_command([sys.executable, "-c", code], timeout=30)
		self.assertEqual(result.stdout, b"(31, 31)\n")

	def test_a_loop_stops_by_itself_when_42pal_is_killed(self):
		"""42pal killed outright (its terminal closed): no finally, the CPU limit stops the loop."""
		with tempfile.TemporaryDirectory() as tmp:
			pid_file = Path(tmp) / "pid"
			loop = f"import os; open({str(pid_file)!r}, 'w').write(str(os.getpid()))\nwhile True: pass"
			pal = subprocess.Popen([sys.executable, "-c",
				f"from pal42.runners.base import run_command; run_command([{sys.executable!r}, '-c', {loop!r}], timeout=1)"],
				cwd=ROOT)
			self.addCleanup(pal.wait)
			self.addCleanup(stop_if_alive, pal.pid)
			child = wait_for_pid(pid_file, seconds=10)
			self.assertIsNotNone(child, "the loop never started")
			self.addCleanup(stop_if_alive, child)
			# SIGKILL: 42pal cannot clean up anything.
			pal.kill()
			# The limit is 2 s of computing: the loop is gone soon after.
			self.assertTrue(gone_within(child, seconds=10), f"the loop {child} is still running")

def wait_for_pid(path, seconds):
	"""The number a program wrote in `path` once started, or None after `seconds`."""
	deadline = time.monotonic() + seconds
	while time.monotonic() < deadline:
		try:
			return int(path.read_text(encoding="utf-8"))
		except (OSError, ValueError):
			time.sleep(0.05)
	return None

class TestFolder(unittest.TestCase):
	"""The student's program runs in the folder it is given."""

	def test_the_program_runs_in_the_folder_given(self):
		"""What it writes lands there, not where 42pal was started."""
		with tempfile.TemporaryDirectory() as tmp:
			result = run_command([sys.executable, "-c", "import os; print(os.getcwd())"], cwd=tmp)
			self.assertEqual(result.stdout.decode().strip(), str(Path(tmp).resolve()))

if __name__ == "__main__":
	unittest.main()
