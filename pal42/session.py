"""The exam in progress and the history of the finished ones, in ~/.42pal/.

session.json holds what is needed to resume an exam after the terminal was
closed; history.json lists the finished exams, the base of a future score.
Each file is written at once (write_atomic): a crash in the middle leaves
the one before. Like the rest of the core, this module never prints.
"""

import json
import os
import tempfile
from dataclasses import asdict, dataclass, field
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
	"""session.json and history.json, in `folder` (~/.42pal by default)."""

	def __init__(self, folder=STATE_DIR):
		self.folder = Path(folder)
		self.session_file = self.folder / "session.json"
		self.history_file = self.folder / "history.json"
		self.grades_file = self.folder / "grades.json"

	def save(self, session):
		"""Write `session`, replacing the one saved before."""
		write_atomic(self.session_file, json.dumps(asdict(session), indent="\t"))

	def load(self):
		"""Return the saved session, or None if there is none or it is broken.

		A broken file (cut in the middle, written by hand...) must not stop
		the student from starting a new exam.
		"""
		try:
			return Session(**json.loads(self.session_file.read_text(encoding="utf-8")))
		except (OSError, ValueError, TypeError):
			return None

	def clear(self):
		"""Remove the saved session: there is no exam to resume any more."""
		self.session_file.unlink(missing_ok=True)

	def history(self):
		"""Return the finished exams, oldest first ([] if none, or if broken)."""
		try:
			entries = json.loads(self.history_file.read_text(encoding="utf-8"))
		except (OSError, ValueError):
			return []
		return entries if isinstance(entries, list) else []

	def add_history(self, entry):
		"""Add a finished exam (a dict) at the end of the history."""
		write_atomic(self.history_file, json.dumps(self.history() + [entry], indent="\t"))

	def grades(self):
		"""Return each grademe kept, oldest first ([] if none, or if broken)."""
		try:
			entries = json.loads(self.grades_file.read_text(encoding="utf-8"))
		except (OSError, ValueError):
			return []
		return entries if isinstance(entries, list) else []

	def add_grade(self, entry):
		"""Keep a grademe (a dict: the subject, its themes, passed...), the last MAX_GRADES only."""
		write_atomic(self.grades_file, json.dumps((self.grades() + [entry])[-MAX_GRADES:], indent="\t"))
