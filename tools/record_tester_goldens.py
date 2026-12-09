"""Record what each tester gives 42pal, at the commit 42pal pins: the goldens of tests/test_tester_goldens.py.

	python3 tools/record_tester_goldens.py [<name>...]

For each tester of pal42/testers.py (or only those named), the tester is
cloned at the tag and the commit of the registry into a temporary folder,
from PAL42_TESTER_<NAME> when it is set (a local clone: no network), else
from its repository. Two runs are recorded, each on a project made by the
tester's own tests (its fake, never a real solution), with the arguments
42pal gives (--json, --no-color, --lang en, --stream):

- project: the fake project, the tester's options keeping it short;
- error: an empty folder, where the tester cannot run and says why.

Each run writes tests/data/testers/<name>/<run>/results.json (the file of
--json) and stream.jsonl (the events of --stream, one per line), and
tests/data/testers/<name>/recorded.json says the tag, the commit, the
command and the exit code of each run. What changes from one machine or one
run to the next is replaced: the folders (<project>, <tester>, <home>),
the time of a test ("ms": 0), the date in the name of a log and the
addresses a test printed (0x<address>) and the first wrong byte of a
buffer (byte <n>: got 0x<byte>), maybe one never written. The norminette
and valgrind of the machine are left out of the project run (--no-norm,
--no-valgrind): recorded twice, the goldens are the same.

Re-record after a new pin of a tester, and commit the goldens with it.
"""

import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pal42 import testers  # noqa: E402

GOLDENS = ROOT / "tests" / "data" / "testers"
# Seconds a run of a tester may take here.
TIMEOUT = 900

# How each tester makes its fake project (Python run in its clone, `dest` the folder to make it in, printing
# the path of the project), and the options that keep its run short, after the arguments of 42pal.
RECIPES = {
	"libfterator": dict(
		make="sys.path.insert(0, 'checks'); from fixture import make_fixture; print(make_fixture(dest / 'libft'))",
		options=("--no-norm",)),
	"pushterator": dict(
		make="from tests.test_engine import make_fake_project; print(make_fake_project(dest))",
		options=("--no-norm", "--no-valgrind", "--runs", "2")),
	"linerator": dict(
		make="from tests.fakes import make_project; print(make_project(dest, bonus=True))",
		options=("--no-norm",)),
	# Without its bonus rule: the bonus has 4552 cases, and a note says it was not tested.
	"printerator": dict(
		make="from tests.fakes import make_project; print(make_project(dest, bonus=False))",
		options=("--no-norm",)),
}

def git(*args, cwd=None):
	return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True,
		stdin=subprocess.DEVNULL).stdout.strip()

def clone(tester, folder):
	"""The tester at its pinned commit, in `folder`: checked, or SystemExit."""
	git("clone", "--quiet", "--no-checkout", testers.source(tester), str(folder))
	git("-c", "advice.detachedHead=false", "checkout", "--quiet", tester.commit, cwd=folder)
	tags = git("tag", "--points-at", "HEAD", cwd=folder).split()
	if git("rev-parse", "HEAD", cwd=folder) != tester.commit or tester.tag not in tags:
		raise SystemExit(f"{tester.name}: {tester.commit[:12]} is not the commit of {tester.tag} in {testers.source(tester)}")

def make_project(code, tester_folder, dest):
	"""Run the recipe `code` in the clone: the path of the project it made."""
	dest.mkdir()
	script = f"import sys; from pathlib import Path; sys.path.insert(0, '.'); dest = Path({str(dest)!r}); {code}"
	done = subprocess.run([sys.executable, "-c", script], cwd=tester_folder, capture_output=True, text=True)
	if done.returncode != 0:
		raise SystemExit(f"the fake project could not be made:\n{done.stderr}")
	return Path(done.stdout.strip().splitlines()[-1])

def command(tester, tester_folder, project, results, options):
	"""The command 42pal runs (pal42/testers.py, _run), with --stream, then the options of the recipe."""
	launcher = tester_folder / tester.launcher
	return ([sys.executable] if tester.python else []) + [str(launcher), str(project), "--json", str(results),
		"--no-color", "--lang", "en", "--stream", *options]

def normalizer(places):
	"""(normalize, text): a JSON value, a text, given back with the folders of `places` ({path: name}) replaced.

	normalize also replaces the times of the tests, the date in the name of a
	log, the addresses of the heap or of a mapping that a test printed (they
	move from one run to the next), and the first wrong byte a test found
	in a buffer: in one the fake never wrote, malloc left anything there.
	"""
	ordered = sorted(places.items(), key=lambda item: -len(item[0]))
	log_date = re.compile(r"\d{8}_\d{6}(?:_\d{6})?")
	address = re.compile(r"\b0x[57][0-9a-f]{11}\b")
	byte = re.compile(r"\bbyte \d+ of (\d+): got 0x[0-9a-f]{2}, expected 0x[0-9a-f]{2}\b")

	def text(value):
		for path, name in ordered:
			value = value.replace(path, name)
		return value

	def normalize(value, key=None):
		if isinstance(value, dict):
			return {name: normalize(item, name) for name, item in value.items()}
		if isinstance(value, list):
			return [normalize(item) for item in value]
		if key == "ms" and isinstance(value, (int, float)):
			return 0
		if isinstance(value, str):
			value = byte.sub(r"byte <n> of \1: got 0x<byte>, expected 0x<byte>", address.sub("0x<address>", text(value)))
			return log_date.sub("<date>", value) if key == "log" else value
		return value
	return normalize, text

def record_run(tester, tester_folder, project, scratch, options, normalize):
	"""Run the tester on `project` as 42pal does: (its JSON, its events, its exit code, the lines that are not events)."""
	results = scratch / "results.json"
	results.unlink(missing_ok=True)
	env = dict(os.environ, HOME=str(scratch / "home"), LC_ALL="C.UTF-8", LANG="C.UTF-8")
	env.pop("PAL42_LANG", None)
	(scratch / "home").mkdir(exist_ok=True)
	argv = command(tester, tester_folder, project, results, options)
	done = subprocess.run(argv, cwd=tester_folder, capture_output=True, text=True, errors="replace", env=env,
		stdin=subprocess.DEVNULL, timeout=TIMEOUT)
	events, other = [], 0
	for line in done.stdout.splitlines():
		event = testers._event(line)
		if event is None:
			other += 1
		else:
			events.append(normalize(event))
	data = normalize(json.loads(results.read_text(encoding="utf-8")))
	return data, events, done.returncode, other, argv

def write_json(path, value):
	path.parent.mkdir(parents=True, exist_ok=True)
	path.write_text(json.dumps(value, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

def record(tester):
	recipe = RECIPES[tester.name]
	out = GOLDENS / tester.name
	with tempfile.TemporaryDirectory(prefix="42pal-goldens-") as name:
		scratch = Path(name).resolve()
		tester_folder = scratch / tester.name
		clone(tester, tester_folder)
		project = make_project(recipe["make"], tester_folder, scratch / "fake")
		empty = scratch / "empty"
		empty.mkdir()
		places = {str(tester_folder): "<tester>", str(project): "<project>", str(empty): "<project>",
			str(scratch / "results.json"): "<results>", str(scratch / "home"): "<home>", str(scratch): "<scratch>"}
		normalize, text = normalizer(places)
		runs = {}
		for run, folder, options in (("project", project, recipe["options"]), ("error", empty, ())):
			data, events, code, other, argv = record_run(tester, tester_folder, folder, scratch, options, normalize)
			write_json(out / run / "results.json", data)
			(out / run / "stream.jsonl").write_text("".join(json.dumps(event, ensure_ascii=False) + "\n"
				for event in events), encoding="utf-8")
			runs[run] = {"command": [text(arg) for arg in argv[1 if tester.python else 0:]], "exit": code,
				"other_lines": other}
			print(f"{tester.name} {run}: exit {code}, {len(events)} events, {len(data.get('tests') or ())} tests")
		write_json(out / "recorded.json", {"tester": tester.name, "tag": tester.tag, "commit": tester.commit,
			"runs": runs})

def main(names):
	unknown = [name for name in names if testers.find(name) is None]
	if unknown:
		raise SystemExit(f"no tester called {', '.join(unknown)}")
	for tester in testers.TESTERS:
		if not names or tester.name in names:
			record(tester)

if __name__ == "__main__":
	main(sys.argv[1:])
