"""Updates: is there a newer 42pal on the remote it was cloned from?

42pal is installed with git clone, so an update is a fetch and a fast
forward, as git pull --ff-only does. find_update
fetches the remote and tells whether the install can move forward to it;
apply_update moves it forward. Nothing here prints: the front-ends ask the
question and show the result. Like the rest of the core, this module only
uses the standard library.

The installs follow the branch stable: the CI of GitHub moves it forward to
a commit of main once every test passed on it (.github/workflows/tests.yml).
A clone that follows main goes over to stable at its first update, if its
commit is in stable: never back, so it waits while it has commits of main
that stable has not yet. Before stable exists on the remote, it follows main.
"""

import os
import subprocess
import sys
import threading
from dataclasses import dataclass
from pathlib import Path

# The folder of the install: the repository cloned by the student.
ROOT = Path(__file__).resolve().parent.parent

# Set to anything but empty, this variable turns the check off (the tests set it).
OFF_VARIABLE = "PAL42_NO_UPDATE"

# Seconds the fetch may take; with no network, the check gives up quietly.
FETCH_TIMEOUT = 8

# Seconds the fetch of an update the student asked for may take.
APPLY_TIMEOUT = 60

# How many subjects of the new commits are shown.
CHANGES_SHOWN = 5

# What python3 runs to start 42pal: the ./42pal launcher (the same text, checked by tests/test_launcher.py), and
# restart. Not -m pal42: -m and -c put the current folder first in sys.path, and a pal42/ or a json.py in the
# folder of the student would run instead. This takes out the folder -c put first (""; nothing with -P or
# PYTHONSAFEPATH), then runs pal42 as -m does, with the function of runpy that -m calls: as __main__, its
# path in sys.argv[0]. It parses on any python3: an older one gets the line of pal42/__main__.py.
BOOTSTRAP = """import sys
if sys.path[:1] == [""]:
	del sys.path[0]
import runpy
runpy._run_module_as_main("pal42")"""

# The branch the installs follow, and the one they were cloned on before it.
STABLE = "stable"
MAIN = "main"

@dataclass(frozen=True)
class Update:
	"""A newer 42pal: how many new commits, and the subjects of the last ones."""
	count: int
	changes: tuple[str, ...]

def _run(root, *args, timeout=10):
	"""Run git in `root`: (True, its output) if it worked, else (False, why it failed).

	git never asks a question here: no password prompt for an https remote,
	no passphrase for an ssh one. It fails instead, and the check gives up.
	Its output is decoded with replacements: a message or a file name that
	is not UTF-8 does not stop anything.
	"""
	env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
	env.setdefault("GIT_SSH_COMMAND", "ssh -o BatchMode=yes")
	try:
		result = subprocess.run(["git", "-C", str(root), *args], capture_output=True, encoding="utf-8",
			errors="replace", timeout=timeout, env=env, stdin=subprocess.DEVNULL)
	except (OSError, subprocess.TimeoutExpired) as error:
		return False, str(error)
	if result.returncode != 0:
		return False, (result.stderr or result.stdout).strip() or f"git {args[0]} failed"
	return True, result.stdout

def _git(root, *args, timeout=10):
	"""Run git in `root`; return its output, or None if it failed or took too long."""
	ok, output = _run(root, *args, timeout=timeout)
	return output if ok else None

def _is_ancestor(root, commit, ref):
	"""Whether `ref` holds `commit`: going from one to the other only moves forward."""
	return _git(root, "merge-base", "--is-ancestor", commit, ref) is not None

def _target(root, timeout):
	"""Fetch the remote and choose what the install goes forward to.

	Return (ref, moving, ""): ref the remote branch to follow; moving the
	name of the remote when a clone that follows main goes over to its
	stable, else "". Or (None, "", why) when the install follows no remote
	branch, or the fetch failed.

	A clone that follows main or stable fetches, at once, its branch and
	stable by a pattern: a clone made with --single-branch does not fetch
	stable otherwise, and a pattern that matches nothing is no error, so the
	fetch fails only when the remote cannot be reached (once: no second wait
	offline), whatever the language of git. With no stable on the remote,
	the clone follows its branch, as before.
	"""
	branch = (_git(root, "symbolic-ref", "--quiet", "--short", "HEAD") or "").strip()
	remote = (_git(root, "config", f"branch.{branch}.remote") or "").strip() if branch else ""
	merge = (_git(root, "config", f"branch.{branch}.merge") or "").strip() if branch else ""
	if not remote or not merge:
		return None, "", "this install follows no remote branch"
	stable = f"refs/remotes/{remote}/{STABLE}"
	refspecs = ()
	if merge in (f"refs/heads/{MAIN}", f"refs/heads/{STABLE}"):
		refspecs = (merge, f"+refs/heads/{STABLE}*:{stable}*")
	ok, why = _run(root, "fetch", "--quiet", remote, *refspecs, timeout=timeout)
	if not ok:
		return None, "", why
	if merge == f"refs/heads/{STABLE}":
		return stable, "", ""
	if merge == f"refs/heads/{MAIN}" and _git(root, "rev-parse", "--quiet", "--verify", stable) is not None:
		return stable, remote, ""
	return "@{u}", "", ""

def find_update(root=ROOT, timeout=FETCH_TIMEOUT):
	"""Fetch the remote; return an Update if the install can go forward to it, else None.

	None too when the check is turned off, when root is not a git repository
	or follows no remote branch, when the fetch fails, and when the history
	has diverged (it could not simply go forward): a clone of main with
	commits that stable has not yet waits for stable.
	"""
	if os.environ.get(OFF_VARIABLE) or not (Path(root) / ".git").exists():
		return None
	ref, _, _ = _target(root, timeout)
	if ref is None:
		return None
	behind = _git(root, "rev-list", "--count", f"HEAD..{ref}")
	if not behind or int(behind) == 0:
		return None
	# HEAD must be an ancestor of the remote branch: no commit of its own.
	if not _is_ancestor(root, "HEAD", ref):
		return None
	subjects = _git(root, "log", "--format=%s", f"-n{CHANGES_SHOWN}", f"HEAD..{ref}") or ""
	return Update(int(behind), tuple(subjects.splitlines()))

def apply_update(root=ROOT):
	"""Go forward to the new commits; return (True, "") or (False, why it failed).

	It fetches, then only moves forward: it never merges, and git refuses,
	changing nothing, if a file changed by hand would be overwritten. A clone
	that follows main goes over to a branch stable that follows the remote one.
	"""
	ref, moving, why = _target(root, APPLY_TIMEOUT)
	if ref is None:
		return False, why
	if not _is_ancestor(root, "HEAD", ref):
		return False, "this install has commits that the remote branch has not"
	if moving:
		return _move_to_stable(root, moving, ref)
	ok, why = _run(root, "merge", "--ff-only", "--quiet", ref)
	return (True, "") if ok else (False, why)

def _move_to_stable(root, remote, ref):
	"""From main to a branch stable that follows `ref`, the one of `remote`: (True, "") or (False, why)."""
	# A clone made with --single-branch fetches main only: it fetches stable too from now on.
	specs = (_git(root, "config", "--get-all", f"remote.{remote}.fetch") or "").split()
	if not any(spec.lstrip("+") in (f"refs/heads/{STABLE}:{ref}", f"refs/heads/*:refs/remotes/{remote}/*")
			for spec in specs):
		ok, why = _run(root, "remote", "set-branches", "--add", remote, STABLE)
		if not ok:
			return False, why
	# A branch stable made by hand is moved only if that loses none of its commits.
	local = _git(root, "rev-parse", "--quiet", "--verify", f"refs/heads/{STABLE}")
	if local and not _is_ancestor(root, local.strip(), ref):
		return False, f"the branch {STABLE} of this install has commits of its own"
	ok, why = _run(root, "checkout", "--quiet", "--track", "-B", STABLE, ref)
	return (True, "") if ok else (False, why)

def restart():
	"""Start 42pal again, the new version, with the same arguments, in the same Python and folder.

	It replaces the process: the code already loaded is the old one. Like
	./42pal, with BOOTSTRAP and the folder of 42pal first in PYTHONPATH
	(already there when the launcher started it): never from the folder of
	the student.
	"""
	path = os.environ.get("PYTHONPATH", "")
	if path.split(os.pathsep)[0] != str(ROOT):
		os.environ["PYTHONPATH"] = str(ROOT) + (os.pathsep + path if path else "")
	os.execv(sys.executable, [sys.executable, "-c", BOOTSTRAP, *sys.argv[1:]])

class UpdateCheck:
	"""find_update in a thread, started at launch: the student logs in meanwhile.

	finder is the function that looks (find_update by default; the tests
	give their own).
	"""

	def __init__(self, finder=find_update):
		self.finder = finder
		self.update = None
		self.thread = threading.Thread(target=self._run, daemon=True)

	def _run(self):
		self.update = self.finder()

	def start(self):
		self.thread.start()
		return self

	def result(self, wait=3):
		"""The Update found, or None: nothing new, or the check not done after `wait` s."""
		self.thread.join(wait)
		return None if self.thread.is_alive() else self.update
