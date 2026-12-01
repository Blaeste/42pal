"""42pal running programs that sleep, stopped by a signal: run by tests/test_stop_signals.py.

From the project root:
	python3 -m tests.signal_driver plain|full <folder>
	python3 -m tests.signal_driver start <folder> main|thread TERM|INT
	python3 -m tests.signal_driver tester <folder>

plain grades in the text shell, in the main thread; full in the full
screen, in the thread of the session screen (both in a pseudo-terminal).
The program writes "<its pid> <the pid of its child>" in <folder>/pids, then
both sleep: they use no CPU, so only 42pal can stop them.

start sends SIGTERM or SIGINT in the instant run_command starts a program,
before it is recorded, with a second thread alive (the spinner of the text
shell): to the main thread, or to the other one, which the main thread
then runs the handler for. tester runs a tester in a thread, as the
full-screen Testers screen does, while the main thread waits. Both write
the pids of what they start in <folder>/pids.

The handlers of the signals are the ones of ./42pal (pal42.__main__.stop_on_signals).
"""

import signal
import subprocess
import sys
import threading
import time
from pathlib import Path
from random import Random
from unittest import mock

from pal42 import testers
from pal42.__main__ import stop_on_signals
from pal42.catalog import Catalog
from pal42.cli.shell import Shell
from pal42.cli.workspace import Workspace
from pal42.exam import load_exam
from pal42.model import TestCase
from pal42.runners.base import run_command
from pal42.session import SessionStore
from tests.helpers import make_exercise
from tests.test_cli import ECHO_THEMES

# After pal42.cli: it puts the rich of vendor/ in Python's path.
from rich.console import Console  # noqa: E402

NAP = r"""#include <stdio.h>
#include <unistd.h>

int	main(void)
{
	FILE	*file;
	int		child;

	child = fork();
	if (child == 0)
	{
		sleep(60);
		return (0);
	}
	file = fopen("PIDS.tmp", "w");
	fprintf(file, "%d %d\n", getpid(), child);
	fclose(file);
	rename("PIDS.tmp", "PIDS");
	sleep(60);
	return (0);
}
"""

def nothing(params, test):
	return ""

def one_test(params, rng):
	return [TestCase(())]

NAP_EXERCISE = make_exercise(name="nap", expected_files=("nap.c",), oracle=nothing, generate_tests=one_test,
	allowed_functions=("fork", "sleep", "fopen", "fprintf", "fclose", "getpid", "rename"))
NAP_CATALOG = Catalog({"nap": NAP_EXERCISE}, [])

def started_shell(kind, console, folder):
	"""A shell of `kind` at level 1, the program that naps in its rendu."""
	shell = kind(console, None, None, Workspace(folder / "42pal_exam"), rng=Random(1),
		store=SessionStore(folder / ".42pal"), catalog=NAP_CATALOG, themes=ECHO_THEMES)
	shell.start(load_exam("rank02", catalog=NAP_CATALOG, themes=ECHO_THEMES), 1)
	pids = str(folder / "pids")
	code = NAP.replace("PIDS.tmp", pids + ".tmp").replace('"PIDS"', f'"{pids}"')
	(folder / "42pal_exam" / "rendu" / shell.variant.name / "nap.c").write_text(code, encoding="utf-8")
	return shell

def plain(folder):
	started_shell(Shell, Console(), folder).handle("grademe")

def full(folder):
	from pal42.cli.tui import Pal42App, ScreenShell, capture_console
	shell = started_shell(ScreenShell, capture_console(), folder)

	async def grademe(pilot):
		# The login and any password, resume the exam saved by start(), then grademe.
		await pilot.press("enter", "enter")
		await pilot.pause(0.3)
		await pilot.press("enter")
		await pilot.pause(0.3)
		await pilot.press(*"grademe", "enter")

	Pal42App(shell, user="student").run(auto_pilot=grademe)

def start(folder, receiver, name):
	"""run_command, the signal `name` sent to `receiver` while subprocess.Popen ends."""
	other = threading.Thread(target=time.sleep, args=(60,), daemon=True)
	other.start()
	real = subprocess.Popen

	def popen(*args, **kwargs):
		process = real(*args, **kwargs)
		(folder / "pids").write_text(str(process.pid), encoding="utf-8")
		signal.pthread_kill(threading.get_ident() if receiver == "main" else other.ident, signal.Signals["SIG" + name])
		# The handler runs meanwhile, in the main thread: the program is started, not recorded yet.
		time.sleep(0.3)
		return process

	try:
		with mock.patch.object(subprocess, "Popen", popen):
			run_command(["sleep", "60"], timeout=60)
	except KeyboardInterrupt:
		sys.exit(130)

def tester(folder):
	"""A tester that starts a child, both asleep, in a thread; the main thread waits, like the one of the full screen."""
	pids = folder / "pids"
	command = ["sh", "-c", f'sleep 60 & echo "$$ $!" > "{pids}.tmp"; mv "{pids}.tmp" "{pids}"; sleep 60']
	threading.Thread(target=testers._execute, args=(command, folder, 600), daemon=True).start()
	while True:
		time.sleep(0.05)

if __name__ == "__main__":
	# A long grace: the test sees the end 42pal makes by itself, not the timer's.
	stop_on_signals(grace=60)
	mode, folder = sys.argv[1], Path(sys.argv[2])
	if mode == "start":
		start(folder, *sys.argv[3:5])
	elif mode == "tester":
		tester(folder)
	else:
		{"plain": plain, "full": full}[mode](folder)
	# Never reached when the signal comes during the grademe.
	sys.exit(3)
