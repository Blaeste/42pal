"""What all the runners share, whatever the language."""

import math
import os
import resource
import signal
import subprocess
import sys
import tempfile
import termios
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

# What textual writes to give the terminal back at its end (LinuxDriver.stop_application_mode), in its order:
# bracketed paste off, lines wrapped, no resize reports, the mouse off, the keyboard of kitty as before (still
# in the alternate screen), the screen of the shell, the cursor shown, no focus reports.
TERMINAL_BACK = (b"\x1b[?2004l\x1b[?7h\x1b[?2048l\x1b[?1000l\x1b[?1003l\x1b[?1015l\x1b[?1006l"
	b"\x1b[<u\x1b[?1049l\x1b[?25h\x1b[?1004l")

# The process groups of the programs running now (student programs, testers, the visualizer), in any thread.
_running = set()
# True once 42pal is being stopped: no program runs any more.
_stopping = False
# The threads starting a program now, and what a signal handler left for each one to raise.
_starting = set()
_deferred = {}

class Stopped(BaseException):
	"""42pal is being stopped (its terminal closed, SIGTERM, Ctrl+Q mid-run): the test cannot run, nor count.

	A BaseException, like SystemExit: the net of the internal errors (except
	Exception) lets it through, and the grademe it stops never counts.
	"""

def stop_programs():
	"""Kill the programs running now, in any thread, and refuse the next ones.

	For the handler of SIGHUP and SIGTERM (pal42/__main__.py), and for the
	full screen left with Ctrl+Q while it grades or runs a tester (the
	on_unmount of its screens, pal42/cli/tui.py). A thread that runs one
	(the grading of the full screen, a tester) then gets Stopped from
	run_program: no result comes from a program killed this way.
	"""
	global _stopping
	_stopping = True
	for group in list(_running):
		kill_group(group)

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

def run_program(argv, use, terminal=None, **options):
	"""Start `argv` in a process group of its own, return use(process); then kill what is left of the group.

	`options` go to subprocess.Popen. The group (the program and every
	child it starts with fork()) is killed at the end, whatever happens
	meanwhile: the program ended by itself, `use` failed, Ctrl-C, or 42pal
	is being stopped (stop_programs, from any thread, kills the process
	groups recorded in _running). Raises Stopped once 42pal is being stopped:
	the program does not start, or gives no result. Without `terminal`, the
	group leads a session of its own: the SIGHUP of the terminal of 42pal
	never reaches it.

	terminal: the file descriptor of the terminal of 42pal, for a program
	the student uses on it (the visualizer of a tester). A session of its
	own would have no terminal: it runs as a shell runs a job, its group in
	the session of 42pal (never the group of 42pal), in the foreground of
	the terminal. It has the keyboard, and Ctrl-C reaches it, not 42pal. At
	the end, 42pal takes the terminal back, in the modes it gave it: a
	program killed in raw mode cannot leave it so.
	"""
	thread = threading.get_ident()
	process = None
	if terminal is None:
		options["start_new_session"] = True
	else:
		# Read before it starts: from the background, a program that ignores SIGTTOU could change them first.
		modes = _modes(terminal)
		if sys.version_info >= (3, 11):
			options["process_group"] = 0
		else:
			options["preexec_fn"] = _own_group_then(options.get("preexec_fn"))
	# Until the program is recorded, a signal handler raises nothing here (interrupt).
	_starting.add(thread)
	try:
		try:
			if not _stopping:
				process = subprocess.Popen(argv, **options)
				_running.add(process.pid)
		finally:
			# From here, an exception kills the program: what a handler left is raised now.
			_starting.discard(thread)
			error = _deferred.pop(thread, None)
			if error is not None:
				raise error
		# Read after _running.add, never before: stop_programs sets _stopping,
		# then kills what is in _running. One sees the other.
		if _stopping:
			raise Stopped
		if terminal is not None:
			_give_terminal(terminal, process.pid)
		result = use(process)
		if _stopping:
			raise Stopped
		return result
	finally:
		if process is not None:
			try:
				kill_group(process.pid)
				# Out of _running before wait(): once waited for, its number can go to another process.
				_running.discard(process.pid)
				process.wait()
			finally:
				if terminal is not None:
					_take_terminal(terminal, modes)

def wait_job(process):
	"""Wait for the end of `process`, run in the foreground of the terminal (run_program); return its exit code.

	Stopped by Ctrl-Z, it is continued: 42pal waits for it in the
	background, and nothing could give the terminal back.
	"""
	# Without waitid, Ctrl-Z there would stop it for good: no system 42pal runs on lacks it.
	if not hasattr(os, "waitid"):
		return process.wait()
	while True:
		# WNOWAIT: the end is left for process.wait(), which records it.
		state = os.waitid(os.P_PID, process.pid, os.WEXITED | os.WSTOPPED | os.WNOWAIT)
		if state.si_code != os.CLD_STOPPED:
			return process.wait()
		# Taken, not left: once continued, the stop would be told again and again.
		os.waitid(os.P_PID, process.pid, os.WSTOPPED | os.WNOHANG)
		_continue(process.pid)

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

def _own_group_then(preexec_fn):
	"""A preexec_fn for Popen: a process group of its own, then preexec_fn() if any (process_group=0 from 3.11)."""
	if preexec_fn is None:
		return os.setpgrp

	def start():
		os.setpgrp()
		preexec_fn()
	return start

def _modes(terminal):
	"""The modes of `terminal` (termios.tcgetattr); raises OSError if it is not a terminal."""
	try:
		return termios.tcgetattr(terminal)
	except termios.error as error:
		raise OSError(*error.args) from None

def _give_terminal(terminal, group):
	"""Put the process group `group` in the foreground of `terminal`, as a shell does.

	Raises OSError if `terminal` cannot be given (not the terminal of 42pal).
	"""
	_foreground(terminal, group)
	# It may have read the terminal before it was in the foreground: stopped (SIGTTIN) until now.
	_continue(group)

def _take_terminal(terminal, modes):
	"""Put 42pal back in the foreground of `terminal`, in `modes`; nothing if the terminal is gone (closed)."""
	try:
		_foreground(terminal, os.getpgrp())
		_without_sigttou(termios.tcsetattr, terminal, termios.TCSANOW, modes)
	except (OSError, termios.error):
		pass

def give_terminal_back(output, modes=None, terminal=0):
	"""Give the terminal back as textual does at its end, for when it cannot: TERMINAL_BACK written to `output`.

	`modes` (termios.tcgetattr) are put back on `terminal` too, if given.
	Nothing if the terminal is gone (closed). Nothing written if `output` is
	not a terminal (./42pal 2>file): no full screen was drawn on it.
	"""
	if os.isatty(output):
		try:
			# From the background (stty tostop), a write stops the whole process too: the watchdog with it.
			_without_sigttou(os.write, output, TERMINAL_BACK)
		except OSError:
			pass
	if modes is not None:
		try:
			_without_sigttou(termios.tcsetattr, terminal, termios.TCSANOW, modes)
		except (OSError, termios.error):
			pass

def _foreground(terminal, group):
	"""Make the process group `group` the foreground of `terminal`, even from the background."""
	_without_sigttou(os.tcsetpgrp, terminal, group)

def _without_sigttou(change, *args):
	"""Call change(*args), a change of the terminal, with SIGTTOU blocked in this thread.

	From the background (the job of the terminal another process group),
	the system stops whoever changes the terminal with SIGTTOU, unless it
	blocks it: 42pal taking its terminal back would stop.
	"""
	blocked = signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGTTOU})
	try:
		change(*args)
	finally:
		signal.pthread_sigmask(signal.SIG_SETMASK, blocked)

def _continue(group):
	"""Send SIGCONT to the process group `group`, if any is left."""
	try:
		os.killpg(group, signal.SIGCONT)
	except (ProcessLookupError, PermissionError):
		pass

def kill_group(group):
	"""Kill every process left in the process group `group` (SIGKILL): nothing when all of it has ended.

	The one way 42pal ends what it started: a student's program and its
	children (run_program), a tester and everything it started (the session
	of pal42/testers.py), all of them when 42pal is stopped (stop_programs).
	"""
	try:
		# The group has the same number as the program that leads it.
		os.killpg(group, signal.SIGKILL)
	# PermissionError: what macOS says of a group left with only processes that ended.
	except (ProcessLookupError, PermissionError):
		pass
