"""Tests of pal42.exam_session: the state and the rules of an exam, with no front end.

Run all the tests from the project root with: python3 -m unittest -v
"""

import math
import unittest
from random import Random

from pal42.exam import Exam
from pal42.exam_session import RETRY_OF_MODE, WARNING_SECONDS, ExamSession, LevelPassed
from pal42.retry import RetryPolicy
from tests.helpers import ECHO

class FakeClock:
	"""A clock that only moves when the test says so, in seconds."""

	def __init__(self):
		self.now = 1000.0

	def __call__(self):
		return self.now

def make_exam(duration_minutes=180, levels=(1, 3)):
	"""An exam of 4 levels where only `levels` have an exercise: echo_first."""
	return Exam("rank02", "Exam Rank 02", "c", 4, duration_minutes, ("cc",),
		{level: ({"char_sets": (ECHO.exercise,)} if level in levels else {}) for level in range(1, 5)}, [],
		{"hard": RetryPolicy((0.5, 2.5, 3)), "soft": RetryPolicy((0, 1, 2))})

def make_session(mode="exam", level=1, clock=None):
	"""A session of make_exam() at `level`, begun at the time of `clock`."""
	clock = clock or FakeClock()
	session = ExamSession(clock, Random(1), mode)
	session.exam, session.level, session.started_at = make_exam(), level, clock()
	return session

class TestBeforeAnExam(unittest.TestCase):
	"""A new session: no exam yet, nothing counted."""

	def test_nothing_is_set_before_the_first_subject(self):
		session = ExamSession()
		self.assertEqual(session.mode, "exam")
		self.assertIsNone(session.exam)
		self.assertIsNone(session.level)
		self.assertIsNone(session.variant)
		self.assertIsNone(session.started_at)
		self.assertEqual((session.attempts, session.failures, session.oks), (0, 0, 0))
		self.assertEqual(session.passed_levels, [])
		self.assertIsNone(session.next_grademe_at)
		self.assertFalse(session.warned)
		self.assertFalse(session.cheated)
		# No waits until a mode gives its own.
		self.assertEqual(session.retry, RetryPolicy((0,)))

	def test_the_clock_and_the_random_draws_are_the_ones_given(self):
		clock, rng = FakeClock(), Random(7)
		session = ExamSession(clock, rng, "revision")
		self.assertIs(session.clock, clock)
		self.assertIs(session.rng, rng)
		self.assertEqual(session.mode, "revision")

class TestTime(unittest.TestCase):
	"""The time of an exam: what passed, what is left."""

	def test_exam_mode_has_the_duration_of_the_exam(self):
		clock = FakeClock()
		session = make_session("exam", clock=clock)
		self.assertEqual(session.time_left(), 180 * 60)
		clock.now += 600
		self.assertEqual(session.elapsed(), 600)
		self.assertEqual(session.time_left(), 180 * 60 - 600)

	def test_the_time_left_goes_below_zero_once_it_is_over(self):
		clock = FakeClock()
		session = make_session("exam", clock=clock)
		clock.now += 180 * 60 + 5
		self.assertEqual(session.time_left(), -5)

	def test_revision_mode_has_no_end(self):
		clock = FakeClock()
		session = make_session("revision", clock=clock)
		clock.now += 10 * 3600
		self.assertEqual(session.time_left(), math.inf)
		self.assertEqual(session.elapsed(), 10 * 3600)

	def test_the_clock_is_read_at_each_question(self):
		"""Never kept: the full screen asks each second, and a resumed exam goes on from now."""
		clock = FakeClock()
		session = make_session("exam", clock=clock)
		for passed in (1, 60, 3600):
			clock.now = 1000.0 + passed
			self.assertEqual(session.elapsed(), passed)

class TestWarning(unittest.TestCase):
	"""One warning, under 10 minutes left."""

	def test_the_warning_comes_once_under_ten_minutes(self):
		session = make_session()
		self.assertFalse(session.take_warning(WARNING_SECONDS + 1))
		self.assertFalse(session.warned)
		self.assertTrue(session.take_warning(WARNING_SECONDS - 1))
		self.assertTrue(session.warned)
		self.assertFalse(session.take_warning(30))

	def test_a_warning_already_given_is_not_given_again(self):
		"""A resumed exam keeps its warned."""
		session = make_session()
		session.warned = True
		self.assertFalse(session.take_warning(30))

class TestWaits(unittest.TestCase):
	"""The waits after a failed grademe: none at first, then longer and longer."""

	def test_no_wait_before_a_failure(self):
		session = make_session()
		self.assertEqual(session.wait_left(), 0)

	def test_the_wait_left_counts_down_to_zero(self):
		clock = FakeClock()
		session = make_session(clock=clock)
		session.next_grademe_at = clock() + 150
		self.assertEqual(session.wait_left(), 150)
		clock.now += 100
		self.assertEqual(session.wait_left(), 50)
		clock.now += 100
		self.assertEqual(session.wait_left(), 0)

	def test_the_cost_of_the_next_ko_grows_with_the_failures(self):
		session = make_session()
		session.retry = session.exam.retry["hard"]
		self.assertEqual(session.wait_if_ko(), 30)
		session.failures = 1
		self.assertEqual(session.wait_if_ko(), 150)
		session.failures = 5
		# Past the end, the last wait repeats.
		self.assertEqual(session.wait_if_ko(), 180)

	def test_each_mode_names_its_waits(self):
		self.assertEqual(make_session("exam").retry_name(), "hard")
		self.assertEqual(make_session("revision").retry_name(), "soft")
		self.assertEqual(RETRY_OF_MODE, {"exam": "hard", "revision": "soft"})

class TestLevelsAndGrade(unittest.TestCase):
	"""The levels with exercises, and the points of each level passed."""

	def test_the_next_level_skips_the_levels_without_exercises(self):
		self.assertEqual(make_session(level=1).next_level(), 3)

	def test_no_next_level_after_the_last_one_with_exercises(self):
		self.assertIsNone(make_session(level=3).next_level())

	def test_the_grade_is_the_points_of_the_levels_passed(self):
		session = make_session()
		self.assertEqual(session.grade, 0)
		session.passed_levels = [1]
		self.assertEqual(session.grade, 25)
		session.passed_levels = [1, 3]
		self.assertEqual(session.grade, 50)

	def test_the_grade_is_the_same_number_as_42_exam_gives(self):
		"""points_per_level times the levels passed: the same float in history.json as before."""
		session = make_session()
		session.exam = Exam("rank03", "Exam Rank 03", "python", 6, 180, ("python3",), {1: {}}, [])
		session.passed_levels = [1, 2, 3]
		self.assertEqual(session.grade, (100 / 6) * 3)

class TestChooseAndStart(unittest.TestCase):
	"""The mode, its waits, and the subjects drawn."""

	def test_each_mode_takes_its_waits_from_the_exam(self):
		exam = make_exam()
		session = ExamSession(FakeClock(), Random(1))
		session.choose(exam, "exam")
		self.assertEqual((session.mode, session.retry), ("exam", exam.retry["hard"]))
		session.choose(exam, "revision")
		self.assertEqual((session.mode, session.retry), ("revision", exam.retry["soft"]))

	def test_choosing_draws_nothing_and_starts_no_clock(self):
		session = ExamSession(FakeClock(), Random(1))
		session.choose(make_exam(), "exam")
		self.assertIsNone(session.variant)
		self.assertIsNone(session.started_at)
		self.assertEqual(session.rng.random(), Random(1).random())

	def test_a_subject_is_one_draw_of_the_exam(self):
		"""The same draw as before: a seeded rng gives the tests the same subjects."""
		exam, rng = make_exam(), Random(5)
		session = ExamSession(FakeClock(), Random(5))
		variant = session.start(exam, 1)
		expected = exam.draw(1, rng)
		self.assertIs(session.variant, variant)
		self.assertEqual((session.exam, session.level), (exam, 1))
		self.assertEqual((variant.id, variant.params), (expected.id, expected.params))
		# Nothing else came from rng.
		self.assertEqual(session.rng.random(), rng.random())

	def test_the_clock_starts_with_the_first_subject_only(self):
		"""Passing a level gives no more time."""
		clock = FakeClock()
		exam, session = make_exam(), ExamSession(clock, Random(1))
		session.choose(exam, "exam")
		session.start(exam, 1)
		self.assertEqual(session.started_at, 1000.0)
		clock.now += 500
		session.start(exam, 3)
		self.assertEqual(session.started_at, 1000.0)
		self.assertEqual(session.level, 3)
		self.assertEqual(session.time_left(), 180 * 60 - 500)

	def test_a_start_keeps_the_waits_set_before(self):
		"""The front ends may set the waits, then start: start never chooses them."""
		session = ExamSession(FakeClock(), Random(1))
		session.retry = RetryPolicy((4,))
		session.start(make_exam(), 1)
		self.assertEqual(session.retry, RetryPolicy((4,)))

class TestGrademe(unittest.TestCase):
	"""What a grademe changes: the attempts, the failures and waits, the levels passed."""

	def test_an_attempt_counts_nothing_else(self):
		session = make_session()
		session.count_attempt()
		session.count_attempt()
		self.assertEqual(session.attempts, 2)
		self.assertEqual((session.failures, session.oks, session.passed_levels), (0, 0, []))
		self.assertIsNone(session.next_grademe_at)

	def test_each_failure_costs_a_longer_wait(self):
		clock = FakeClock()
		session = make_session(clock=clock)
		session.choose(session.exam, "exam")
		self.assertEqual(session.fail(), 30)
		self.assertEqual((session.failures, session.next_grademe_at), (1, 1030.0))
		self.assertEqual(session.wait_left(), 30)
		clock.now += 30
		self.assertEqual(session.fail(), 150)
		self.assertEqual((session.failures, session.next_grademe_at), (2, 1180.0))
		self.assertEqual(session.fail(), 180)
		# Past the end of the list, the last wait repeats.
		self.assertEqual(session.fail(), 180)
		self.assertEqual(session.failures, 4)

	def test_a_wait_of_zero_allows_the_next_grademe_at_once(self):
		session = make_session("revision")
		session.choose(session.exam, "revision")
		self.assertEqual(session.fail(), 0)
		self.assertEqual(session.wait_left(), 0)
		self.assertEqual(session.wait_if_ko(), 60)

	def test_a_passed_level_gives_its_points_and_the_next_level(self):
		session = make_session(level=1)
		session.choose(session.exam, "exam")
		session.fail()
		passed = session.pass_level()
		self.assertEqual(passed, LevelPassed(25, 25, None, 3))
		self.assertEqual((session.failures, session.oks, session.passed_levels), (0, 1, [1]))
		self.assertIsNone(session.next_grademe_at)
		self.assertEqual(session.wait_left(), 0)
		# The next subject is drawn by the front end, after it said the points.
		self.assertEqual(session.level, 1)

	def test_the_last_level_with_exercises_ends_the_exam_below_100(self):
		session = make_session(level=3)
		session.passed_levels = [1]
		self.assertEqual(session.pass_level(), LevelPassed(25, 50, "no more levels", None))

	def test_100_ends_the_exam_as_passed(self):
		session = make_session(level=3)
		session.exam = make_exam(levels=(1, 2, 3, 4))
		session.passed_levels = [1, 2, 4]
		self.assertEqual(session.pass_level(), LevelPassed(25, 100, "passed", 4))

	def test_the_waits_start_again_on_the_next_subject(self):
		"""A retry after a passed level costs the first wait again."""
		session = make_session(level=1)
		session.choose(session.exam, "exam")
		self.assertEqual((session.fail(), session.fail()), (30, 150))
		next_level = session.pass_level().next_level
		session.start(session.exam, next_level)
		self.assertEqual(session.wait_if_ko(), 30)
		self.assertEqual(session.fail(), 30)
