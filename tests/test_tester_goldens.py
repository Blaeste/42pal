"""The outputs of the four testers at the tags 42pal pins, through 42pal's own reading and drawing.

tests/data/testers/<name>/ holds what a tester gave 42pal on two runs,
recorded by tools/record_tester_goldens.py with the arguments of 42pal and
--stream: project/ on the tester's own fake project, error/ on an empty
folder, where it cannot run and says why. Each run has stream.jsonl (its
events, one a line) and results.json (its JSON); recorded.json says the
tag, the commit, the command and the exit code.

A fake launcher gives them back to the real testers.run: the events go
through Progress, the JSON through parse, and both are drawn by display
and in the TesterScreen, as for a student. A golden of another version
than the pin, or an event 42pal does not know, fails: re-record after each
new pin (docs/CONTRACT.md).

Run all the tests from the project root with: python3 -m unittest -v
"""

import io
import json
import re
import tempfile
import threading
import unittest
from dataclasses import replace
from pathlib import Path
from unittest import mock

import pal42.cli  # noqa: F401  (puts vendor/ in Python's path)
from pal42 import testers
from pal42.cli import display
from pal42.cli.tui import TesterScreen
from rich.console import Console
from tests.test_testers import DefaultState
from tests.test_tui import FullScreenTest, log_text, screen_test

GOLDENS = Path(__file__).resolve().parent / "data" / "testers"
RUNS = ("project", "error")
RECORD = "python3 tools/record_tester_goldens.py"
# The statuses of a test that are no failure; any other one (FAIL, OOB, CRASH, LEAK...) is one.
NOT_BAD = ("PASS", "INFO", "WARN")
# The events every tester gives over its two runs; phase comes from some of them only.
EVERY_TESTER_GIVES = {"start", "step", "check", "plan", "test", "error"}

# Never the real ~/.42pal (tests/test_testers.py).
DEFAULT_STATE = DefaultState()

def setUpModule():
	DEFAULT_STATE.start()

def tearDownModule():
	DEFAULT_STATE.stop()

# The fake launcher of a golden run: it writes how 42pal ran it, then gives the events (with --stream) and the JSON.
REPLAY = """import json, os, shutil, sys
args = sys.argv[1:]
with open({called!r}, "w", encoding="utf-8") as called:
	json.dump({{"args": args, "cwd": os.getcwd()}}, called)
if "--stream" in args:
	with open(os.path.join({golden!r}, "stream.jsonl"), "rb") as stream:
		sys.stdout.buffer.write(stream.read())
		sys.stdout.flush()
shutil.copyfile(os.path.join({golden!r}, "results.json"), args[args.index("--json") + 1])
"""

class Golden:
	"""A recorded run of a tester: its events and its JSON."""

	def __init__(self, tester, run):
		self.tester = tester
		self.run = run
		self.folder = GOLDENS / tester.name / run
		lines = (self.folder / "stream.jsonl").read_text(encoding="utf-8").splitlines()
		self.events = [json.loads(line) for line in lines if line.strip()]
		self.data = json.loads((self.folder / "results.json").read_text(encoding="utf-8"))

	def of(self, kind):
		return [event for event in self.events if event.get("event") == kind]

	@property
	def bad(self):
		"""The test events of a failure."""
		return [event for event in self.of("test") if event["status"] not in NOT_BAD]

	@property
	def planned(self):
		"""The tests of its last plan, or None without a plan."""
		plans = self.of("plan")
		return plans[-1]["tests"] if plans else None

	@property
	def counted(self):
		"""The tests of its last plan that count: its counted, else the sum of its suites (info left out), else None."""
		plans = self.of("plan")
		if not plans:
			return None
		if "counted" in plans[-1]:
			return plans[-1]["counted"]
		return sum(row["tests"] for row in plans[-1]["suites"]) if plans[-1].get("suites") else None

	@property
	def plan_suites(self):
		"""The suites of the last plan that has some."""
		plans = [event["suites"] for event in self.of("plan") if event.get("suites")]
		return plans[-1] if plans else []

# libfterator on its fake whose ft_lstmap kills its parent (recorded by hand at v2.2.3; v2.2.4 runs the same tests in
# the same order): its test runner dies after 490 of its 539 tests. Its events and its JSON are those of its golden
# cut there, then this error.
STOPPED_AT = 490
STOPPED_DETAIL = "The test runner: killed by SIGKILL.\nThis run is not a pass: run it again."

class Cut(Golden):
	"""The project golden of `tester` as if it stopped after its first `at` tests, written in `folder`.

	Its events up to its at-th test and those that came before the next one
	(those of the real run, name by name, its plans where they came), then
	`error` when given: last in the events, in the JSON with its first `at`
	results. With counted false, its plans lose their counted, as those of
	a tester that does not give it.
	"""

	def __init__(self, folder, tester, at, error=None, counted=True, run="cut"):
		self.tester = testers.find(tester)
		self.run = run
		self.folder = Path(folder)
		whole = load(self.tester, "project")
		tests = [number for number, event in enumerate(whole.events) if event["event"] == "test"]
		end = tests[at] if at < len(tests) else len(whole.events)
		events = whole.events[:end] + ([{"event": "error", **error}] if error else [])
		self.events = [event if counted or event["event"] != "plan"
			else {name: value for name, value in event.items() if name != "counted"} for event in events]
		self.data = dict(whole.data, tests=whole.data["tests"][:at], error=error)
		self.folder.mkdir(parents=True)
		(self.folder / "stream.jsonl").write_text("".join(json.dumps(event, ensure_ascii=False) + "\n"
			for event in self.events), encoding="utf-8")
		(self.folder / "results.json").write_text(json.dumps(self.data, ensure_ascii=False), encoding="utf-8")

def stopped(folder, counted=True):
	"""libfterator's project golden as its test runner stops after STOPPED_AT tests: its error comes last.

	Its plan of 539 tests as libfterator v2.2.4 gives it, with counted, the
	499 outside info/ (they come first, the 40 undefined cases last), or
	without counted, a plan with neither counted nor suites (libfterator up
	to v2.2.3).
	"""
	whole = load(testers.find("libfterator"), "project")
	error = {"title": f"The tests stopped before the end: {STOPPED_AT} result(s) for {whole.planned} test(s).",
		"detail": STOPPED_DETAIL}
	return Cut(folder, "libfterator", STOPPED_AT, error, counted, "stopped" if counted else "stopped-uncounted")

_LOADED = {}

def load(tester, run):
	key = (tester.name, run)
	if key not in _LOADED:
		_LOADED[key] = Golden(tester, run)
	return _LOADED[key]

def recorded(tester):
	return json.loads((GOLDENS / tester.name / "recorded.json").read_text(encoding="utf-8"))

def stale(tester):
	"""Why the goldens of `tester` are not of the version 42pal pins, or None when they are.

	The tag and the commit of recorded.json, the version of each JSON and of
	each start event: each one must be the pin.
	"""
	info = recorded(tester)
	seen = [("recorded.json", info.get("tag"), info.get("commit"))]
	for run in RUNS:
		golden = load(tester, run)
		seen.append((f"{run}/results.json", f"v{golden.data.get('version')}", None))
		start = golden.of("start")
		seen.append((f"{run}/stream.jsonl", f"v{start[0].get('version')}" if start else "no start event", None))
	for where, tag, commit in seen:
		if tag != tester.tag or commit not in (None, tester.commit):
			version = tag if commit in (None, tester.commit) else f"{tag} at {str(commit)[:12]}"
			return (f"{tester.name}: goldens recorded from {version} ({where}), 42pal pins {tester.tag} at "
				f"{tester.commit[:12]}: run {RECORD} {tester.name}")
	return None

def verdict(data, planned=None, counted=None):
	"""The verdict 42pal must draw for the JSON `data`, worked out from the JSON alone.

	The levels of the benchmarks are the tester's own (its "bench", which
	42pal never reads): 42pal works them out again from the operations of
	the runs and the levels of the suites, and must find the same. planned:
	the tests of the last plan, when the run stopped before them all (they
	never ran: none of them passed); counted: those of them that count,
	when the plan says it (then only those outside info that never ran are
	added).
	"""
	checks = data.get("conformity") or []
	tests = data.get("tests") or []
	functions = [test for test in tests if test["name"].split("/")[0] != "info"]
	never_ran = max(0, planned - len(tests)) if planned is not None else 0
	if counted is not None and never_ran:
		never_ran = min(never_ran, max(0, counted - len(functions)))
	good = not data.get("error") and all(check["status"] != "KO" for check in checks) \
		and all(test["status"] in NOT_BAD for test in tests) and not never_ran
	scores = []
	if checks:
		scores.append(f"subject {sum(check['status'] == 'OK' for check in checks)}/"
			f"{sum(check['status'] in ('OK', 'KO') for check in checks)}")
	if functions:
		counted = [test for test in functions if test["status"] != "INFO"]
		scores.append(f"tests {sum(test['status'] in NOT_BAD for test in counted)}/{len(counted) + never_ran}")
	if tests:
		scores += [f"{size}: {bench['level']}" for size, bench in (data.get("bench") or {}).items()]
	return ("✓ OK" if good else "✗ KO") + ("  " + " · ".join(scores) if scores else "")

def install_replay(tester, golden, root):
	"""The fake launcher of `golden` in the folder of the tester under `root`; return (the tester to run, called.json).

	It is a Python script: the tester runs it with the Python of 42pal, with
	the arguments it gives any tester.
	"""
	folder = testers.folder(tester, root)
	folder.mkdir(parents=True, exist_ok=True)
	called = Path(root) / f"{tester.name}-called.json"
	(folder / tester.launcher).write_text(REPLAY.format(called=str(called), golden=str(golden.folder)),
		encoding="utf-8")
	return replace(tester, python=True), called

def replay(tester, run, root, on_progress, golden=None):
	"""Run the golden `run` of `tester` (or `golden`) through the real testers.run; return (its report, how 42pal ran it).

	The commit of the copy is the pin: 42pal asks it to stream.
	"""
	replayed, called = install_replay(tester, golden or load(tester, run), root)
	project = Path(root) / "project"
	project.mkdir(exist_ok=True)
	with mock.patch.object(testers, "_commit", return_value=tester.commit):
		report = testers.run(replayed, project, "en", root, on_progress=on_progress)
	return report, json.loads(called.read_text(encoding="utf-8"))

def panel_lines(rows):
	"""For each row of the JSON's `suites`, a pattern of its line in the panel: its label first.

	The label is the one of the JSON (never its name), cut as display._cells cuts it, to the room
	of its group (22 characters at most); a benchmark row has its label whole.
	"""
	for row in rows:
		label = row["label"]
		room = min(22, max(len(other["label"]) for other in rows if other["group"] == row["group"]))
		if not row.get("levels") and len(label) > room:
			label = label[:room - 1] + "…"
		yield rf"(?m)^ {re.escape(label)}\s"

def plain(lines, width=120):
	"""What rich prints of `lines` (a list, or one thing), without colors."""
	console = Console(file=io.StringIO(), width=width, color_system=None)
	for line in lines if isinstance(lines, list) else [lines]:
		console.print(line)
	return console.file.getvalue()

class TestTheGoldens(unittest.TestCase):
	"""The goldens are those of the testers 42pal pins, and give only what 42pal knows."""

	def test_each_tester_has_its_goldens_and_only_them(self):
		self.assertEqual(sorted(path.name for path in GOLDENS.iterdir()), sorted(t.name for t in testers.TESTERS),
			f"tests/data/testers/ must hold a folder for each tester of pal42/testers.py: run {RECORD}")
		for tester in testers.TESTERS:
			for run in RUNS:
				for name in ("stream.jsonl", "results.json"):
					self.assertTrue((GOLDENS / tester.name / run / name).is_file(),
						f"{tester.name}: {run}/{name} is missing: run {RECORD} {tester.name}")

	def test_they_are_of_the_version_42pal_pins(self):
		for tester in testers.TESTERS:
			with self.subTest(tester=tester.name):
				why = stale(tester)
				if why:
					self.fail(why)

	def test_every_event_is_one_42pal_knows(self):
		for tester in testers.TESTERS:
			for run in RUNS:
				for number, event in enumerate(load(tester, run).events, 1):
					kind = event.get("event")
					if kind not in testers.EVENTS:
						self.fail(f"{tester.name} {run}/stream.jsonl, line {number}: unknown event {kind!r}. "
							f"42pal knows {', '.join(testers.EVENTS)}: teach it the new one (pal42/testers.py EVENTS, "
							"Progress.update, docs/CONTRACT.md), or fix the tester")

	def test_each_tester_gives_the_events_42pal_reads(self):
		given = set()
		for tester in testers.TESTERS:
			kinds = {event["event"] for run in RUNS for event in load(tester, run).events}
			self.assertEqual(EVERY_TESTER_GIVES - kinds, set(), f"{tester.name} no longer gives these events")
			given |= kinds
		# The events no tester gives any more: those 42pal does not know fail test_every_event_is_one_42pal_knows.
		self.assertEqual(set(testers.EVENTS) - given, set(), "no tester gives these events any more")

	def test_a_run_starts_with_start_and_an_error_comes_last(self):
		for tester in testers.TESTERS:
			for run in RUNS:
				with self.subTest(tester=tester.name, run=run):
					golden = load(tester, run)
					start = golden.events[0]
					self.assertEqual((start["event"], start["tester"], start["lang"]), ("start", tester.name, "en"))
					self.assertEqual((golden.data["format"], golden.data["tester"], golden.data["lang"]),
						(1, tester.name, "en"))
					if run == "project":
						self.assertEqual(golden.of("error"), [])
						self.assertIsNone(golden.data["error"])
						continue
					error = golden.events[-1]
					self.assertEqual(error["event"], "error")
					self.assertEqual((error["title"], error["detail"]),
						(golden.data["error"]["title"], golden.data["error"]["detail"]))
					self.assertEqual((golden.of("test"), golden.data["tests"]), ([], []))

	def test_the_events_give_the_tests_and_the_checks_of_the_json(self):
		"""The live view and the report say the same: the tests in the same order, the checks maybe not."""
		for tester in testers.TESTERS:
			for run in RUNS:
				with self.subTest(tester=tester.name, run=run):
					golden = load(tester, run)
					self.assertEqual([(e["name"], e["status"], e["detail"]) for e in golden.of("test")],
						[(t["name"], t["status"], t["detail"]) for t in golden.data["tests"]])
					fields = ("key", "group", "label", "status", "detail")
					self.assertEqual(sorted(tuple(e[f] for f in fields) for e in golden.of("check")),
						sorted(tuple(c[f] for f in fields) for c in golden.data["conformity"]))

class TestTheReplay(unittest.TestCase):
	"""The goldens through the real testers.run, Progress and parse."""

	def setUp(self):
		folder = tempfile.TemporaryDirectory()
		self.addCleanup(folder.cleanup)
		self.root = Path(folder.name)

	def replay(self, tester, run):
		"""(report, the last Progress, the items given to on_progress, how 42pal ran the tester)."""
		progress, items = [], []

		def on_progress(now, item):
			progress[:] = [now]
			items.append(item)

		report, called = replay(tester, run, self.root / tester.name / run, on_progress)
		return report, progress[0], items, called

	def test_42pal_runs_it_as_it_was_recorded(self):
		"""The arguments of 42pal, in the folder of the tester; the recording added only the tester's options."""
		for tester in testers.TESTERS:
			for run in RUNS:
				with self.subTest(tester=tester.name, run=run):
					root = self.root / tester.name / run
					_, _, _, called = self.replay(tester, run)
					args = called["args"]
					ours = [f"<tester>/{tester.launcher}"] + ["<results>" if before == "--json" else
						"<project>" if arg == str(root / "project") else arg for before, arg in zip([""] + args, args)]
					command = recorded(tester)["runs"][run]["command"]
					self.assertEqual(command[:len(ours)], ours)
					self.assertEqual(ours[2:], ["--json", "<results>", "--no-color", "--lang", "en", "--stream"])
					self.assertEqual(Path(called["cwd"]).resolve(), testers.folder(tester, root).resolve())

	def test_the_events_make_the_progress(self):
		for tester in testers.TESTERS:
			for run in RUNS:
				with self.subTest(tester=tester.name, run=run):
					golden = load(tester, run)
					_, progress, items, _ = self.replay(tester, run)
					# None first, then a Check for each check, a TestCase for each test, None for the others.
					kinds = {"check": "Check", "test": "TestCase"}
					self.assertEqual([type(item).__name__ if item is not None else None for item in items],
						[None] + [kinds.get(event["event"]) for event in golden.events])
					self.assertEqual(progress.step, golden.of("step")[-1]["step"])
					self.assertEqual([(c.key, c.status) for c in progress.checks],
						[(e["key"], e["status"]) for e in golden.of("check")])
					plans = golden.of("plan")
					self.assertEqual(progress.tests_total, plans[-1]["tests"] if plans else 0)
					self.assertEqual(progress.tests_done, len(golden.of("test")))
					self.assertEqual([test.name for test in progress.bad], [e["name"] for e in golden.bad])
					self.assertEqual([row["key"] for row in progress.suites], [s["key"] for s in golden.plan_suites])

	def test_the_json_makes_the_report(self):
		for tester in testers.TESTERS:
			for run in RUNS:
				with self.subTest(tester=tester.name, run=run):
					data = load(tester, run).data
					report, _, _, _ = self.replay(tester, run)
					error = data["error"]
					self.assertEqual(report.error, (error["title"], error["detail"]) if error else None)
					self.assertEqual([(c.key, c.status) for c in report.checks],
						[(c["key"], c["status"]) for c in data["conformity"]])
					self.assertEqual([(t.name, t.status, t.ops) for t in report.tests],
						[(t["name"], t["status"], t.get("ops")) for t in data["tests"]])
					self.assertEqual(report.notes, data["notes"])
					self.assertEqual(report.log, data["log"])
					self.assertEqual([row["key"] for row in report.suites], [s["key"] for s in data.get("suites") or []])
					self.assertEqual(report.passed, verdict(data).startswith("✓"))

	def test_the_plain_report(self):
		for tester in testers.TESTERS:
			for run in RUNS:
				with self.subTest(tester=tester.name, run=run):
					data = load(tester, run).data
					report, _, _, _ = self.replay(tester, run)
					text = plain(display.tester_report(report, tester, self.root))
					self.assertIn(f"{tester.name} · ", text)
					self.assertIn(verdict(data), text)
					if data["error"]:
						self.assertIn("✗ " + data["error"]["title"], text)
						for line in data["error"]["detail"].splitlines():
							self.assertIn(line, text)
					for check in data["conformity"]:
						self.assertIn(check["group"], text)
						self.assertIn(check["label"], text)
					names = {row["key"]: row["name"] for row in data.get("suites") or []}
					benchmarks = {row["key"] for row in data.get("suites") or [] if row.get("levels")}
					for function in {test["name"].split("/")[0] for test in data["tests"]} - benchmarks - {"info"}:
						self.assertIn(names.get(function) or tester.prefix + function, text)
					if any(test["name"].startswith("info/") for test in data["tests"]):
						self.assertIn("Undefined cases, not counted", text)
					for note in data["notes"]:
						self.assertIn("! " + note, text)
					self.assertEqual("Full log:" in text, bool(data["log"]))

	def test_a_run_that_stops_is_out_of_the_tests_it_planned(self):
		"""libfterator's test runner killed after 490 of its 539 tests: 490 out of 539 live, and in the report.

		Its plan without counted (libfterator up to v2.2.3), with no suites
		either: the tests that never ran are not passed, they count in the
		totals, and make the verdict KO, as its error does.
		"""
		golden = stopped(self.root / "stopped", counted=False)
		self.assertIsNone(golden.counted)
		last = []

		def on_progress(progress, item):
			last[:] = [progress]

		report, _ = replay(golden.tester, golden.run, self.root / "run", on_progress, golden)
		self.assertIn("libfterator · tests 490/539 ", display.tester_progress(golden.tester, last[0]))
		self.assertEqual((report.planned, len(report.tests)), (539, 490))
		self.assertEqual(report.error, (golden.data["error"]["title"], STOPPED_DETAIL))
		text = plain(display.tester_report(report, golden.tester, self.root))
		self.assertIn("✗ The tests stopped before the end: 490 result(s) for 539 test(s).", text)
		self.assertIn("killed by SIGKILL", text)
		# 109 of the 490 that ran pass (a fake libft), and the 49 that never ran do not: the undefined cases
		# that were to come last are among them.
		self.assertIn("The functions 109/539", text)
		self.assertIn("✗ KO  subject 29/29 · tests 109/539", text)
		self.assertEqual(verdict(golden.data, golden.planned), "✗ KO  subject 29/29 · tests 109/539")

	def test_a_run_that_stops_is_out_of_the_tests_that_count(self):
		"""The same run with the plan of v2.2.4, 499 tests counted: 490 out of 539 live, 109 out of 499 in the report.

		As libfterator's own summary says it: the 9 functions tests that never
		ran are not passed, the 40 undefined cases are not counted.
		"""
		golden = stopped(self.root / "stopped")
		self.assertEqual(golden.counted, 499)
		last = []

		def on_progress(progress, item):
			last[:] = [progress]

		report, _ = replay(golden.tester, golden.run, self.root / "run", on_progress, golden)
		self.assertIn("libfterator · tests 490/539 ", display.tester_progress(golden.tester, last[0]))
		self.assertEqual((report.planned, report.counted, len(report.tests), report.never_ran), (539, 499, 490, 9))
		text = plain(display.tester_report(report, golden.tester, self.root))
		self.assertIn("✗ The tests stopped before the end: 490 result(s) for 539 test(s).", text)
		self.assertIn("The functions 109/499", text)
		self.assertIn("✗ KO  subject 29/29 · tests 109/499", text)
		self.assertEqual(verdict(golden.data, golden.planned, golden.counted), "✗ KO  subject 29/29 · tests 109/499")

	def test_the_suites_of_a_plan_are_its_tests_that_count(self):
		"""The -erators give no counted: the sum of the suites of their plan is their tests outside info.

		Each one leaves its suite info out of the rows of its plan, and counts
		it in its tests: the last plan of a complete run says the tests of
		the JSON outside info.
		"""
		for tester in testers.TESTERS:
			golden = load(tester, "project")
			if not golden.plan_suites:
				continue
			with self.subTest(tester=tester.name):
				plan = golden.of("plan")[-1]
				self.assertNotIn("counted", plan)
				functions = [test for test in golden.data["tests"] if test["name"].split("/")[0] != "info"]
				self.assertEqual(golden.counted, len(functions))
				self.assertEqual(plan["tests"] - golden.counted, len(golden.data["tests"]) - len(functions))

	def test_an_erator_that_stops_is_out_of_its_tests_that_count(self):
		"""Each -erator cut halfway through the tests after its last plan, then just before its undefined cases.

		Halfway: the total of the complete run (the suites give it), the tests
		that count and never ran not passed. Before the undefined cases: what
		never ran is not counted, and the verdict is that of the complete run.
		"""
		for tester in testers.TESTERS:
			golden = load(tester, "project")
			if not golden.plan_suites:
				continue
			whole, _ = replay(tester, "project", self.root / tester.name / "whole", lambda progress, item: None)
			tests = [event for event in golden.events if event["event"] in ("plan", "test")]
			after_plan = len([event for event in tests[:max(number for number, event in enumerate(tests)
				if event["event"] == "plan")] if event["event"] == "test"])
			first_info = next(number for number, test in enumerate(golden.data["tests"])
				if test["name"].startswith("info/"))
			for at in ((after_plan + len(golden.data["tests"])) // 2, first_info):
				with self.subTest(tester=tester.name, at=at):
					cut = Cut(self.root / tester.name / f"cut-{at}", tester.name, at)
					report, _ = replay(tester, f"cut-{at}", self.root / tester.name / f"run-{at}",
						lambda progress, item: None, cut)
					self.assertEqual((report.planned, report.counted), (golden.planned, golden.counted))
					functions = [test for test in cut.data["tests"] if test["name"].split("/")[0] != "info"]
					self.assertEqual(report.never_ran, golden.counted - len(functions))
					self.assertEqual(report.test_score[1], whole.test_score[1])
					if report.never_ran:
						self.assertFalse(report.passed)
					else:
						self.assertEqual(display.tester_verdict(report), display.tester_verdict(whole))
			self.assertEqual(report.never_ran, 0)

	def test_a_test_planned_to_count_that_never_ran_counts(self):
		"""A known limit: Printerator's malloc_failures/no_malloc, in a suite, ends as an undefined case at run time.

		Its ft_printf never calls malloc. Cut just before it, 42pal cannot know
		it: it counts as a test that never ran, one more than the complete run.
		"""
		tester = testers.find("printerator")
		golden = load(tester, "project")
		at = next(number for number, test in enumerate(golden.data["tests"]) if test["name"] == "malloc_failures/no_malloc")
		self.assertEqual(golden.data["tests"][at]["status"], "INFO")
		whole, _ = replay(tester, "project", self.root / "whole", lambda progress, item: None)
		report, _ = replay(tester, "cut", self.root / "run", lambda progress, item: None, Cut(self.root / "cut", tester.name, at))
		self.assertEqual(report.never_ran, 1)
		self.assertEqual(report.test_score[1], whole.test_score[1] + 1)

	def test_the_benchmarks_are_those_the_tester_finds(self):
		"""42pal works the levels and the counts out again (it never reads "bench"): the same as the tester's."""
		tester = testers.find("pushterator")
		data = load(tester, "project").data
		self.assertTrue(data["bench"], "Pushterator gives its benchmarks no more")
		report, progress, _, _ = self.replay(tester, "project")
		text = plain(display.tester_report(report, tester, self.root))
		done = {}
		for test in report.tests:
			done.setdefault(test.function, []).append((not test.bad, test.ops))
		panel = display.tester_panel(report.suites, done).plain
		rows = {row["key"]: row for row in report.suites if row.get("levels")}
		self.assertEqual(sorted(rows), sorted(f"bench_{size}" for size in data["bench"]))
		for size, bench in data["bench"].items():
			row = rows[f"bench_{size}"]
			counts = f"best {bench['best']} · average {bench['average']} · worst {bench['worst']}"
			self.assertRegex(text, rf"{row['label']}\s+{bench['level']}\s+{counts}")
			self.assertIn(f"{row['label']}   {bench['level']}", panel)
			self.assertIn(counts, panel)
			self.assertEqual(len(bench["counts"]), len(progress.results[row["key"]]))

	def test_the_progress_line(self):
		for tester in testers.TESTERS:
			for run in RUNS:
				with self.subTest(tester=tester.name, run=run):
					golden = load(tester, run)
					_, progress, _, _ = self.replay(tester, run)
					line = display.tester_progress(tester, progress)
					if run == "project":
						done = len(golden.of("test"))
						self.assertIn(f"{tester.name} · tests {done}/{done} ", line)
						self.assertTrue(line.endswith(f" {len(golden.bad)} KO"), line)
					else:
						self.assertEqual(line, f"{tester.name} · the subject: {len(golden.of('check'))} checks")

	def test_the_live_lines(self):
		"""Each check under its group, each failure with its suite: what the TesterScreen writes as they come."""
		for tester in testers.TESTERS:
			for run in RUNS:
				with self.subTest(tester=tester.name, run=run):
					golden = load(tester, run)
					_, progress, items, _ = self.replay(tester, run)
					names = {row["key"]: row["name"] for row in progress.suites}
					lines, group = [], None
					for item in items:
						more, group = display.tester_live_lines(tester, item, group, names)
						if isinstance(item, testers.TestCase) and not item.bad:
							self.assertEqual(more, [], f"{item.name} passed, and is shown live")
						lines += more
					text = plain(lines, width=200)
					for check in golden.of("check"):
						self.assertIn(f"  {check['group']}\n", text)
						self.assertIn(check["label"], text)
					for event in golden.bad:
						function, short = event["name"].split("/", 1)
						self.assertIn(f"{names.get(function) or tester.prefix + function} · {short}", text)

	def test_the_panel_live_ends_as_the_panel_of_the_report(self):
		for tester in testers.TESTERS:
			with self.subTest(tester=tester.name):
				data = load(tester, "project").data
				report, progress, _, _ = self.replay(tester, "project")
				done = {}
				for test in report.tests:
					done.setdefault(test.function, []).append((not test.bad, test.ops))
				panel = display.tester_panel(report.suites, done).plain
				self.assertEqual(display.tester_panel(progress.suites, progress.results).plain, panel)
				for row in data.get("suites") or []:
					self.assertIn(row["group"], panel)
				for line in panel_lines(data.get("suites") or []):
					self.assertRegex(panel, line)

class TestTheTesterScreen(FullScreenTest):
	"""The goldens in the TesterScreen: the checks and the failures as they come, then the report and the panel."""

	async def until(self, pilot, done, what, tries=400):
		for _ in range(tries):
			if done():
				return
			await pilot.pause(0.05)
		self.fail(f"never {what}")

	async def check_screen(self, pilot, tester, run, golden=None):
		golden = golden or load(tester, run)
		root = Path(self.tmp.name) / "replay" / tester.name / run
		finished, release = threading.Event(), threading.Event()
		self.addCleanup(release.set)
		last = []

		def run_it(_tester, project, on_progress):
			def keep(progress, item):
				last[:] = [progress]
				on_progress(progress, item)

			report, _ = replay(tester, run, root, keep, golden)
			finished.set()
			release.wait(30)
			return report

		screen = TesterScreen(tester, root / "project", run_it)
		pilot.app.push_screen(screen)
		try:
			await self.until(pilot, finished.is_set, f"the end of {tester.name} {run}")
			await pilot.pause()
			# Live: the checks under "The subject", the failures under "Failed so far", the counter, the panel.
			text = log_text(screen)
			if golden.of("check"):
				self.assertIn("The subject", text)
				for check in golden.of("check"):
					self.assertIn(check["label"], text)
			names = {row["key"]: row["name"] for row in golden.plan_suites}
			self.assertEqual("Failed so far" in text, bool(golden.bad))
			for event in golden.bad[:1] + golden.bad[-1:]:
				function, short = event["name"].split("/", 1)
				self.assertIn(f"{names.get(function) or tester.prefix + function} · {short}", text)
			await self.until(pilot, lambda: display.tester_progress(tester, last[0])
				in str(screen.query_one("#activity").render()), "the last count in the activity line")
			self.assertEqual(screen.suites_panel.has_class("-shown"), bool(golden.plan_suites))
			if golden.run.startswith("stopped"):
				self.assertIn("libfterator · tests 490/539 ", str(screen.query_one("#activity").render()))
			self.assertTrue(screen.busy)
			release.set()
			await self.until(pilot, lambda: not screen.busy, f"the report of {tester.name} {run}")
			# The report in place of what came live, its verdict in the header too: out of the tests of its plan
			# (a complete run: those of its JSON).
			text = log_text(screen)
			self.assertIn(verdict(golden.data, golden.planned, golden.counted), text)
			self.assertIn(verdict(golden.data, golden.planned, golden.counted), str(screen.query_one("#header").render()))
			self.assertNotIn("Failed so far", text)
			if golden.data["error"]:
				self.assertIn("✗ " + golden.data["error"]["title"], text)
			suites = golden.data.get("suites") or []
			self.assertEqual(screen.suites_panel.has_class("-shown"), bool(suites))
			panel = str(screen.suites_panel.render())
			for row in suites:
				self.assertIn(row["group"], panel)
			for line in panel_lines(suites):
				self.assertRegex(panel, line)
			await pilot.press("escape")
			await pilot.pause()
			self.assertIsNot(pilot.app.screen, screen)
		finally:
			# A failure above: the thread ends all the same, and the next screen does not wait for it.
			release.set()

	@screen_test
	async def test_live_then_the_report(self):
		app = self.exam_app()
		async with app.run_test(size=(140, 50)) as pilot:
			await self.login(pilot)
			for tester in testers.TESTERS:
				for run in RUNS:
					with self.subTest(tester=tester.name, run=run):
						await self.check_screen(pilot, tester, run)
			for counted, score in ((False, "109/539"), (True, "109/499")):
				with self.subTest(tester="libfterator", run="stopped", counted=counted):
					golden = stopped(Path(self.tmp.name) / f"stopped-{counted}", counted)
					self.assertEqual(verdict(golden.data, golden.planned, golden.counted),
						f"✗ KO  subject 29/29 · tests {score}")
					await self.check_screen(pilot, golden.tester, golden.run, golden)

if __name__ == "__main__":
	unittest.main()
