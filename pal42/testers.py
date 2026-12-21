"""The testers of projects: downloaded when the student agrees, run, and read.

A tester is an entry of TESTERS: its repository, a tag and the commit of
that tag. install clones the tag into ~/.42pal/testers/<name>/ and checks
the commit: a push on the branch of the tester changes nothing for 42pal,
and a new tag comes with an update of 42pal. run starts the tester on a
project and reads its JSON (never what it prints). The network is only
used by install. Like the rest of the core, this module never prints
(docs/plans/testers.md).
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from pal42 import settings
from pal42.i18n import N_, t
from pal42.report import home_as_tilde
from pal42.runners.base import kill_group, run_program
from pal42.session import STATE_DIR

TESTERS_DIR = STATE_DIR / "testers"

@dataclass(frozen=True)
class Tester:
	"""A tester: what it tests, where it comes from, how it is started."""
	name: str
	# What it tests, and a short line on it, for the menus.
	project: str
	summary: str
	url: str
	tag: str
	commit: str
	# The program at the root of its repository.
	launcher: str
	# Written before the name of each function of its results: ft_strlen.
	prefix: str = ""
	# A file at the root of the project: the folders that have one are offered, marked with a ★;
	# with marker_text, the file must speak of it too (a Makefile that builds push_swap).
	marker: str = ""
	marker_text: str = ""
	# The values of sys.platform it runs on (libfterator needs ld --wrap: Linux).
	platforms: tuple = ("linux",)
	# The formats of JSON 42pal can read from it.
	formats: tuple = (1,)
	# The languages it speaks; the others get English.
	languages: tuple = ("en", "fr")
	# True when it gives its results as they come (--stream): 42pal shows them live.
	streams: bool = False
	# True when its launcher is a Python script (run with the Python of 42pal); else it runs as it is.
	python: bool = True
	# The title of its tests in the report.
	tests_title: str = N_("The functions")
	# The arguments after the project that open its visualizer, if it has one.
	visualizer: tuple = ()
	# What its own app calls the visualizer: the item of the menu after the results, the v key in the footer of
	# the full screen (in lower case, like the other keys), and a short line on what it shows. Nothing given:
	# Visualize, without a line.
	visualizer_label: str = N_("Visualize")
	visualizer_hint: str = N_("visualize")
	visualizer_summary: str = ""

TESTERS = (
	Tester(
		name="libfterator",
		project="libft",
		summary=N_("libft, subject v19.3: the 43 functions, leaks and overflows"),
		url="https://github.com/Blaeste/Libfterator.git",
		tag="v2.2.4",
		commit="796dbec9a1a0ebc8ca52f8aa8e3b985f61835288",
		launcher="libfterator",
		prefix="ft_",
		marker="libft.h",
		streams=True,
	),
	Tester(
		name="pushterator",
		project="push_swap",
		summary=N_("push_swap, subject of 2026: the strategies, --bench, the benchmarks"),
		url="https://github.com/Blaeste/Pushterator.git",
		tag="v1.3.5",
		commit="0a1eb9e5b6179436da58d01d7f3b51ed8d4dc0cf",
		launcher="pushterator",
		marker="Makefile",
		marker_text="push_swap",
		platforms=("linux", "darwin"),
		streams=True,
		python=False,
		tests_title=N_("The tests"),
		visualizer=("--visualize",),
		visualizer_summary=N_("the sort, operation by operation"),
	),
	Tester(
		name="linerator",
		project="get_next_line",
		summary=N_("get_next_line: every BUFFER_SIZE, read and malloc failures, the bonus"),
		url="https://github.com/Blaeste/Linerator.git",
		tag="v1.1.7",
		commit="3398b8ab1441b06eb03472554dc85f1dd35ea0ff",
		launcher="linerator",
		marker="get_next_line.c",
		streams=True,
		python=False,
		tests_title=N_("The tests"),
		visualizer=("--visualize",),
		visualizer_summary=N_("the reads of get_next_line, read() after read()"),
	),
	Tester(
		name="printerator",
		project="ft_printf",
		summary=N_("ft_printf: every conversion against printf, every flag of the bonus, failures"),
		url="https://github.com/Blaeste/Printerator.git",
		tag="v1.0.7",
		commit="5e38f26b4155bc33b892390a178e066b5e346557",
		launcher="printerator",
		marker="Makefile",
		marker_text="libftprintf",
		streams=True,
		python=False,
		tests_title=N_("The tests"),
		visualizer=("--visualize",),
		# Its own app calls it the comparator.
		visualizer_label=N_("Compare"),
		visualizer_hint=N_("compare"),
		visualizer_summary=N_("ft_printf beside printf, conversion by conversion"),
	),
)

# What state() says.
MISSING = "missing"
OUTDATED = "outdated"
READY = "ready"

# Seconds a clone may take, and a run of a tester.
CLONE_TIMEOUT = 120
RUN_TIMEOUT = 600
# The folder of a clone (.<name>-XXXXXXXX) older than this is what a 42pal
# killed on its way left: an install takes CLONE_TIMEOUT and a few seconds at
# most, so it is never one in progress, even of another 42pal. Its age is
# enough: no lock file, which the NFS homes of a campus may not honor.
STALE_CLONE_SECONDS = 3600

def find(name):
	"""The tester called `name`, or None."""
	return next((tester for tester in TESTERS if tester.name == name), None)

def available(tester, platform=sys.platform):
	"""True when the tester runs on this system."""
	return any(platform.startswith(name) for name in tester.platforms)

def source(tester, environ=None):
	"""Where the tester is cloned from: its repository, or PAL42_TESTER_<NAME> (a local one, to try it)."""
	environ = os.environ if environ is None else environ
	return environ.get(f"PAL42_TESTER_{tester.name.upper()}") or tester.url

def folder(tester, root=None):
	return Path(root or TESTERS_DIR) / tester.name

def _git(args, environ=None, timeout=CLONE_TIMEOUT):
	"""Run git; return (ok, output). git never asks a question: no password, no passphrase."""
	env = dict(os.environ if environ is None else environ)
	env["GIT_TERMINAL_PROMPT"] = "0"
	env.setdefault("GIT_SSH_COMMAND", "ssh -o BatchMode=yes")
	program = shutil.which("git", path=env.get("PATH"))
	if program is None:
		return False, t("git is missing: install it to download the testers.")
	try:
		# errors="replace": git says the paths and the urls as they are, maybe not in UTF-8.
		result = subprocess.run([program, *args], capture_output=True, encoding="utf-8", errors="replace",
			timeout=timeout, env=env, stdin=subprocess.DEVNULL)
	except subprocess.TimeoutExpired:
		return False, t("git took more than {seconds} s.", seconds=timeout)
	except OSError as error:
		return False, str(error)
	output = (result.stdout + result.stderr).strip()
	return result.returncode == 0, output

def _commit(path):
	ok, output = _git(["-C", str(path), "rev-parse", "HEAD"], timeout=10)
	return output if ok else None

def state(tester, root=None):
	"""MISSING (never downloaded), OUTDATED (another commit than the one of 42pal) or READY.

	Without git, the commit of the copy cannot be read, and no other could be
	downloaded: an update could only fail. The copy there is READY: it runs
	as it is, and its version is checked again once git is back.
	"""
	path = folder(tester, root)
	if not (path / tester.launcher).is_file():
		return MISSING
	if shutil.which("git") is None:
		return READY
	return READY if _commit(path) == tester.commit else OUTDATED

def _changed(path):
	"""True when the copy in `path` was changed by hand: git sees a change, or cannot tell.

	What the testers build and cache there (build/, __pycache__) is in their
	.gitignore: git status does not show it.
	"""
	ok, output = _git(["-C", str(path), "status", "--porcelain"], timeout=10)
	return not ok or bool(output)

def set_aside(path, when=None):
	"""Move the folder `path` to path.modified-<YYYYmmdd-HHMMSS>; return where it went.

	Like session.set_aside: one set aside before, at the same second, is kept
	too (-2, -3... after the date). when is the date in the name (now).
	"""
	path = Path(path)
	stamp = (when or datetime.now()).strftime("%Y%m%d-%H%M%S")
	target = path.with_name(f"{path.name}.modified-{stamp}")
	number = 1
	while os.path.lexists(target):
		number += 1
		target = path.with_name(f"{path.name}.modified-{stamp}-{number}")
	os.rename(path, target)
	return target

def _remove_stale_clones(folder):
	"""Remove from `folder` the clones of any tester left by an install killed on its way (STALE_CLONE_SECONDS)."""
	now = time.time()
	prefixes = tuple(f".{tester.name}-" for tester in TESTERS)
	try:
		entries = list(Path(folder).iterdir())
	except OSError:
		return
	for entry in entries:
		try:
			stale = entry.name.startswith(prefixes) and entry.is_dir() and not entry.is_symlink() \
				and now - entry.stat().st_mtime > STALE_CLONE_SECONDS
		except OSError:
			continue
		if stale:
			shutil.rmtree(entry, ignore_errors=True)

def install(tester, root=None, environ=None):
	"""Clone the tag of the tester and check its commit; return (ok, why).

	The new copy takes the place of the old one only once checked: a failed
	update keeps the tester as it was. A copy changed by hand is never
	removed: it is set aside (set_aside), and why, empty after an install
	that went well, then says where it is.
	"""
	path = folder(tester, root)
	path.parent.mkdir(parents=True, exist_ok=True)
	_remove_stale_clones(path.parent)
	new = Path(tempfile.mkdtemp(prefix=f".{tester.name}-", dir=path.parent))
	try:
		url = source(tester, environ)
		ok, output = _git(["clone", "--quiet", "--depth", "1", "--branch", tester.tag, url, str(new)], environ)
		if not ok:
			return False, t("{tester} {tag} not found at {url}: {why}", tester=tester.name, tag=tester.tag,
				url=_printable(url),
				why=output.splitlines()[-1] if output else t("git clone failed."))
		commit = _commit(new)
		if commit != tester.commit:
			return False, t("The tag {tag} is at the commit {commit}, not the one expected: nothing was installed.",
				tag=tester.tag, commit=(commit or "?")[:12])
		kept = None
		if path.exists():
			if _changed(path):
				kept = set_aside(path)
			else:
				shutil.rmtree(path)
		new.rename(path)
		if kept:
			# The path as the student can type it, with no /home/<login> on the screen.
			return True, t("Your changes to {tester} were kept in {folder}.", tester=tester.name,
				folder=_printable(home_as_tilde(str(kept))))
		return True, ""
	finally:
		shutil.rmtree(new, ignore_errors=True)

@dataclass
class Check:
	"""A check of the subject: OK and KO are counted, WARN and SKIP are not."""
	key: str
	group: str
	label: str
	status: str
	detail: str

@dataclass
class TestCase:
	"""A test of the tester: PASS, INFO (an undefined case, not counted), or a failure."""
	name: str
	status: str
	detail: str
	# The operations of a run that has some (a benchmark of push_swap), else None.
	ops: int = None

	@property
	def function(self):
		return self.name.split("/", 1)[0]

	@property
	def short_name(self):
		return self.name.split("/", 1)[-1]

	@property
	def bad(self):
		"""A failure: WARN (to look at) and INFO are not counted."""
		return self.status not in ("PASS", "INFO", "WARN")

@dataclass
class Function:
	"""The tests of a function, in the order of the tester."""
	name: str
	tests: list

	@property
	def bad(self):
		return [test for test in self.tests if test.bad]

	@property
	def warnings(self):
		return [test for test in self.tests if test.status == "WARN"]

	@property
	def total(self):
		"""The tests counted: an undefined case (INFO) is not."""
		return sum(test.status != "INFO" for test in self.tests)

	@property
	def passed(self):
		return self.total - len(self.bad)

@dataclass
class Report:
	"""What a tester found; error is (title, detail) when it could not run."""
	checks: list
	tests: list
	error: tuple = None
	notes: list = None
	log: str = None
	lang: str = "en"
	# What the tester printed, and its JSON as it is.
	output: str = ""
	data: dict = None
	# The suites as the tester names and draws them (suites_of), when it gives them.
	suites: list = None
	# The tests of the last plan of --stream (0 when none came), None for a run not streamed: its JSON has no plan.
	planned: int = None
	# Those of them that count (Progress.tests_counted): None when the plan does not say, or for a run not streamed.
	counted: int = None

	@property
	def names(self):
		"""{suite: its name}: BUFFER_SIZE=1 for buffer_1, when the tester gives its names."""
		return {row["key"]: row["name"] for row in self.suites or ()}

	@property
	def functions(self):
		functions = []
		for test in self.tests:
			if test.function == "info":
				continue
			if not functions or functions[-1].name != test.function:
				functions.append(Function(test.function, []))
			functions[-1].tests.append(test)
		return functions

	@property
	def info(self):
		return [test for test in self.tests if test.function == "info"]

	@property
	def conformity_score(self):
		"""(OK, OK + KO): WARN and SKIP are not counted."""
		counted = [check for check in self.checks if check.status in ("OK", "KO")]
		return sum(check.status == "OK" for check in counted), len(counted)

	@property
	def never_ran(self):
		"""How many tests of the plan that count never ran: the tester stopped before them (its test runner killed).

		The plan says how many of its tests count (counted): those outside
		info that never ran are the counted ones minus those outside info
		that came, never more than the tests that never ran. When it does not
		say, every test that never ran counts. A complete run has none.
		"""
		if self.planned is None:
			return 0
		missing = max(0, self.planned - len(self.tests))
		if self.counted is None or not missing:
			return missing
		return min(missing, max(0, self.counted - sum(test.function != "info" for test in self.tests)))

	@property
	def test_score(self):
		"""The tests passed out of those counted and those that count that never ran: an undefined case (INFO) is not.

		A test that never ran is not passed. When the plan does not say which
		of its tests count, the undefined cases among them cannot be known:
		they all count.
		"""
		counted = [test for test in self.tests if test.function != "info" and test.status != "INFO"]
		return sum(not test.bad for test in counted), len(counted) + self.never_ran

	@property
	def passed(self):
		return (self.error is None and all(check.status != "KO" for check in self.checks)
			and not any(test.bad for test in self.tests) and not self.never_ran)

# The events of --stream that 42pal knows (docs/CONTRACT.md). Progress.update reads step, plan, check
# and test; start, phase and error change nothing: the error comes from the JSON at the end. A tester
# with a new event is checked against this list (tests/test_tester_goldens.py) before 42pal pins it.
EVENTS = ("start", "step", "check", "plan", "phase", "test", "error")

@dataclass
class Progress:
	"""What a tester has done so far, from the events it gives with --stream."""
	# "subject", "build" or "tests": what it is doing.
	step: str = ""
	checks: list = field(default_factory=list)
	tests_total: int = 0
	# Those of them that count (outside info): the counted of the plan, else the sum of its suites, which leave
	# info out; None when the plan does not say. Only for the score: the progress is out of tests_total.
	tests_counted: int = None
	tests_done: int = 0
	# The tests failed so far.
	bad: list = field(default_factory=list)
	# The suites as the tester draws them (from its plan), and for each one (passed, operations) of each test.
	suites: list = field(default_factory=list)
	results: dict = field(default_factory=dict)

	def update(self, event):
		"""Take one event into account; return the Check or the TestCase it gives, or None.

		An event of a wrong shape changes nothing it cannot: a step that is not
		a text, a number of tests that is not a count, a non-object.
		"""
		if not isinstance(event, dict):
			return None
		kind = event.get("event")
		if kind == "step":
			step = event.get("step")
			self.step = _text(step) if isinstance(step, str) else ""
		elif kind == "plan":
			total = _count(event.get("tests"))
			self.tests_total = self.tests_total if total is None else total
			suites = suites_of(event)
			self.suites = suites or self.suites
			counted = _count(event.get("counted"))
			if counted is None and suites:
				counted = sum(row["tests"] for row in suites)
			self.tests_counted = counted
		elif kind == "check":
			check = check_of(event)
			self.checks.append(check)
			return check
		elif kind == "test":
			test = test_case(event)
			self.tests_done += 1
			self.results.setdefault(test.function, []).append((not test.bad, test.ops))
			if test.bad:
				self.bad.append(test)
			return test
		return None

def _printable(text):
	"""`text` as it can be written in UTF-8: a lone surrogate (a JSON "\\udce9", from a file name) becomes "?"."""
	return text.encode("utf-8", "replace").decode("utf-8")

def _text(value):
	"""A value of the JSON of a tester as text that can be printed: nothing for null."""
	return "" if value is None else _printable(str(value))

def _number(value):
	"""An integer of the JSON (true and false are not), else None."""
	return value if isinstance(value, int) and not isinstance(value, bool) else None

def _count(value):
	"""A count of the JSON: an integer of 0 or more, else None."""
	number = _number(value)
	return number if number is not None and number >= 0 else None

def check_of(item):
	"""The Check of a check of the JSON, or of a check event."""
	return Check(_text(item.get("key")), _text(item.get("group")), _text(item.get("label")),
		_text(item.get("status")), _text(item.get("detail")))

def test_case(item):
	"""The TestCase of a test of the JSON, or of a test event."""
	return TestCase(_text(item.get("name")), _text(item.get("status")), _text(item.get("detail")),
		_number(item.get("ops")))

def _levels(row):
	"""The levels of a row of benchmarks, best first: [{key, name, under}], or None."""
	levels = row.get("levels")
	if not isinstance(levels, list):
		return None
	found = [{"key": _text(level["key"]), "name": _text(level.get("name") or level["key"]), "under": level["under"]}
		for level in levels if isinstance(level, dict) and "key" in level and _number(level.get("under")) is not None]
	return found or None

def suites_of(data):
	"""The suites a tester names and draws ("suites" of its JSON or of its plan), checked.

	Each one: {key, name, group, label, tests}: its key in the names of the
	tests, its name for the report, its group and its label in the panel, and
	how many tests it has. A row of benchmarks has its levels too (best
	first: {key, name, under}), the unit of its counts and a short name for
	the verdict: its runs are drawn as bars. Nothing when the tester gives none.
	"""
	suites = data.get("suites") if isinstance(data, dict) else None
	rows = []
	for row in suites if isinstance(suites, list) else ():
		if not isinstance(row, dict) or not isinstance(row.get("key"), str):
			continue
		found = {"key": _text(row["key"]), "name": _text(row.get("name") or row["key"]), "group": _text(row.get("group")),
			"label": _text(row.get("label") or row.get("name") or row["key"]), "tests": _count(row.get("tests")) or 0}
		levels = _levels(row)
		if levels:
			found.update(levels=levels, unit=_text(row.get("unit")), short=_text(row.get("short") or found["label"]))
		rows.append(found)
	return rows

def failed(title, detail="", output=""):
	"""A report with only an error."""
	return Report([], [], error=(title, detail), output=output)

def _wrong_shape(data):
	"""Why the JSON `data` of a tester is not of the shape of format 1, or None when it is."""
	for key in ("conformity", "tests", "notes", "suites"):
		if data.get(key) is not None and not isinstance(data[key], list):
			return t('"{field}" is not a list.', field=key)
	for key in ("conformity", "tests"):
		if not all(isinstance(item, dict) for item in data.get(key) or ()):
			return t('An item of "{field}" is not an object.', field=key)
	if data.get("error") is not None and not isinstance(data["error"], dict):
		return t('"{field}" is not an object.', field="error")
	return None

def parse(data, tester, output=""):
	"""The report of the JSON `data` of `tester`: an error when it cannot be read, never an exception.

	Its texts are read as texts whatever they are (a number, null); a list
	or an object that is not one is an error, said with the field.
	"""
	if not isinstance(data, dict):
		return failed(t("{tester} gave results 42pal cannot read.", tester=tester.name),
			t("The results are not a JSON object."), output)
	if data.get("format") not in tester.formats:
		return failed(t("{tester} gave results in format {format}: update 42pal to read them.",
			tester=tester.name, format=_printable(str(data.get("format")))), output=output)
	why = _wrong_shape(data)
	if why:
		return failed(t("{tester} gave results 42pal cannot read.", tester=tester.name), why, output)
	error = data.get("error")
	if error:
		# An error without a title still says something: the tester did not go to the end.
		title = _text(error.get("title"))
		error = (title if title.strip() else t("{tester} stopped before the end.", tester=tester.name),
			_text(error.get("detail")))
	log = data.get("log")
	return Report([check_of(item) for item in data.get("conformity") or ()],
		[test_case(item) for item in data.get("tests") or ()],
		error=error or None,
		notes=[_text(note) for note in data.get("notes") or () if note is not None],
		# Only a text that can be the path of a file: a NUL is in none.
		log=_text(log) if isinstance(log, str) and log and "\0" not in log else None,
		lang=_text(data.get("lang")) if isinstance(data.get("lang"), str) else "en", output=output, data=data,
		suites=suites_of(data))

def run(tester, project, lang="en", root=None, timeout=RUN_TIMEOUT, on_progress=None):
	"""Run the tester on the folder `project`, in the language `lang`; return its Report.

	on_progress(progress, item), when given, is called at each event of a
	tester that streams (a Progress, and the Check or TestCase of the event,
	or None): the results can be shown as they come. The Report at the end
	is the one of the JSON file. Whatever goes wrong is a Report with an
	error, never an exception: a tester never ends 42pal.
	"""
	try:
		return _run(tester, project, lang, root, timeout, on_progress)
	except Exception as error:
		return failed(t("{tester} failed in an unexpected way.", tester=tester.name), f"{type(error).__name__}: {error}")

def _run(tester, project, lang, root, timeout, on_progress):
	path = folder(tester, root)
	launcher = path / tester.launcher
	if not launcher.is_file():
		return failed(t("{tester} is not installed.", tester=tester.name))
	with tempfile.TemporaryDirectory(prefix="42pal-tester-") as scratch:
		results = Path(scratch) / "results.json"
		command = ([sys.executable] if tester.python else []) + [str(launcher), str(project), "--json", str(results),
			"--no-color", "--lang", lang]
		# Only the version of 42pal is sure to know --stream: an older one kept gives its results at the end.
		streaming = on_progress is not None and tester.streams and _commit(path) == tester.commit
		try:
			output, timed_out, progress = _execute(command + ["--stream"] if streaming else command, path, timeout,
				on_progress if streaming else None)
		except OSError as error:
			return failed(t("{tester} could not start.", tester=tester.name), str(error))
		if timed_out:
			return failed(t("{tester} took more than {seconds} s.", tester=tester.name, seconds=timeout))
		try:
			text = results.read_bytes()
		except OSError:
			return failed(t("{tester} gave no results.", tester=tester.name), _tail(output), output)
		try:
			data = json.loads(text.decode("utf-8"))
		except (ValueError, RecursionError) as error:
			# There, but not JSON 42pal can read: not UTF-8, not JSON, a number too long, nested too deep.
			# What the tester printed after it: its traceback, when it broke while writing them.
			detail = "\n\n".join(part for part in (str(error), _tail(output)) if part)
			return failed(t("{tester} gave results 42pal cannot read.", tester=tester.name), detail, output)
	report = parse(data, tester, output)
	# The total of the tests comes from the plan: those that never ran are not passed. Not for an error of 42pal.
	if progress is not None and report.data is not None:
		report.planned, report.counted = progress.tests_total, progress.tests_counted
	return report

def visualizer_command(tester, project, lang="en", root=None):
	"""The command that opens the visualizer of the tester on `project`, or None (no visualizer, not installed)."""
	launcher = folder(tester, root) / tester.launcher
	if not tester.visualizer or not launcher.is_file():
		return None
	return ([sys.executable] if tester.python else []) + [str(launcher), str(project), *tester.visualizer,
		"--lang", lang]

def _execute(command, cwd, timeout, on_progress=None):
	"""Run `command` in a session of its own; return (what it printed, True when it took too long, its Progress).

	With on_progress, each event of --stream goes to it as it comes, and only
	the other lines are kept; the Progress is the one at the end (None
	without on_progress). The whole session (the tester and everything it
	started) is killed once the tester ends, takes more than `timeout` s, or
	something fails here: nothing is left running, and a process that keeps
	the output open cannot hold 42pal. 42pal stopped (its terminal closed,
	SIGTERM) kills it too, from whatever thread (run_program): then Stopped.
	"""
	timed_out = threading.Event()
	output = []
	progress = Progress() if on_progress is not None else None

	def read(process):
		"""What the tester prints, until its output closes: the events to on_progress, the rest to output."""
		def watch():
			"""The end of the tester, or its time up: then the rest of its session goes too, and its output closes."""
			try:
				process.wait(timeout)
			except subprocess.TimeoutExpired:
				timed_out.set()
			kill_group(process.pid)

		watcher = threading.Thread(target=watch, daemon=True)
		watcher.start()
		try:
			if on_progress is not None:
				on_progress(progress, None)
			for line in process.stdout:
				event = _event(line) if on_progress is not None else None
				if event is None:
					output.append(line)
					continue
				item = progress.update(event)
				on_progress(progress, item)
		finally:
			kill_group(process.pid)
			process.stdout.close()
			watcher.join()

	run_program(command, read, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace",
		stdin=subprocess.DEVNULL, cwd=cwd)
	return "".join(output), timed_out.is_set(), progress

def _event(line):
	"""The event of a line of --stream, or None for any other line."""
	if not line.startswith("{"):
		return None
	try:
		event = json.loads(line)
	except (ValueError, RecursionError):
		return None
	return event if isinstance(event, dict) and "event" in event else None

def _tail(text, lines=20):
	return "\n".join(text.strip().splitlines()[-lines:])

# Folders never looked into for a project: besides the hidden ones, those of tools.
SKIPPED_FOLDERS = {"node_modules", "__pycache__", "venv", "snap", "Library", "go", "miniconda3", "anaconda3"}

def is_folder(path):
	"""True when `path` is a folder; False when that cannot be known, never an error.

	pathlib's is_dir and is_file raise on a path in a folder that cannot be
	read (PermissionError) or on a name too long: os.path's say False.
	Whatever a student types goes through them.
	"""
	return os.path.isdir(path)

def has_marker(tester, folder):
	"""True when `folder` looks like a project of the tester: its marker file, speaking of the project if need be.

	Never an error: a folder that cannot be read, a NUL, a name too long are no project.
	"""
	if not tester.marker:
		return False
	path = os.path.join(folder, tester.marker)
	if not os.path.isfile(path):
		return False
	if not tester.marker_text:
		return True
	try:
		with open(path, encoding="utf-8", errors="replace") as marker:
			return tester.marker_text in marker.read(20000)
	except (OSError, ValueError):
		return False

def find_projects(tester, root=None, depth=4, limit=5000):
	"""The folders under `root` (the home folder) that have the marker of the tester, the nearest first."""
	return list(iter_projects(tester, root, depth, limit))

def iter_projects(tester, root=None, depth=4, limit=5000, stop=None):
	"""The folders that have the marker of the tester, each one as soon as it is found.

	Breadth first, `depth` levels at most, `limit` folders read at most: a
	big home folder stays quick. Hidden folders and SKIPPED_FOLDERS are not
	looked into, nor folders that cannot be read. stop: a function asked
	before each folder is read; once it says True, the walk ends (the
	screen that looks for them is gone).
	"""
	if not tester.marker:
		return
	level = [Path(root or Path.home())]
	read = 0
	for _ in range(depth + 1):
		below = []
		for folder in level:
			if stop is not None and stop():
				return
			try:
				entries = sorted(os.scandir(folder), key=lambda entry: entry.name)
			except OSError:
				continue
			read += 1
			if any(entry.name == tester.marker for entry in entries) and has_marker(tester, folder):
				yield folder
			below += [Path(entry.path) for entry in entries if not entry.name.startswith(".")
				and entry.name not in SKIPPED_FOLDERS and _is_folder(entry)]
			if read >= limit:
				return
		level = below

def _is_folder(entry):
	try:
		return entry.is_dir(follow_symlinks=False)
	except OSError:
		return False

def project_choices(tester, settings_file=None, root=None):
	"""The folders to offer: the last one tested (when it is still there), then those found."""
	choices = []
	last = last_project(tester, settings_file)
	if last and is_folder(last):
		choices.append(Path(last))
	choices += [path for path in find_projects(tester, root) if path not in choices]
	return choices

def tester_language(tester, code):
	"""The language for the tester: the one of 42pal when the tester speaks it, else English."""
	return code if code in tester.languages else "en"

def last_project(tester, path=None):
	"""The project the tester was run on last, or None."""
	value = (settings.load(path).get("testers") or {}).get(tester.name) or {}
	return value.get("project") if isinstance(value, dict) else None

def remember_project(tester, project, path=None):
	"""Keep the project, to offer it the next time."""
	saved = settings.load(path).get("testers") or {}
	saved = dict(saved) if isinstance(saved, dict) else {}
	saved[tester.name] = {**(saved.get(tester.name) or {}), "project": str(project)}
	settings.save({"testers": saved}, path)
