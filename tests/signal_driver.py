"""42pal grading a program that forks, then sleeps: run by tests/test_stop_signals.py.

In a pseudo-terminal, from the project root:
	python3 -m tests.signal_driver plain|full <folder>

plain grades in the text shell, in the main thread; full in the full
screen, in the thread of the session screen. The program writes "<its pid>
<the pid of its child>" in <folder>/pids, then both sleep: they use no CPU,
so only 42pal can stop them. The handler of SIGHUP and SIGTERM is the one of
./42pal (pal42.__main__.stop_on_signals).
"""

import sys
from pathlib import Path
from random import Random

from pal42.__main__ import stop_on_signals
from pal42.catalog import Catalog
from pal42.cli.shell import Shell
from pal42.cli.workspace import Workspace
from pal42.exam import load_exam
from pal42.model import TestCase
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

if __name__ == "__main__":
	# A long grace: the test sees the end 42pal makes by itself, not the timer's.
	stop_on_signals(grace=60)
	{"plain": plain, "full": full}[sys.argv[1]](Path(sys.argv[2]))
	# Never reached when the signal comes during the grademe.
	sys.exit(3)
