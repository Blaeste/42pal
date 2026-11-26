"""The exam in progress and the history of the finished ones, in ~/.42pal/.

session.json holds what is needed to resume an exam after the terminal was
closed; history.json lists the finished exams, the base of a future score.
Each file is written at once (write_atomic): a crash in the middle leaves
the one before. A file that cannot be read is never written over: it is
set aside first (set_aside), and reading it gives nothing meanwhile. Like
the rest of the core, this module never prints.
"""

import json
import os
import tempfile
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

# Hidden, apart from ~/42pal_exam/ which holds what the student works on.
STATE_DIR = Path.home() / ".42pal"

# The grademe kept in grades.json: enough for the progress, never a huge file.
MAX_GRADES = 5000

def write_atomic(path, text):
	"""Write `text` in the file `path` at once: all of it, or the file as it was before.

	The text goes to a temporary file of the same folder, flushed to the
	disk, which then takes the place of `path` (os.replace, atomic): a crash
	in the middle (Ctrl-C, a full disk, the power) leaves the old file, and
	the temporary one is removed. Through a symbolic link, its target is
	written, and the link stays.
	"""
	path = Path(os.path.realpath(path))
	path.parent.mkdir(parents=True, exist_ok=True)
	descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
	try:
		with os.fdopen(descriptor, "w", encoding="utf-8") as file:
			file.write(text)
			file.flush()
			os.fsync(file.fileno())
		os.replace(temporary, path)
	except BaseException:
		Path(temporary).unlink(missing_ok=True)
		raise

def read_json(path, kind):
	"""Read the JSON file `path`; return (its value, broken).

	(None, False) when there is no file; (None, True) when there is one that
	cannot be read: cut in the middle, not UTF-8, not JSON, or not a `kind`
	(list, dict) at its root.
	"""
	try:
		data = json.loads(Path(path).read_text(encoding="utf-8"))
	except FileNotFoundError:
		return None, False
	# ValueError: not JSON, and UnicodeDecodeError (not UTF-8) too.
	except (OSError, ValueError):
		return None, True
	return (data, False) if isinstance(data, kind) else (None, True)

def set_aside(path, when=None):
	"""Move the file `path`, which cannot be read, to path.broken-<YYYYmmdd-HHMMSS>; return where it went.

	Nothing of it is lost: a file set aside before, at the same second, is
	kept too (-2, -3... after the date). when is the date in the name (now).
	"""
	path = Path(path)
	stamp = (when or datetime.now()).strftime("%Y%m%d-%H%M%S")
	target = path.with_name(f"{path.name}.broken-{stamp}")
	number = 1
	while os.path.lexists(target):
		number += 1
		target = path.with_name(f"{path.name}.broken-{stamp}-{number}")
	os.rename(path, target)
	return target

@dataclass
class Session:
	"""An exam in progress, as saved in session.json.

	variant is the subject as exo#seed, enough to draw it again; mode is
	"exam" or "revision". Times are
	seconds since 1970 (time.time()), so that they still make sense after
	the terminal was closed and opened again.
	"""
	exam: str
	level: int
	variant: str
	started_at: float
	mode: str
	attempts: int
	oks: int
	failures: int
	passed_levels: list = field(default_factory=list)
	next_grademe_at: float | None = None
	warned: bool = False
	# True once the cheat menu was used during this exam.
	cheat: bool = False

class SessionStore:
	"""session.json, history.json and grades.json, in `folder` (~/.42pal by default).

	A file that cannot be read gives nothing (no session, an empty history),
	and is set aside before the next write: moved_aside lists where those
	files went, for the front-ends to say so.
	"""

	def __init__(self, folder=STATE_DIR):
		self.folder = Path(folder)
		self.session_file = self.folder / "session.json"
		self.history_file = self.folder / "history.json"
		self.grades_file = self.folder / "grades.json"
		self.moved_aside = []

	def _read_session(self):
		"""(the saved session or None, broken): a dict that is not a Session is broken too."""
		data, broken = read_json(self.session_file, dict)
		if data is None:
			return None, broken
		try:
			return Session(**data), False
		except TypeError:
			return None, True

	def _set_aside(self, path):
		self.moved_aside.append(set_aside(path))

	def _entries(self, path):
		"""The list in `path` before a write: [] when there is none; one that cannot be read is set aside."""
		entries, broken = read_json(path, list)
		if broken:
			self._set_aside(path)
		return entries or []

	def save(self, session):
		"""Write `session`, replacing the one saved before (set aside if it could not be read)."""
		if self._read_session()[1]:
			self._set_aside(self.session_file)
		write_atomic(self.session_file, json.dumps(asdict(session), indent="\t"))

	def load(self):
		"""Return the saved session, or None if there is none or it is broken.

		A broken file (cut in the middle, written by hand...) must not stop
		the student from starting a new exam.
		"""
		return self._read_session()[0]

	def clear(self):
		"""Remove the saved session: there is no exam to resume any more. One that cannot be read is set aside."""
		if self._read_session()[1]:
			self._set_aside(self.session_file)
		else:
			self.session_file.unlink(missing_ok=True)

	def history(self):
		"""Return the finished exams, oldest first ([] if none, or if broken)."""
		return read_json(self.history_file, list)[0] or []

	def add_history(self, entry):
		"""Add a finished exam (a dict) at the end of the history."""
		write_atomic(self.history_file, json.dumps(self._entries(self.history_file) + [entry], indent="\t"))

	def grades(self):
		"""Return each grademe kept, oldest first ([] if none, or if broken)."""
		return read_json(self.grades_file, list)[0] or []

	def add_grade(self, entry):
		"""Keep a grademe (a dict: the subject, its themes, passed...), the last MAX_GRADES only."""
		entries = (self._entries(self.grades_file) + [entry])[-MAX_GRADES:]
		write_atomic(self.grades_file, json.dumps(entries, indent="\t"))
