"""Tests of pal42.practice: drawing subjects to practise one theme.

Run all the tests from the project root with: python3 -m unittest -v
"""

import unittest
from random import Random

from pal42.catalog import load_catalog
from pal42.model import Param
from pal42.practice import draw_practice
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
