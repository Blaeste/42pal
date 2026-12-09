"""An exam being taken: its state and its rules, for every front end.

The examshell (pal42/cli/shell.py) and the full screen (pal42/cli/tui.py)
show an exam and read the commands typed; what the exam is at, and what its
rules allow, is here: the subject of the level, the time left, the waits
that grow after each failed grademe, the levels passed and the grade. Like
the rest of the core, this module never prints, and needs neither a
terminal nor textual.
"""

import math
import random
import time

from pal42.retry import RetryPolicy

# The two modes and the waits each one takes from the exam file: the exam
# mode is 42_EXAM's (hard waits, the real duration), the revision mode is
# softer (soft waits, no time limit).
RETRY_OF_MODE = {"exam": "hard", "revision": "soft"}

# Under this many seconds left, the student is warned once.
WARNING_SECONDS = 10 * 60

class ExamSession:
	"""One exam: where it is at, and what its rules allow.

	clock gives the time in seconds since 1970 (time.time), so that a saved
	exam can be resumed later; rng (a random.Random) draws the subjects.
	mode is "exam" or "revision". Before the first subject, there is no
	exam yet: exam, level, variant and started_at are None.
	"""

	def __init__(self, clock=time.time, rng=None, mode="exam"):
		self.clock = clock
		self.rng = rng or random.Random()
		self.mode = mode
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
