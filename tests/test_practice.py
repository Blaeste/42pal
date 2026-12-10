"""Tests of pal42.practice: drawing subjects to practise one theme, and the state of a practice.

Run all the tests from the project root with: python3 -m unittest -v
"""

import tempfile
import unittest
from pathlib import Path
from random import Random

from pal42.catalog import Catalog, load_catalog
from pal42.model import Param
from pal42.practice import PracticeSession, draw_practice
from pal42.session import SessionStore
from pal42.themes import Theme
from tests.helpers import make_exercise

# A theme of three subjects: one exercise with two values, another with one.
TWO_MODES = make_exercise(name="two_modes", params=(Param("mode", ("common", "only_first")),))
ONE_MODE = make_exercise(name="one_mode", params=(Param("mode", ("common",)),))

def subject(variant):
	"""The subject a variant gives: its exercise and the values drawn."""
	return (variant.exercise.name, tuple(sorted(variant.params.items())))

class TestDrawPractice(unittest.TestCase):
	"""draw_practice(exercises, rng, seen): a new subject of the theme."""

	def test_five_draws_give_five_seeds_of_the_same_theme(self):
		"""Each draw is an exercise of the theme, with a seed not seen before."""
		exercises = load_catalog().find("c", "common_chars")
		seen = set()
		for _ in range(5):
			variant = draw_practice(exercises, Random(1), seen)
			self.assertIn("common_chars", variant.exercise.themes)
			self.assertNotIn(variant.id, seen)
			seen.add(variant.id)
		self.assertEqual(len(seen), 5)

	def test_a_subject_given_does_not_come_back_with_another_seed(self):
		"""Two seeds often draw the same values: three draws give the three subjects of the theme."""
		for start in range(20):
			with self.subTest(start=start):
				rng = Random(start)
				seen = set()
				subjects = set()
				for _ in range(3):
					variant = draw_practice([TWO_MODES, ONE_MODE], rng, seen)
					seen.add(variant.id)
					subjects.add(subject(variant))
				self.assertEqual(len(subjects), 3)

	def test_once_every_subject_was_given_a_new_seed_will_do(self):
		"""No subject left: they come back, with a seed not seen, and the draw ends."""
		rng = Random(3)
		seen = set()
		for _ in range(3):
			seen.add(draw_practice([TWO_MODES, ONE_MODE], rng, seen).id)
		variant = draw_practice([TWO_MODES, ONE_MODE], rng, seen)
		self.assertNotIn(variant.id, seen)
		self.assertIn(variant.exercise.name, ("two_modes", "one_mode"))

	def test_the_subjects_of_other_themes_in_seen_change_nothing(self):
		"""seen holds the subjects of the whole practice: an exercise of another theme is not counted."""
		variant = draw_practice([ONE_MODE], Random(1), {"other_theme#12", "one_mode#5"})
		self.assertEqual(variant.exercise.name, "one_mode")
		self.assertNotEqual(variant.id, "one_mode#5")

# Two C exercises of char_sets (three subjects), a Python one of py_sets, and a theme with none.
PY_ECHO = make_exercise(name="py_echo", language="python", allowed_functions=(), themes=("py_sets",),
	expected_files=("py_echo.py",))
CATALOG = Catalog({"two_modes": TWO_MODES, "one_mode": ONE_MODE, "py_echo": PY_ECHO}, [])
THEMES = {
	"py_sets": Theme("py_sets", "Compare in Python", {"rank03": (1,)}),
	"char_sets": Theme("char_sets", "Compare characters", {"rank02": (1, 2)}),
	"words": Theme("words", "Cut words", {"rank02": (2,)}),
}

class TestPracticeSession(unittest.TestCase):
	"""A practice: its theme, the subjects given and passed, its grademe; no exam."""

	def setUp(self):
		self.asked = 0

	def catalog_and_themes(self):
		self.asked += 1
		return CATALOG, THEMES

	def practice(self, theme="char_sets", rng=None, store=None):
		practice = PracticeSession(self.catalog_and_themes, lambda: 1000.0, rng or Random(1), store)
		practice.theme = theme
		return practice

	def test_nothing_is_given_before_the_first_subject(self):
		"""No theme, no subject, no exam: nothing to time or to wait for."""
		practice = PracticeSession(self.catalog_and_themes)
		self.assertEqual(self.asked, 0)
		self.assertIsNone(practice.theme)
		self.assertEqual((practice.seen, practice.passed, practice.attempts), (set(), 0, 0))
		self.assertIsNone(practice.variant)
		self.assertIsNone(practice.exam)
		self.assertIsNone(practice.started_at)
		self.assertEqual(practice.wait_left(), 0)

	def test_the_exercises_of_a_theme(self):
		practice = self.practice()
		self.assertEqual([exo.name for exo in practice.exercises_of("char_sets")], ["two_modes", "one_mode"])
		self.assertEqual([exo.name for exo in practice.exercises_of("words")], [])

	def test_the_themes_that_can_be_practised_have_an_exercise(self):
		"""Sorted, those of a language when one is given; never a theme without an exercise."""
		practice = self.practice()
		self.assertEqual(practice.practisable_themes(), ["char_sets", "py_sets"])
		self.assertEqual(practice.practisable_themes("c"), ["char_sets"])
		self.assertEqual(practice.practisable_themes("python"), ["py_sets"])
		self.assertEqual(practice.practisable_themes("rust"), [])

	def test_a_subject_is_a_draw_of_the_theme_not_given_before(self):
		"""The same draw as draw_practice: a seeded rng gives the same subjects."""
		practice = self.practice(rng=Random(4))
		variant = practice.next_subject()
		expected = draw_practice([TWO_MODES, ONE_MODE], Random(4), set())
		self.assertIs(practice.variant, variant)
		self.assertEqual(variant.id, expected.id)
		self.assertEqual(practice.seen, {variant.id})
		self.assertEqual(practice.passed, 0)

	def test_the_three_subjects_of_the_theme_come_one_after_the_other(self):
		practice = self.practice()
		subjects = {subject(practice.next_subject()) for _ in range(3)}
		self.assertEqual(len(subjects), 3)
		self.assertEqual(len(practice.seen), 3)

	def test_a_subject_passed_counts_and_gives_the_next_one(self):
		practice = self.practice()
		first = practice.next_subject()
		second = practice.subject_passed()
		self.assertEqual(practice.passed, 1)
		self.assertIs(practice.variant, second)
		self.assertNotEqual(subject(second), subject(first))
		self.assertEqual(practice.seen, {first.id, second.id})

	def test_its_grademe_are_counted_and_kept_as_practice(self):
		with tempfile.TemporaryDirectory() as folder:
			store = SessionStore(Path(folder))
			practice = self.practice(store=store)
			practice.next_subject()
			practice.count_attempt()
			self.assertTrue(practice.keep_grade(True))
			self.assertEqual(practice.attempts, 1)
			[kept] = store.grades()
			self.assertEqual((kept["source"], kept["variant"], kept["themes"], kept["passed"]),
				("practice", practice.variant.id, ["char_sets"], True))
