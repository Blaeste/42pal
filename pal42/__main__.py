"""Command-line entry point: run by the ./42pal launcher as `python3 -m pal42` would run it (update.BOOTSTRAP)."""

import sys

def too_old_python(version):
	"""The line that says `version` (sys.version_info) is too old for 42pal, or None from 3.10 on.

	On an older python3 (macOS's own is 3.9), 42pal would end with a
	traceback (SyntaxError, ImportError) nobody can make sense of. Python
	compiles this whole file before the check runs: it must parse on 3.6
	(no walrus, no match, no f-string with =), and nothing but sys may be
	imported above the check (tests/test_launcher.py).
	"""
	if tuple(version[:2]) >= (3, 10):
		return None
	return "42pal needs Python 3.10 or newer; python3 here is %d.%d.%d." % tuple(version[:3])

# First of all: what follows may need 3.10. In English, the translations
# are not loaded yet. sys.exit prints the line on stderr, with the code 1.
if __name__ == "__main__" and too_old_python(sys.version_info):
	sys.exit(too_old_python(sys.version_info))

import argparse
import os
import signal
import termios
import threading
import time

from pal42 import __version__

# Seconds 42pal has to end by itself after SIGHUP or SIGTERM, before it is ended at once.
STOP_GRACE = 2.0

def full_screen(plain, stdin_tty, stdout_tty, stderr_tty):
	"""True for the full-screen interface: a real terminal, and no --plain.

	Answers sent through a pipe (scripts, tests) get the text interface, and
	so does an output sent elsewhere: stdout (./42pal > log), or stderr, on
	which textual draws (./42pal 2>/dev/null would open a screen nobody sees).
	"""
	return not plain and stdin_tty and stdout_tty and stderr_tty

def _nothing(signum, frame):
	"""A signal handler that does nothing."""

def _held_by_a_full_screen(modes):
	"""True if the terminal (stdin) lost the echo or the lines of `modes`: a full screen still holds it."""
	try:
		now = termios.tcgetattr(0)[3]
	except termios.error:
		return False
	lines = termios.ECHO | termios.ICANON
	return now & lines != modes[3] & lines

def stop_on_signals(grace=STOP_GRACE):
	"""On SIGHUP (its terminal closed) and SIGTERM, stop the student programs, then 42pal.

	By default these signals end 42pal on the spot, and nothing kills the
	student program it is testing: it runs in its own session, so the SIGHUP
	of the terminal never reaches it, and asleep it never reaches its CPU
	limit. The handler kills them all first (stop_programs), then raises
	SystemExit: the finally blocks run, and the exit code is 128 + the
	signal, as a shell gives it. A second signal, or an end that takes more
	than `grace` seconds (a thread that goes on), ends 42pal at once. A
	signal ignored by whoever started 42pal (nohup) stays ignored. Ctrl-C
	still raises KeyboardInterrupt. The handlers raise through interrupt:
	never in the instant a program starts, before it can be killed. Ended
	at once in a full screen (textual, the visualizer of a tester), 42pal
	gives the terminal back first, in the modes it had at the start.

	Returns a function that gives the exit code of the first of these
	signals (128 + the signal), or None before: for the end of 42pal, if
	the SystemExit got lost on its way out.
	"""
	from pal42.runners.base import give_terminal_back, interrupt, stop_programs
	stopping = []
	# The terminals 42pal writes to: a closed one is a terminal no more.
	terminals = [fd for fd in (1, 2) if os.isatty(fd)]
	# Before any full screen: the modes an end at once puts back.
	try:
		modes = termios.tcgetattr(0)
	except termios.error:
		modes = None
	# The watchdog waits from now on: a handler that started a thread could
	# stop the main thread in the middle of starting one (the spinner).
	stopped = threading.Event()

	def watchdog():
		"""Ends 42pal `grace` seconds after the first signal, if it has not ended by itself."""
		# Never for this thread: a signal it took would not wake the main thread from a read (the prompt).
		signal.pthread_sigmask(signal.SIG_BLOCK, (signal.SIGINT, signal.SIGHUP, signal.SIGTERM))
		stopped.wait()
		time.sleep(grace)
		end_now(128 + stopping[0])

	def end_now(code):
		"""End 42pal at once: nothing more runs, not even textual giving the terminal back."""
		if modes is not None and _held_by_a_full_screen(modes):
			# Where textual draws.
			give_terminal_back(2, modes)
		os._exit(code)

	def stop(signum, frame):
		stop_programs()
		code = 128 + signum
		if stopping:
			end_now(code)
		stopping.append(signum)
		stopped.set()
		# Each write to a closed terminal fails (EIO): what 42pal still writes on its way out goes nowhere.
		closed = [fd for fd in terminals if not os.isatty(fd)]
		if closed:
			nowhere = os.open(os.devnull, os.O_WRONLY)
			for fd in closed:
				os.dup2(nowhere, fd)
			os.close(nowhere)
		# No screen to draw again: the SIGCONT that comes with the SIGHUP of a
		# closed terminal, or a resize, would start the full screen again with
		# no loop to run it. A function, not SIG_IGN: one already on its way
		# would be said "ignored due to race condition".
		for other in (signal.SIGCONT, signal.SIGWINCH):
			signal.signal(other, _nothing)
		interrupt(SystemExit(code))

	def ctrl_c(signum, frame):
		interrupt(KeyboardInterrupt())

	# daemon: this thread never keeps 42pal running, it only ends it.
	threading.Thread(target=watchdog, name="42pal-watchdog", daemon=True).start()
	for signum in (signal.SIGHUP, signal.SIGTERM):
		if signal.getsignal(signum) is not signal.SIG_IGN:
			signal.signal(signum, stop)
	if signal.getsignal(signal.SIGINT) is signal.default_int_handler:
		signal.signal(signal.SIGINT, ctrl_c)
	return lambda: 128 + stopping[0] if stopping else None

def main(argv=None):
	"""Parse the command-line arguments and return the process exit code.

	argv defaults to sys.argv[1:]; tests can pass their own list instead.
	With no command, the examshell starts.
	"""
	parser = argparse.ArgumentParser(prog="42pal")
	# The "version" action prints the string, then exits with code 0.
	# %(prog)s is replaced by the program name given above.
	parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
	parser.add_argument("--report", action="store_true",
		help="print what to paste in an issue: versions, system, exam in progress")
	plain_help = "the text interface, line by line, instead of the full screen"
	parser.add_argument("--plain", action="store_true", help=plain_help)
	commands = parser.add_subparsers(dest="command")
	check = commands.add_parser(
		"check-catalog", help="check that every ref.c passes its own exercise",
	)
	check.add_argument("names", nargs="*", metavar="EXERCISE", help="only these exercises (all by default)")
	practice = commands.add_parser(
		"practice", help="practise one theme: subjects one after the other, no timer",
	)
	practice.add_argument("--theme", help="the theme to practise (a menu if not given)")
	# SUPPRESS: ./42pal --plain practice keeps the --plain given before.
	practice.add_argument("--plain", action="store_true", default=argparse.SUPPRESS, help=plain_help)
	arguments = parser.parse_args(argv)
	# The language saved in Settings (or PAL42_LANG), before anything is shown.
	from pal42.settings import apply_language
	apply_language()
	if arguments.report:
		from pal42.report import report_text
		print(report_text(), end="")
		return 0
	screen = full_screen(arguments.plain, sys.stdin.isatty(), sys.stdout.isatty(), sys.stderr.isatty())
	# Imported here: --version must work even if the terminal front-end breaks.
	if arguments.command == "check-catalog":
		from pal42.cli.check import check_catalog
		return check_catalog(names=arguments.names)
	if arguments.command == "practice":
		from pal42.cli.practice import main as practice_main
		return practice_main(arguments.theme, full_screen=screen)
	# A newer 42pal is looked for while the student logs in; only when someone
	# can answer the question (not for answers sent through a pipe).
	update_check = None
	if sys.stdin.isatty():
		from pal42.update import UpdateCheck
		update_check = UpdateCheck().start()
	from pal42.cli.shell import main as shell_main
	return shell_main(full_screen=screen, update_check=update_check)

if __name__ == "__main__":
	# Here, not in main(): a test that calls main() keeps its own handlers.
	stopped = stop_on_signals()
	code = main()
	# SystemExit turns the value returned by main() into the process exit
	# code. After SIGHUP or SIGTERM, theirs, even if the SystemExit of the
	# handler got lost (the loop of the full screen ending meanwhile).
	raise SystemExit(stopped() or code)
