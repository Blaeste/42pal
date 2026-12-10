"""An exam being taken: its state and its rules, for every front end.

The examshell (pal42/cli/shell.py) and the full screen (pal42/cli/tui.py)
show an exam and read the commands typed; what the exam is at, and what its
rules allow, is here: the subject of the level, the time left, the waits
that grow after each failed grademe, the levels passed and the grade. What
is kept of it is written here too, through a SessionStore: the exam in
progress (session.json), each grademe (grades.json) and its end
(history.json); load_saved finds the exam to resume. Like the rest of the
core, this module never prints, and needs neither a terminal nor textual.
"""

import math
import random
import time
from dataclasses import dataclass
from datetime import datetime

from pal42.exam import ExamError, load_exam
from pal42.retry import RetryPolicy
from pal42.session import LOST, Session

# The two modes and the waits each one takes from the exam file: the exam
# mode is 42_EXAM's (hard waits, the real duration), the revision mode is
# softer (soft waits, no time limit).
RETRY_OF_MODE = {"exam": "hard", "revision": "soft"}

# Under this many seconds left, the student is warned once.
WARNING_SECONDS = 10 * 60

@dataclass(frozen=True)
class LevelPassed:
	"""What passing a level gives: what the front end says, then does.

	points: what the level was worth; grade: the grade now. end: how the
	exam ends with it, "passed" (100 reached) or "no more levels" (the
	levels after it have no exercise yet), or None when it goes on at
	next_level, whose subject is not drawn yet.
	"""
	points: float
	grade: float
	end: str | None
	next_level: int | None

class ExamSession:
	"""One exam: where it is at, and what its rules allow.

	clock gives the time in seconds since 1970 (time.time), so that a saved
	exam can be resumed later; rng (a random.Random) draws the subjects.
	mode is "exam" or "revision". store (a SessionStore) keeps the exam in
	progress, the grademe and the end; with None, nothing is kept. Before
	the first subject, there is no exam yet: exam, level, variant and
	started_at are None.
	"""

	def __init__(self, clock=time.time, rng=None, mode="exam", store=None):
		self.clock = clock
		self.rng = rng or random.Random()
		self.mode = mode
		self.store = store
		# The exam, the level, the subject and when the exam began.
		self.exam = None
		self.level = None
		self.variant = None
		self.started_at = None
		# Number of grademe so far: it numbers the logs in traces/.
		self.attempts = 0
		# The waits after a failure, the failures on the current subject, and
		# when grademe is allowed again (None: now).
		self.retry = RetryPolicy((0,))
		self.failures = 0
		self.next_grademe_at = None
		# For the summary: the levels passed and the grademe that passed.
		self.passed_levels = []
		self.oks = 0
		# True once the "less than 10 minutes" warning has been given.
		self.warned = False
		# True once the cheat menu was used: the history says so.
		self.cheated = False

	@property
	def grade(self):
		"""The grade out of 100: the points of each level passed, like 42_EXAM."""
		return self.exam.points_per_level * len(self.passed_levels)

	def elapsed(self):
		"""Seconds since the exam began."""
		return self.clock() - self.started_at

	def time_left(self):
		"""Seconds left before the end of the exam (0 or less: over; revision: no end)."""
		if self.mode == "revision":
			return math.inf
		return self.exam.duration_minutes * 60 - (self.clock() - self.started_at)

	def wait_left(self):
		"""Seconds left before the next grademe is allowed (0: now)."""
		if self.next_grademe_at is None:
			return 0
		return max(0, self.next_grademe_at - self.clock())

	def wait_if_ko(self):
		"""Seconds the next grademe would make the student wait, if it failed."""
		return self.retry.wait_after(self.failures + 1)

	def retry_name(self):
		"""The waits of the mode, as the exam file names them: "hard" or "soft"."""
		return RETRY_OF_MODE[self.mode]

	def next_level(self):
		"""The first level after this one that has exercises, or None after the last one."""
		later = [level for level in self.exam.playable_levels if level > self.level]
		return later[0] if later else None

	def take_warning(self, left):
		"""True once: the first time `left` seconds left are under WARNING_SECONDS.

		left comes from time_left(), read once by the front end for the
		whole command: what it says and what it checks are the same time.
		"""
		if left < WARNING_SECONDS and not self.warned:
			self.warned = True
			return True
		return False

	def choose(self, exam, mode):
		"""Take `mode` ("exam" or "revision") for `exam`, and the waits of that mode."""
		self.mode = mode
		self.retry = exam.retry[RETRY_OF_MODE[mode]]

	def start(self, exam, level):
		"""Draw a subject of `exam` at `level`; return it (also in variant).

		One draw from rng per subject, so a seeded rng gives the same
		subjects. The exam's clock starts with the first subject only:
		passing a level does not give more time.
		"""
		self.exam = exam
		self.level = level
		self.variant = exam.draw(level, self.rng)
		if self.started_at is None:
			self.started_at = self.clock()
		return self.variant

	def count_attempt(self):
		"""One more grademe graded: only a real result counts, never an error of 42pal."""
		self.attempts += 1

	def fail(self):
		"""A failed grademe: one more failure on this subject; return the wait it costs.

		The next grademe is allowed once that many seconds have passed.
		"""
		self.failures += 1
		wait = self.retry.wait_after(self.failures)
		self.next_grademe_at = self.clock() + wait
		return wait

	def pass_level(self):
		"""The current level is passed: its points, then the end or the next level (a LevelPassed).

		The next subject starts with no failure and no wait. The front end
		draws it with start(exam, next_level), after saying the points.
		"""
		self.failures = 0
		self.next_grademe_at = None
		self.oks += 1
		self.passed_levels.append(self.level)
		grade = self.grade
		next_level = self.next_level()
		if grade >= 100:
			end = "passed"
		elif next_level is None:
			end = "no more levels"
		else:
			end = None
		return LevelPassed(self.exam.points_per_level, grade, end, next_level)

	def restore(self, saved, exam, variant):
		"""Put back a saved exam: `saved` is its Session (session.json), exam and variant were found again."""
		self.exam, self.level, self.variant = exam, saved.level, variant
		self.started_at = saved.started_at
		self.mode = saved.mode
		self.retry = exam.retry[RETRY_OF_MODE[saved.mode]]
		self.attempts, self.oks, self.failures = saved.attempts, saved.oks, saved.failures
		self.passed_levels = list(saved.passed_levels)
		self.next_grademe_at = saved.next_grademe_at
		self.warned = saved.warned
		self.cheated = saved.cheat

	def snapshot(self):
		"""The exam in progress as session.json keeps it: a Session, with the values drawn for its subject."""
		return Session(
			self.exam.id, self.level, self.variant.id, self.started_at,
			self.mode, self.attempts, self.oks, self.failures,
			self.passed_levels, self.next_grademe_at, self.warned, self.cheated,
			params=self.variant.params,
		)

	def save(self):
		"""Save the exam in progress, to resume it if the terminal is closed; True when it was written or tried.

		Nothing without a store, nor before the first subject. A save that
		fails (a full disk...) never stops the exam: the last good one
		stays, and store.skipped lists the file.
		"""
		if not (self.store and self.variant):
			return False
		self.store.save(self.snapshot())
		return True

	def keep_grade(self, passed):
		"""Keep a graded grademe in grades.json, for the progress; True when there is a store.

		The subject, its themes, OK or KO, and where it was made: the exam,
		or "practice" without one.
		"""
		if not self.store:
			return False
		exo = self.variant.exercise
		self.store.add_grade({
			"when": datetime.fromtimestamp(self.clock()).isoformat(timespec="seconds"),
			"variant": self.variant.id,
			"exercise": exo.name,
			"themes": list(exo.themes),
			"language": exo.language,
			"passed": passed,
			"source": self.exam.id if self.exam else "practice",
			**({"cheat": True} if self.cheated else {}),
		})
		return True

	def history_entry(self, end, elapsed):
		"""What the history keeps of a finished exam: the base of a future score."""
		return {
			"exam": self.exam.id,
			"title": self.exam.title,
			# With the exam, what finds it again: a session.json that could not
			# be removed at its end is never resumed (store.finished).
			"started_at": self.started_at,
			"ended_at": datetime.fromtimestamp(self.clock()).isoformat(timespec="seconds"),
			"levels_passed": self.passed_levels,
			"grade": self.grade,
			"attempts": self.attempts,
			"oks": self.oks,
			"seconds": round(elapsed),
			"mode": self.mode,
			"end": end,
			**({"cheat": True} if self.cheated else {}),
		}

	def keep_end(self, end, elapsed):
		"""Keep the exam in the history as `end`, then remove its session.json; return KEPT, WAITING or LOST.

		WAITING: the history cannot be written (unreadable for a while...),
		the end waits in pending.json, written at the next launch. LOST:
		nothing can be written (a full disk), session.json stays as last
		saved and the exam can be resumed. None without a store.
		"""
		if not self.store:
			return None
		kept = self.store.add_history(self.history_entry(end, elapsed))
		if kept != LOST:
			self.store.clear()
		return kept

	def forget(self, end):
		"""Keep the exam in the history as `end` (abandoned, time ran out while away); return what keep_end gives.

		In exam mode, the time counted stops at the duration of the exam:
		the time away after it is not time spent on it.
		"""
		elapsed = self.elapsed()
		if self.mode == "exam":
			elapsed = min(elapsed, self.exam.duration_minutes * 60)
		return self.keep_end(end, elapsed)

@dataclass(frozen=True)
class Resumed:
	"""What load_saved found in session.json, for the front end to say.

	session: the ExamSession put back, to resume; when timed_out is set,
	the one already kept in the history as "time". gone: the subject
	(exo#seed) that cannot be resumed, its exercise or exam gone.
	timed_out: the Exam whose time ran out while away. All None: nothing
	to resume, and nothing to say.
	"""
	session: ExamSession | None = None
	gone: str | None = None
	timed_out: object = None

def load_saved(store, catalog_and_themes, clock=time.time, rng=None):
	"""Find the saved exam to resume in `store`; return a Resumed.

	The ends waiting for the history (pending.json) are written first. A
	session.json of an exam over is never resumed: its end goes to the
	history (if it is not there yet), and the file is removed, unless that
	end can go nowhere. An exam whose time ran out while away goes to the
	history as "time". One whose exam or subject is gone cannot be resumed:
	session.json is removed. The subject comes back with the values saved
	with it, even if an update changed what its seed draws.
	catalog_and_themes() gives (catalog, themes): called only when an exam
	is to be put back. clock and rng are those of the session put back.
	"""
	if store is None:
		return Resumed()
	store.write_waiting()
	saved = store.load()
	if saved is None:
		return Resumed()
	if saved.ended is not None and not store.finished(saved):
		# Over (kept so by the 42pal of 2026-12-02): its end goes the way
		# of the others; session.json stays only if it can go nowhere.
		if store.add_history(saved.ended) == LOST:
			return Resumed()
	if saved.ended is not None or store.finished(saved):
		# Over and in the history: its session.json could not be removed
		# then. Never resumed, never kept twice; removed if it can be.
		store.clear()
		return Resumed()
	catalog, themes = catalog_and_themes()
	try:
		exam = load_exam(saved.exam, catalog=catalog, themes=themes)
	except ExamError:
		exam = None
	variant = catalog.variant(saved.variant, saved.params)
	if exam is None or variant is None:
		store.clear()
		return Resumed(gone=saved.variant)
	session = ExamSession(clock, rng, saved.mode, store)
	session.restore(saved, exam, variant)
	if session.time_left() <= 0:
		session.forget("time")
		return Resumed(session, timed_out=exam)
	return Resumed(session)
