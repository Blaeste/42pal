"""What all the runners share, whatever the language."""

import math
import os
import resource
import signal
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

@dataclass(frozen=True)
class CompileResult:
	"""The result of a compilation.

	ok tells whether it worked, output is what the compiler printed (errors
	and warnings), and binary is the program built, or None if it failed.
	objects are the compiled student files (.o), without any test main.
	"""
	ok: bool
	output: str
	binary: Path | None
	objects: tuple[Path, ...] = ()

@dataclass(frozen=True)
class RunResult:
	"""What happened when the student's program ran on one test.

	stdout is what it printed (bytes, as a program prints them), exit_code
	its exit code if it ended by itself, signal the name of the signal that
	killed it ("SIGSEGV"...), and timed_out tells whether it took too long.
	"""
	stdout: bytes
	exit_code: int | None
	signal: str | None
	timed_out: bool

# Seconds a program may run on one test before it is stopped.
DEFAULT_TIMEOUT = 5.0
# Bytes a program may print on one test: past this, the system stops it
# (signal SIGXFSZ), so that printing forever cannot fill the memory.
MAX_OUTPUT = 1_000_000

# The signals that stop 42pal: Ctrl-C, its terminal closed, kill.
STOP_SIGNALS = {signal.SIGINT, signal.SIGHUP, signal.SIGTERM}
# The process groups of the student programs running now, in any thread.
_running = set()
# True once 42pal is being stopped: no student program runs any more.
_stopping = False

class Stopped(BaseException):
	"""42pal is being stopped (its terminal closed, SIGTERM): the test cannot run, nor count.

	A BaseException, like SystemExit: the net of the internal errors (except
	Exception) lets it through, and the grademe it stops never counts.
	"""

def stop_programs():
	"""Kill the student programs running now, in any thread, and refuse the next ones.

	For the handler of SIGHUP and SIGTERM (pal42/__main__.py). The thread
	that grades in full screen then gets Stopped from run_command: no result
	comes from a program killed this way.
	"""
	global _stopping
	_stopping = True
	for group in list(_running):
		_stop_group(group)

def run_command(argv, stdin="", timeout=DEFAULT_TIMEOUT, max_output=MAX_OUTPUT, cwd=None):
	"""Run `argv` with `stdin` as its standard input, in the folder `cwd`; return a RunResult.

	The input and output go through temporary files, not pipes: we wait for
	the program itself, so a child that keeps a pipe open cannot block us.
	The program runs in its own process group (start_new_session), and the
	whole group is stopped at the end: no child started with fork() is left
	running, whether the program ended by itself or timed out, or 42pal was
	stopped meanwhile (Ctrl-C, an error, its terminal closed, SIGTERM: see
	stop_programs). If 42pal is killed outright (SIGKILL), nothing of it runs
	any more: the program then stops on its own after about `timeout` + 1 s
	of computing (RLIMIT_CPU), more than a test may take, so the limit never
	cuts a test short. Raises Stopped once 42pal is being stopped.
	"""
	cpu = math.ceil(timeout) + 1
	# The signal mask of this thread, given back to the program before it starts.
	mask = signal.pthread_sigmask(signal.SIG_BLOCK, ())

	def limits():
		"""Runs in the child just before the program starts."""
		signal.pthread_sigmask(signal.SIG_SETMASK, mask)
		resource.setrlimit(resource.RLIMIT_FSIZE, (max_output, max_output))
		resource.setrlimit(resource.RLIMIT_CPU, (cpu, cpu))

	with tempfile.TemporaryFile() as stdin_file, tempfile.TemporaryFile() as stdout_file:
		stdin_file.write(stdin.encode())
		stdin_file.seek(0)
		# No stop signal between the start of the program and its place in
		# _running: else nothing would know it is there, to kill it.
		try:
			signal.pthread_sigmask(signal.SIG_BLOCK, STOP_SIGNALS)
			process = subprocess.Popen(
				argv, stdin=stdin_file, stdout=stdout_file, stderr=subprocess.DEVNULL, cwd=cwd,
				start_new_session=True, preexec_fn=limits,
			)
		except BaseException:
			signal.pthread_sigmask(signal.SIG_SETMASK, mask)
			raise
		_running.add(process.pid)
		try:
			# A signal that came meanwhile is handled here, in the try.
			signal.pthread_sigmask(signal.SIG_SETMASK, mask)
			# Read after _running.add, never before: stop_programs sets
			# _stopping, then kills what is in _running. One sees the other.
			if not _stopping:
				process.wait(timeout=timeout)
			timed_out = False
		except subprocess.TimeoutExpired:
			timed_out = True
		finally:
			_stop_group(process.pid)
			# Out of _running before wait(): once waited for, its number can go to another process.
			_running.discard(process.pid)
			process.wait()
		if _stopping:
			raise Stopped
		stdout_file.seek(0)
		stdout = stdout_file.read()
	if timed_out:
		return RunResult(stdout, None, None, True)
	# A negative return code means "killed by a signal": -11 is SIGSEGV.
	if process.returncode < 0:
		return RunResult(stdout, None, signal.Signals(-process.returncode).name, False)
	return RunResult(stdout, process.returncode, None, False)

def _stop_group(group):
	"""Kill every process left in the process group `group`, if any."""
	try:
		# The group has the same number as the program that leads it.
		os.killpg(group, signal.SIGKILL)
	except ProcessLookupError:
		pass
