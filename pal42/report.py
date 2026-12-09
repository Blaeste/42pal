"""./42pal --report: what a tester pastes in an issue when something goes wrong.

The version of 42pal and how it was installed, the versions of Python and
of the tools, the system, the terminal, and the exam in progress. Nothing
personal: no login, no path to a home folder, no code of the student. Like
the rest of the core, this module never prints: --report prints the text.
"""

import os
import platform
import re
import shutil
import subprocess
import sys
from pathlib import Path

from pal42 import __version__
from pal42.session import BROKEN, UNREADABLE, SessionStore, read_json
from pal42.update import ROOT

# What the machine prints may hold bytes UTF-8 cannot read (a branch, a path in latin-1): they become \ufffd.
DECODING = {"encoding": "utf-8", "errors": "replace"}
# The name of the distribution.
OS_RELEASE = Path("/etc/os-release")

def home_as_tilde(text):
	"""`text` with the home folder written ~: no /home/<login> in what 42pal shows or pastes.

	The home folder can be a symlink, and ./42pal runs from the real path
	(cd -P in its launcher): both are written ~, the longest first. Only a
	letter, a digit or _ after it makes it another folder: too much is safe,
	~-backup or the end of a sentence, "~.". (The rule of without_personal,
	pal42/cli/shell.py, which also hides the login.)
	"""
	home = str(Path.home())
	for folder in sorted({home, os.path.realpath(home)}, key=len, reverse=True):
		if folder not in ("", "/"):
			text = re.sub(re.escape(folder) + r"(?![A-Za-z0-9_])", "~", text)
	return text

def _first_line(*command):
	"""The first line that `command` prints, or "missing" if it is not on the machine."""
	try:
		done = subprocess.run(command, capture_output=True, timeout=5, stdin=subprocess.DEVNULL, **DECODING)
	except (OSError, subprocess.TimeoutExpired):
		return "missing"
	output = (done.stdout or done.stderr).strip()
	return output.splitlines()[0] if output else "missing"

def _install(root):
	"""How 42pal was installed: a git clone and its commit, or an archive."""
	if not (Path(root) / ".git").exists():
		return "archive (no git)"
	git = ["git", "-C", str(root)]
	try:
		commit = subprocess.run([*git, "rev-parse", "--short", "HEAD"], capture_output=True, timeout=5,
			**DECODING).stdout.strip()
		branch = subprocess.run([*git, "rev-parse", "--abbrev-ref", "HEAD"], capture_output=True, timeout=5,
			**DECODING).stdout.strip()
		changed = subprocess.run([*git, "status", "--porcelain", "--untracked-files=no"], capture_output=True,
			timeout=5, **DECODING).stdout.strip()
	except (OSError, subprocess.TimeoutExpired):
		return "git clone (git missing)"
	return f"git clone, {branch} at {commit}" + (" with local changes" if changed else "")

def _system():
	"""The system, its kernel and its distribution, as the machine names them."""
	name = ""
	try:
		for line in OS_RELEASE.read_text(**DECODING).splitlines():
			if line.startswith("PRETTY_NAME="):
				name = ", " + line.split("=", 1)[1].strip('"')
	except OSError:
		pass
	system = f"{platform.system()} {platform.release()} {platform.machine()}{name}"
	# uname's bytes come decoded with surrogateescape: a lone surrogate, which UTF-8 cannot write, becomes "?".
	return system.encode("utf-8", "replace").decode("utf-8")

def _grade(value):
	"""A grade as the history keeps it, 100.00000000000001 written 100; anything else as it is."""
	if isinstance(value, (int, float)) and not isinstance(value, bool):
		return f"{round(value, 2):g}"
	return str(value)

def _exam_over(entry):
	"""The line of an exam over, from its entry of the history: the exam, its end, its grade."""
	return f"{entry.get('exam')}, {entry.get('end')}, {_grade(entry.get('grade', 0))}/100"

def report(root=ROOT, store=None):
	"""The lines of the report: (label, value) pairs, in order."""
	store = store or SessionStore()
	size = shutil.get_terminal_size()
	tools = " · ".join(f"{tool}: {_first_line(tool, '--version')}" for tool in ("cc", "valgrind", "git"))
	lines = [
		("version", __version__),
		("install", _install(root)),
		("python", platform.python_version()),
		("system", _system()),
		("terminal", f"{os.environ.get('TERM', 'unknown')}, {size.columns}x{size.lines}"
			+ (", stdin not a terminal" if not sys.stdin.isatty() else "")),
		("tools", tools),
	]
	# session.json may stay after the end of its exam: an exam whose end is in
	# the history or waits for it (store.finished) and whose session.json could
	# not be removed, or the end kept in it by an older 42pal (ended) when
	# history.json could not be written. Neither is in progress.
	session = store.load()
	finished = session is not None and store.finished(session)
	# The end kept in session.json waits only while it is in neither the
	# history nor pending.json. As for restore_saved, any dict ends the exam
	# (store.load gives a dict or None), an empty one too.
	ended = session.ended if session is not None and not finished else None
	if session is None or ended is not None:
		lines.append(("exam", "none in progress"))
	elif finished:
		lines.append(("exam", "none in progress (the session.json of a finished exam is left)"))
	else:
		lines.append(("exam", f"{session.exam}, level {session.level}, {session.mode} mode, "
			f"subject {session.variant}, {session.attempts} grademe"))
	# The ends waiting in pending.json for history.json, which could not be written.
	waiting = store.waiting()
	if waiting:
		count = len(waiting)
		lines.append(("waiting", f"{count} exam end{'' if count == 1 else 's'} not in history.json yet: "
			"kept in pending.json"))
	else:
		found = read_json(store.pending_file, list)[1]
		if found == BROKEN:
			lines.append(("waiting", "pending.json is broken: the exam ends in it cannot be read"))
		elif found == UNREADABLE:
			lines.append(("waiting", "pending.json cannot be read for now"))
	history = [entry for entry in store.history() if isinstance(entry, dict)]
	# The most recent end: one waiting came after the history, which could not take it.
	if waiting:
		lines.append(("last exam", f"{_exam_over(waiting[-1])} (not in history.json yet: kept in pending.json)"))
	elif ended is not None:
		lines.append(("last exam", f"{_exam_over(ended)} (not in history.json yet: kept in session.json)"))
	elif history:
		lines.append(("last exam", _exam_over(history[-1])))
	return lines

def report_text(root=ROOT, store=None):
	"""The report as text, ready to paste: a title, then a line per item."""
	lines = report(root, store)
	return "42pal report (paste it in your issue)\n" + "".join(
		f"{label:12}{value}\n" for label, value in lines)

def full_report(subject_id, subject, files, trace, language, root=ROOT, store=None):
	"""The report of an issue about one subject, in Markdown, ready to attach or paste.

	The report above, then the subject, the student's files ({name: text, or
	None when the file is missing}) and the last trace (None before the first
	grademe). language names the code blocks ("c", "python"). Unlike the
	report above, it holds the student's code: the student shares it or not.
	"""
	system = report_text(root, store).split("\n", 1)[1].rstrip("\n")
	parts = ["# 42pal report", "", "## System", "", "```text", system, "```", "",
		f"## Subject: {subject_id}", "", "```text", subject.rstrip("\n"), "```", "", "## Code", ""]
	for name, text in files.items():
		parts += [f"### {name}", ""]
		parts += ["missing", ""] if text is None else [f"```{language}", text.rstrip("\n"), "```", ""]
	parts += ["## Last trace", ""]
	parts += ["no grademe yet"] if trace is None else ["```text", trace.rstrip("\n"), "```"]
	return "\n".join(parts) + "\n"
