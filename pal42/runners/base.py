"""What all the runners share, whatever the language."""

import math
import os
import resource
import signal
import subprocess
import sys
import tempfile
import threading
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

# The process groups of the programs running now (student programs, testers), in any thread.
_running = set()
# The programs running now in the process group of 42pal (the visualizer of a tester): killed one by one.
_in_our_group = set()
# True once 42pal is being stopped: no program runs any more.
_stopping = False
# The threads starting a program now, and what a signal handler left for each one to raise.
_starting = set()
_deferred = {}

class Stopped(BaseException):
	"""42pal is being stopped (its terminal closed, SIGTERM): the test cannot run, nor count.

	A BaseException, like SystemExit: the net of the internal errors (except
	Exception) lets it through, and the grademe it stops never counts.
	"""

def stop_programs():
	"""Kill the programs running now, in any thread, and refuse the next ones.

	For the handler of SIGHUP and SIGTERM (pal42/__main__.py). A thread that
	runs one (the grading of the full screen, a tester) then gets Stopped
	from run_program: no result comes from a program killed this way.
	"""
	global _stopping
	_stopping = True
	for group in list(_running):
		_stop_group(group)
	for pid in list(_in_our_group):
		_kill(pid)

def interrupt(error):
	"""Raise `error` here and now, or as soon as it is safe: never while a program starts, nor in an asyncio task.

	For the signal handlers of 42pal (pal42/__main__.py). Python runs them in
	the main thread, between two of its instructions, whatever it is doing,
	even when the signal came to another thread (the spinner of the text
	shell): blocking the signal in this thread does not keep them away. An
	exception between the start of a program and its place in _running would
	leave it running, and nothing would know it is there, to kill it: it is
	raised once the program is recorded. The full screen runs the handlers of
	textual in the tasks of an asyncio loop: an exception raised in a task
	also stays in it, and asyncio prints it with its traceback at the end
	("Task exception was never retrieved"). The loop raises it instead, right
	after this step of the task: out of the loop, as when the signal comes
	while it waits.
	"""
	loop = _loop_in_a_task()
	if loop is not None:
		loop.call_soon_threadsafe(_raise, error)
		return
	thread = threading.get_ident()
	if thread not in _starting:
		raise error
	_deferred[thread] = error

def _loop_in_a_task():
	"""The asyncio loop of this thread while it runs a step of a task, else None."""
	# Never imported, no loop runs: the text shell.
	asyncio = sys.modules.get("asyncio")
	if asyncio is None:
		return None
	try:
		loop = asyncio.get_running_loop()
	except RuntimeError:
		return None
	return loop if asyncio.current_task(loop) is not None else None

def _raise(error):
	"""Raise `error`: for the loop, which lets SystemExit and KeyboardInterrupt out of its callbacks."""
	raise error

def run_program(argv, use, session=True, **options):
	"""Start `argv` in a session of its own, return use(process); then kill what is left of the session.

	`options` go to subprocess.Popen. The session (the program and every
	child it starts with fork()) is killed at the end, whatever happens
	meanwhile: the program ended by itself, `use` failed, Ctrl-C, or 42pal
	is being stopped (stop_programs, from any thread, kills the process
	groups recorded in _running). Raises Stopped once 42pal is being stopped:
	the program does not start, or gives no result. session=False: for a
	program the student uses on the terminal of 42pal (the visualizer of a
	tester), which needs its keyboard. It stays in the process group of
	42pal (a session of its own has no terminal), so only the program
	itself is killed, not its group: the one of 42pal.
	"""
	thread = threading.get_ident()
	process = None
	recorded = _running if session else _in_our_group
	# Until the program is recorded, a signal handler raises nothing here (interrupt).
	_starting.add(thread)
	try:
		try:
			if not _stopping:
				process = subprocess.Popen(argv, start_new_session=session, **options)
				recorded.add(process.pid)
		finally:
			# From here, an exception kills the program: what a handler left is raised now.
			_starting.discard(thread)
			error = _deferred.pop(thread, None)
			if error is not None:
				raise error
		# Read after recorded.add, never before: stop_programs sets _stopping,
		# then kills what is in _running. One sees the other.
		if _stopping:
			raise Stopped
		result = use(process)
		if _stopping:
			raise Stopped
		return result
	finally:
		if process is not None:
			if session:
				_stop_group(process.pid)
			else:
				_kill(process.pid)
			# Out of the record before wait(): once waited for, its number can go to another process.
			recorded.discard(process.pid)
			process.wait()

def run_command(argv, stdin="", timeout=DEFAULT_TIMEOUT, max_output=MAX_OUTPUT, cwd=None):
	"""Run `argv` with `stdin` as its standard input, in the folder `cwd`; return a RunResult.

	The input and output go through temporary files, not pipes: we wait for
	the program itself, so a child that keeps a pipe open cannot block us.
	The program runs in its own process group, and the whole group is
	stopped at the end (run_program): no child started with fork() is left
	running, whether the program ended by itself or timed out, or 42pal was
	stopped meanwhile (Ctrl-C, an error, its terminal closed, SIGTERM). If
	42pal is killed outright (SIGKILL), nothing of it runs any more: the
	program then stops on its own after about `timeout` + 1 s of computing
	(RLIMIT_CPU), more than a test may take, so the limit never cuts a test
	short. Raises Stopped once 42pal is being stopped.
	"""
	cpu = math.ceil(timeout) + 1

	def limits():
		"""Runs in the child just before the program starts."""
		resource.setrlimit(resource.RLIMIT_FSIZE, (max_output, max_output))
		resource.setrlimit(resource.RLIMIT_CPU, (cpu, cpu))

	def wait(process):
		"""The return code of the program, or None when it takes more than `timeout` s."""
		try:
			return process.wait(timeout=timeout)
		except subprocess.TimeoutExpired:
			return None

	with tempfile.TemporaryFile() as stdin_file, tempfile.TemporaryFile() as stdout_file:
		stdin_file.write(stdin.encode())
		stdin_file.seek(0)
		returncode = run_program(argv, wait, stdin=stdin_file, stdout=stdout_file, stderr=subprocess.DEVNULL,
			cwd=cwd, preexec_fn=limits)
		stdout_file.seek(0)
		stdout = stdout_file.read()
	if returncode is None:
		return RunResult(stdout, None, None, True)
	# A negative return code means "killed by a signal": -11 is SIGSEGV.
	if returncode < 0:
		return RunResult(stdout, None, signal.Signals(-returncode).name, False)
	return RunResult(stdout, returncode, None, False)

def _kill(pid):
	"""Kill the process `pid` if it still runs: a child not waited for yet, so its number is still its own."""
	try:
		os.kill(pid, signal.SIGKILL)
	except ProcessLookupError:
		pass

def _stop_group(group):
	"""Kill every process left in the process group `group`, if any."""
	try:
		# The group has the same number as the program that leads it.
		os.killpg(group, signal.SIGKILL)
	# PermissionError: what macOS says of a group left with only processes that ended.
	except (ProcessLookupError, PermissionError):
		pass
