"""Helpers shared by the tests: a valid exercise to start from, and fakes.

Why: an Exercise needs 10 fields, but each test is about only one of them.
make_exercise() builds a valid exercise with default values, and a test
replaces only the fields it is about:

	from tests.helpers import make_exercise

	exo = make_exercise()                    # the default char_filter exercise
	exo = make_exercise(kind="fonction")     # same, but kind is "fonction"
	exo = make_exercise(                     # several fields replaced at once
		subject="Display $mode.",
		forbidden=({"mode": "common"},),
	)

Not a test module itself (its name does not start with test_), so unittest
does not look for tests in it.
"""

import os
import platform
import shlex
import sys
import tempfile
import time
from pathlib import Path

from pal42.model import Exercise, Param, TestCase
from pal42.variant import Variant

class SuitePython:
	"""A folder first in PATH whose python3 runs the interpreter of the tests (sys.executable).

	./42pal runs the python3 it finds in PATH: through environ(), the tests
	run with /usr/bin/python3 check 42pal on Python 3.10, not on the python3
	that comes first in the PATH of the machine. start() makes the folder,
	stop() removes it: in setUpModule and tearDownModule.
	"""

	def __init__(self):
		self.folder = None

	def start(self):
		self.folder = tempfile.TemporaryDirectory()
		python3 = Path(self.folder.name) / "python3"
		# A script, not a link: the interpreter starts from its own path (a venv keeps its packages).
		python3.write_text(f'#!/bin/sh\nexec {shlex.quote(sys.executable)} "$@"\n', encoding="utf-8")
		python3.chmod(0o755)

	def stop(self):
		self.folder.cleanup()

	def environ(self, **changes):
		"""os.environ with the folder first in PATH, and `changes` (HOME=...)."""
		path = self.folder.name + os.pathsep + os.environ.get("PATH", "")
		return {**os.environ, "PATH": path, **changes}

# The system calls a program sleeps in while it waits for a key, by machine
# (Linux numbers): read, poll, select, pselect6, ppoll.
WAITING_FOR_A_KEY = {"x86_64": {0, 7, 23, 270, 271}, "aarch64": {63, 72, 73}}

def wait_until_reading(pid, seconds=5):
	"""Wait until the process `pid` sleeps, waiting for a key; False if Linux /proc cannot tell.

	Call it once the prompt shows, before a signal the test sends there.
	input() (readline) writes the prompt, then waits in select(): a signal
	that comes in between only sets a flag of Python, select() goes on
	waiting, and the handler of 42pal runs at the next key only. Under load
	that window is wide enough to be hit. Seen asleep in select(), the
	process is woken by the signal, and its handler runs at once.

	`pid` is the one of pty.fork(): ./42pal and the python3 of SuitePython
	exec, so it is the Python that reads (/proc/<pid>/syscall is its main
	thread). Without /proc (macOS), or after `seconds`, it returns and
	the test signals as before.
	"""
	calls = WAITING_FOR_A_KEY.get(platform.machine(), ())
	deadline = time.monotonic() + seconds
	while calls and time.monotonic() < deadline:
		try:
			with open(f"/proc/{pid}/syscall", encoding="ascii") as file:
				# "270 0x1 ..." asleep in a call, "running" or "-1 ..." otherwise.
				call = file.read().split()[0]
		except (OSError, IndexError):
			# No /proc, or ended: nothing to wait for.
			return False
		if call.isdigit() and int(call) in calls:
			return True
		time.sleep(0.01)
	return False

# An Exercise must be given two functions (like function pointers in C):
# the oracle, which computes the expected output, and the test generator.
# The tests of the model and of the draw never grade anything, so these
# do nothing; they only fill the two fields.

def fake_oracle(params, test):
	"""Stand-in oracle, for tests that never grade."""
	return ""

def fake_generate_tests(params, rng):
	"""Stand-in test generator, for tests that never ask for test cases."""
	return []

def make_exercise(**changes):
	"""Build a valid exercise, with the fields given in `changes` replaced.

	Each test changes only the field it is about, so the rest stays valid.
	Any field of Exercise can be replaced, by its name (see pal42/model.py).
	"""
	# **changes gathers the named arguments into a dict:
	# make_exercise(kind="fonction") gives changes = {"kind": "fonction"}.

	# The default values: together, they make a valid exercise.
	fields = dict(
		name="char_filter",
		language="c",
		kind="program",
		expected_files=("char_filter.c",),
		allowed_functions=("write",),
		themes=("char_sets",),
		params=(Param("mode", ("common", "only_first")),),
		subject="Display the characters $mode, without doubles.",
		oracle=fake_oracle,
		generate_tests=fake_generate_tests,
	)
	# update replaces the default values by the ones given in changes;
	# the fields that are not in changes keep their default value.
	fields.update(changes)
	# **fields unpacks the dict back into named arguments: the same as
	# Exercise(name="char_filter", language="c", kind="fonction", ...).
	return Exercise(**fields)

# A made-up exercise with a real oracle and tests, to grade C solutions:
# print the only argument, or just a newline.

def echo_oracle(params, test):
	"""Made-up exercise: print the only argument, or just a newline."""
	return test.args[0] + "\n" if len(test.args) == 1 else "\n"

def echo_tests(params, rng):
	"""The tests of the made-up exercise."""
	return [TestCase(("hello",)), TestCase(("a b",)), TestCase(())]

ECHO = Variant(
	make_exercise(name="echo_first", expected_files=("echo_first.c",),
		oracle=echo_oracle, generate_tests=echo_tests),
	0, {"mode": "common"},
)

ECHO_OK = r"""#include <unistd.h>

int	main(int ac, char **av)
{
	int	n;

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

def unfolded(text):
	"""What rich printed, its line breaks taken away: each path whole again, wherever it was cut.

	rich cuts a line wider than its console. Between two words it keeps the
	space at the end of the line; a word wider than the whole line, such as a
	path in a long TMPDIR or home folder, is cut where the line is full. With
	the line breaks taken away, a path reads whole and the words keep their
	space, whatever the length of the folders.
	"""
	return text.replace("\n", "")

def selected_exercises(names):
	"""The exercises the slow tests go through: all of them, or those of PAL42_EXERCISES.

	On GitHub, PAL42_EXERCISES holds the exercises that changed (see
	tools/ci_scope.py): "all", "none", or names separated by spaces. Unset
	or empty, as on a machine of a contributor: all of them.
	"""
	wanted = os.environ.get("PAL42_EXERCISES", "").split()
	if not wanted or wanted == ["all"]:
		return list(names)
	return [name for name in names if name in wanted]
