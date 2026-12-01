"""42pal running programs that sleep, stopped by a signal: run by tests/test_stop_signals.py.

From the project root:
	python3 -m tests.signal_driver plain|full <folder>
	python3 -m tests.signal_driver start <folder> main|thread TERM|INT
	python3 -m tests.signal_driver tester <folder>
	python3 -m tests.signal_driver handler <folder> TERM|HUP
	python3 -m tests.signal_driver visualizer <folder> sleeps|reads|cooked
	python3 -m tests.signal_driver stuck <folder> [grace]

plain grades in the text shell, in the main thread; full in the full
screen, in the thread of the session screen (both in a pseudo-terminal).
The program writes "<its pid> <the pid of its child>" in <folder>/pids, then
both sleep: they use no CPU, so only 42pal can stop them.

start sends SIGTERM or SIGINT in the instant run_command starts a program,
before it is recorded, with a second thread alive (the spinner of the text
shell): to the main thread, or to the other one, which the main thread
then runs the handler for. tester runs a tester in a thread, as the
full-screen Testers screen does, while the main thread waits. Both write
the pids of what they start in <folder>/pids. handler opens the full
screen of ./42pal, which gets SIGTERM or SIGHUP in the middle of a handler
of textual (the resize of the login screen), as on a slow machine.
visualizer opens, from the full screen, a fake visualizer on the
terminal, as v does after a tester (FAKE_VISUALIZER). 42pal writes its pid
in <folder>/pal, and the modes of its terminal at its end in
<folder>/modes (the local modes: echo, line by line...). stuck opens the
full screen, which gets SIGTERM, then stays in the step of textual: the
watchdog ends 42pal after its grace (1 s by default), with textual still
in its full screen. 42pal writes its pid in <folder>/pal, the name of its
terminal in <folder>/tty, to read its modes once 42pal is gone, and
<folder>/signalled once it got the signal.

The handlers of the signals are the ones of ./42pal (pal42.__main__.stop_on_signals).
SIGUSR1 writes the stacks of all the threads in <folder>/stacks: for a
test that sees 42pal never end, to tell where it is stuck.
"""

import atexit
import faulthandler
import os
import signal
import subprocess
import sys
import termios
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

def handler(folder, name):
	"""./42pal in full screen, the signal `name` raised in a step of a task of textual: the handler of a resize."""
	from pal42.__main__ import main
	from pal42.cli import tui
	resize = tui.IntroScreen.on_resize

	def on_resize(self, event):
		# Python runs the handler of the signal in raise_signal itself: here, in the task of the screen.
		signal.raise_signal(signal.Signals["SIG" + name])
		resize(self, event)

	tui.IntroScreen.on_resize = on_resize
	sys.exit(main([]))

# A visualizer: python3 -c FAKE_VISUALIZER sleeps|reads|cooked <pids>. sleeps: in raw mode (the full
# screen of a visualizer: no echo, key by key), in its alternate screen with the mouse on and the cursor
# hidden (then it shows VISUALIZER_SHOWN), it runs the program of the student, asleep, as the real ones
# do (subprocess, a timeout); writes "<its pid> <the pid of the program>" in <pids>. cooked: the same
# in the modes of a shell (Ctrl-C sends SIGINT), and SIGINT ends it without a traceback. reads: in raw
# mode, writes its pid in <pids>, then the key it reads on the terminal in <pids>.key, and ends.
FAKE_VISUALIZER = r"""
import os, signal, subprocess, sys, tty
kind, pids = sys.argv[1], sys.argv[2]

def write(path, text):
	open(path + ".tmp", "w").write(text)
	os.replace(path + ".tmp", path)

if kind == "cooked":
	signal.signal(signal.SIGINT, lambda *_: os._exit(130))
else:
	tty.setraw(0)
if kind == "reads":
	write(pids, str(os.getpid()))
	write(pids + ".key", os.read(0, 1).decode())
	sys.exit(0)
if kind == "sleeps":
	os.write(1, b"\x1b[?1049h\x1b[?1000h\x1b[?25l(fake visualizer)")
program = subprocess.Popen(["sleep", "60"])
write(pids, f"{os.getpid()} {program.pid}")
program.wait(timeout=30)
"""

# What the visualizer sleeps shows once in its alternate screen.
VISUALIZER_SHOWN = b"(fake visualizer)"

def visualizer(folder, kind):
	"""The full screen opens the visualizer FAKE_VISUALIZER `kind`: run_in_terminal, as v after the results of a tester."""
	from pal42.cli.tui import Pal42App, ScreenShell, capture_console
	(folder / "pal").write_text(str(os.getpid()), encoding="utf-8")
	shell = ScreenShell(capture_console(), None, None, workspace=Workspace(folder / "42pal_exam"),
		store=SessionStore(folder / ".42pal"))
	command = [sys.executable, "-c", FAKE_VISUALIZER, kind, str(folder / "pids")]
	atexit.register(lambda: (folder / "modes").write_text(str(termios.tcgetattr(0)[3]), encoding="utf-8"))

	async def visualize(pilot):
		await pilot.pause(0.3)
		pilot.app.run_in_terminal(command)

	Pal42App(shell).run(auto_pilot=visualize)

def stuck(folder):
	"""The full screen stuck after SIGTERM, in a step of textual: the end comes from the watchdog."""
	from pal42.cli.tui import Pal42App, ScreenShell, capture_console
	(folder / "pal").write_text(str(os.getpid()), encoding="utf-8")
	(folder / "tty").write_text(os.ttyname(0), encoding="utf-8")
	shell = ScreenShell(capture_console(), None, None, workspace=Workspace(folder / "42pal_exam"),
		store=SessionStore(folder / ".42pal"))

	async def stuck_after_the_signal(pilot):
		await pilot.pause(0.3)
		# In a task: the loop would raise SystemExit after this step, which never ends.
		signal.raise_signal(signal.SIGTERM)
		(folder / "signalled").write_text("", encoding="utf-8")
		time.sleep(30)

	Pal42App(shell).run(auto_pilot=stuck_after_the_signal)

if __name__ == "__main__":
	mode, folder = sys.argv[1], Path(sys.argv[2])
	# A long grace: the test sees the end 42pal makes by itself, not the timer's. stuck: the end of the timer.
	grace = 60
	if mode == "stuck":
		grace = float(sys.argv[3]) if len(sys.argv) > 3 else 1
	stop_on_signals(grace=grace)
	# Kept open to the end: faulthandler writes in it from its C handler, even with the main thread stuck.
	stacks = open(folder / "stacks", "w", encoding="utf-8")
	faulthandler.register(signal.SIGUSR1, file=stacks, all_threads=True)
	if mode == "start":
		start(folder, *sys.argv[3:5])
	elif mode == "tester":
		tester(folder)
	elif mode == "handler":
		handler(folder, sys.argv[3])
	elif mode == "visualizer":
		visualizer(folder, sys.argv[3])
	elif mode == "stuck":
		stuck(folder)
	else:
		{"plain": plain, "full": full}[mode](folder)
	# Never reached when the signal comes during the grademe.
	sys.exit(3)
