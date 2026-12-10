"""Practice: subjects of one theme, one after the other, with no exam around.

A practice is a PracticeSession: the theme, the subjects given and passed,
and the grademe made. Like the rest of the core, this module never prints:
the front ends are in pal42/cli/practice.py and pal42/cli/tui.py.
"""

import time

from pal42.exam_session import ExamSession
from pal42.variant import draw

def draw_practice(exercises, rng, seen):
	"""Return a variant of one of `exercises`, a subject not given yet if any is left.

	seen holds the ids of the variants given so far (exo#seed), of any theme.
	A subject is an exercise with the values drawn for it: two seeds often
	draw the same ones (a theme of 2 or 3 subjects has few combinations), so
	a variant whose subject was given is drawn again. Once every subject of
	the theme was given, any variant whose id is not in seen will do: the
	subjects come back, and the draw always ends.
	The exercise is drawn first, then a seed.
	"""
	by_name = {exo.name: exo for exo in exercises}
	given = set()
	for variant_id in seen:
		name, _, seed = variant_id.rpartition("#")
		if name in by_name:
			given.add(_subject(draw(by_name[name], int(seed))))
	# Every subject given is one of these combinations: some are left when there are more.
	left = sum(len(exo.combinations()) for exo in exercises) > len(given)
	while True:
		exo = rng.choice(exercises)
		variant = draw(exo, rng.randrange(2**31))
		if variant.id not in seen and not (left and _subject(variant) in given):
			return variant

def _subject(variant):
	"""The subject `variant` gives: its exercise and the values drawn for it."""
	return (variant.exercise.name, tuple(sorted(variant.params.items())))

class PracticeSession(ExamSession):
	"""Practising one theme: its subjects one after the other, graded, with no exam around.

	An ExamSession whose exam stays None: no time, no wait, no level. Each
	grademe is counted and kept the same way (count_attempt, keep_grade,
	whose source is then "practice"). catalog_and_themes() gives (catalog,
	themes), asked at each use: the catalog is loaded only once the
	practice needs it.
	"""

	def __init__(self, catalog_and_themes, clock=time.time, rng=None, store=None):
		super().__init__(clock, rng, store=store)
		self.catalog_and_themes = catalog_and_themes
		# The theme practised (None: not chosen yet), the subjects given so
		# far (exo#seed, of any theme), and how many were passed.
		self.theme = None
		self.seen = set()
		self.passed = 0

	def exercises_of(self, theme):
		"""The exercises of `theme`: a theme is the style of one real subject, in one language."""
		catalog, _ = self.catalog_and_themes()
		return [exo for exo in catalog.exercises.values() if theme in exo.themes]

	def practisable_themes(self, language=None):
		"""The ids of the themes that have an exercise (in `language` if given), sorted."""
		_, themes = self.catalog_and_themes()
		return sorted(theme for theme in themes if any(
			language in (None, exo.language) for exo in self.exercises_of(theme)))

	def next_subject(self):
		"""Draw a new subject of the theme, one not given before (draw_practice); return it, also in variant."""
		self.variant = draw_practice(self.exercises_of(self.theme), self.rng, self.seen)
		self.seen.add(self.variant.id)
		return self.variant

	def subject_passed(self):
		"""The subject is passed: one more, and the next subject of the theme is drawn; return it."""
		self.passed += 1
		return self.next_subject()
