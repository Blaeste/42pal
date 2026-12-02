"""The exam in progress and the history of the finished ones, in ~/.42pal/.

session.json holds what is needed to resume an exam after the terminal was
closed; history.json lists the finished exams, the base of a future score.
Each file is written at once (write_atomic): a crash in the middle leaves
the one before. A broken file (its bytes read, but not what they should
be) is never written over: it is set aside first (set_aside). One that
cannot be opened for now (no permission, a disk error) is neither set
aside nor written: that write is skipped. Reading either gives nothing
meanwhile. A write that fails (a full disk, a read-only folder) is skipped
too, and leaves the file as it was. Like the rest of the core, this module
never prints.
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

# The modes of an exam: a session.json of another mode (written by hand, or
# by a later 42pal) is broken, never resumed.
MODES = ("exam", "revision")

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

# What read_json says of a file: read, not there, broken (its bytes are not
# what they should be), or not readable for now (no permission, a disk error...).
FOUND, MISSING, BROKEN, UNREADABLE = "found", "missing", "broken", "unreadable"

def read_json(path, kind):
	"""Read the JSON file `path`; return (its value, what it is: FOUND, MISSING, BROKEN or UNREADABLE).

	The value is None but for FOUND. BROKEN: its bytes were read, but they
	are cut in the middle, not UTF-8, not JSON, or not a `kind` (list,
	dict) at its root. UNREADABLE: it could not be read at all (any other
	OSError), and may be right: nothing must be done to it.
	"""
	try:
		data = json.loads(Path(path).read_text(encoding="utf-8"))
	except FileNotFoundError:
		return None, MISSING
	except OSError:
		return None, UNREADABLE
	# ValueError: not JSON, and UnicodeDecodeError (not UTF-8) too.
	except ValueError:
		return None, BROKEN
	return (data, FOUND) if isinstance(data, kind) else (None, BROKEN)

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

	variant is the subject as exo#seed, enough to draw it again; params
	are the values drawn for it, so that an update of the exercise cannot
	change the subject of an exam in progress (None in a session.json of an
	older 42pal: the seed draws it again). mode is one of MODES. Times are
	seconds since 1970 (time.time()), so that they still make sense after
	the terminal was closed and opened again. ended is the history entry
	of an exam over whose history could not be written: the exam is kept
	until it can be, never resumed.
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
	params: dict | None = None
	ended: dict | None = None

class SessionStore:
	"""session.json, history.json and grades.json, in `folder` (~/.42pal by default).

	A file that cannot be read gives nothing (no session, an empty history).
	A broken one is set aside before the next write: moved_aside lists where
	those files went. One that cannot be opened for now, or set aside, is
	left as it is, and its write skipped; so is a write that fails (a full
	disk, a read-only folder): skipped lists those files, once a write. Both
	for the front-ends to say so; no write raises an OSError.
	"""

	def __init__(self, folder=STATE_DIR):
		self.folder = Path(folder)
		self.session_file = self.folder / "session.json"
		self.history_file = self.folder / "history.json"
		self.grades_file = self.folder / "grades.json"
		self.moved_aside = []
		self.skipped = []

	def _read_session(self):
		"""(the saved session or None, what the file is): a dict that is not a Session, of no known mode, or whose end is not a dict, is BROKEN too."""
		data, found = read_json(self.session_file, dict)
		if data is None:
			return None, found
		try:
			session = Session(**data)
		except TypeError:
			return None, BROKEN
		if session.mode not in MODES or not isinstance(session.ended, (dict, type(None))):
			return None, BROKEN
		return session, FOUND

	def _writable(self, path, found):
		"""True when `path` may be written: a BROKEN one is set aside first, an UNREADABLE one is skipped.

		So is a BROKEN one that cannot be set aside (a read-only folder).
		"""
		if found == BROKEN:
			try:
				self.moved_aside.append(set_aside(path))
			except OSError:
				found = UNREADABLE
		if found == UNREADABLE:
			self.skipped.append(path)
			return False
		return True

	def _write(self, path, text):
		"""Write `text` in `path` at once; True when written. A write that fails leaves the file as it was, and is skipped."""
		try:
			write_atomic(path, text)
		except OSError:
			self.skipped.append(path)
			return False
		return True

	def _add(self, path, entry, keep=None):
		"""Add `entry` at the end of the list in `path` (the last `keep` only), if it may be written; True when written."""
		entries, found = read_json(path, list)
		if not self._writable(path, found):
			return False
		entries = (entries or []) + [entry]
		return self._write(path, json.dumps(entries[-keep:] if keep else entries, indent="\t"))

	def save(self, session):
		"""Write `session`, replacing the one saved before: set aside if broken, kept (and not written) if unreadable.

		A write that fails (a full disk, a read-only folder) leaves the one
		before; skipped lists the file then, as when it is unreadable.
		"""
		if self._writable(self.session_file, self._read_session()[1]):
			self._write(self.session_file, json.dumps(asdict(session), indent="\t"))

	def finished(self, session):
		"""True when `session` is in the history already (same exam, same start): it is over.

		Its session.json could not be removed at its end (a read-only
		folder, a file unreadable for a while): it must never be resumed, nor
		kept twice. The entries of an older 42pal have no started_at: never.
		"""
		return any(
			isinstance(entry, dict) and entry.get("exam") == session.exam
			and entry.get("started_at") == session.started_at
			for entry in self.history()
		)

	def load(self):
		"""Return the saved session, or None if there is none or it is broken.

		A broken file (cut in the middle, written by hand...) must not stop
		the student from starting a new exam.
		"""
		return self._read_session()[0]

	def clear(self):
		"""Remove the saved session: there is no exam to resume any more.

		A broken one is set aside; one that cannot be read for now, or
		removed (a read-only folder), is left as it is.
		"""
		found = self._read_session()[1]
		if found not in (FOUND, MISSING):
			self._writable(self.session_file, found)
			return
		try:
			self.session_file.unlink(missing_ok=True)
		except OSError:
			self.skipped.append(self.session_file)

	def history(self):
		"""Return the finished exams, oldest first ([] if none, or if it cannot be read)."""
		return read_json(self.history_file, list)[0] or []

	def add_history(self, entry):
		"""Add a finished exam (a dict) at the end of the history; True when written, False when skipped."""
		return self._add(self.history_file, entry)

	def grades(self):
		"""Return each grademe kept, oldest first ([] if none, or if it cannot be read)."""
		return read_json(self.grades_file, list)[0] or []

	def add_grade(self, entry):
		"""Keep a grademe (a dict: the subject, its themes, passed...), the last MAX_GRADES only."""
		self._add(self.grades_file, entry, keep=MAX_GRADES)
