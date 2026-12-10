"""Tests of pal42.exam_session: the state and the rules of an exam, with no front end.

Run all the tests from the project root with: python3 -m unittest -v
"""

import errno
import json
import math
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from random import Random
from unittest import mock

from pal42.catalog import Catalog
from pal42.exam import Exam, load_exam
from pal42.exam_session import (RETRY_OF_MODE, WARNING_SECONDS, ExamSession, LevelPassed, Resumed,
	load_saved)
from pal42.model import Param
from pal42.retry import RetryPolicy
from pal42.session import KEPT, LOST, WAITING, Session, SessionStore, write_atomic
from pal42.themes import Theme
from pal42.variant import draw
from tests.helpers import ECHO, echo_oracle, echo_tests, make_exercise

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

# The real rank02 (180 minutes), with echo_first as the only exercise, at levels 1 and 2.
ECHO_THEMES = {"char_sets": Theme("char_sets", "Compare characters", {"rank02": (1, 2)})}
ECHO_CATALOG = Catalog({"echo_first": ECHO.exercise}, [])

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

def full_disk(*args, **kwargs):
	"""write_atomic on a full disk: nothing can be written."""
	raise OSError(errno.ENOSPC, "No space left on device")

class StoreTest(unittest.TestCase):
	"""A SessionStore in a temporary folder, rank02 and a clock."""

	def setUp(self):
		self.tmp = tempfile.TemporaryDirectory()
		self.addCleanup(self.tmp.cleanup)
		self.store = SessionStore(Path(self.tmp.name) / ".42pal")
		self.clock = FakeClock()
		self.rng = Random(1)
		self.exam = load_exam("rank02", catalog=ECHO_CATALOG, themes=ECHO_THEMES)

	def started(self, mode="exam", store=True):
		"""A session of rank02 in `mode`, at its first subject."""
		session = ExamSession(self.clock, self.rng, mode, self.store if store else None)
		session.choose(self.exam, mode)
		session.start(self.exam, 1)
		return session

class TestKeeping(StoreTest):
	"""What is kept of an exam: the exam in progress, each grademe, its end."""

	def test_nothing_is_kept_without_a_store(self):
		session = self.started(store=False)
		self.assertFalse(session.save())
		self.assertFalse(session.keep_grade(True))
		self.assertIsNone(session.keep_end("finish", 60))
		self.assertFalse(self.store.folder.exists())

	def test_nothing_is_saved_before_the_first_subject(self):
		self.assertFalse(ExamSession(self.clock, self.rng, "exam", self.store).save())
		self.assertIsNone(self.store.load())

	def test_the_exam_in_progress_is_saved_with_the_values_of_its_subject(self):
		session = self.started()
		session.count_attempt()
		session.fail()
		self.assertTrue(session.save())
		self.assertEqual(self.store.load(), Session(
			"rank02", 1, session.variant.id, 1000.0, "exam", 1, 0, 1, [], 1030.0, False, False,
			params=session.variant.params))

	def test_a_grademe_goes_to_grades_json(self):
		session = self.started()
		self.assertTrue(session.keep_grade(False))
		session.cheated = True
		session.keep_grade(True)
		first, second = self.store.grades()
		self.assertEqual(first, {
			"when": datetime.fromtimestamp(1000.0).isoformat(timespec="seconds"),
			"variant": session.variant.id, "exercise": "echo_first", "themes": list(ECHO.exercise.themes),
			"language": "c", "passed": False, "source": "rank02",
		})
		self.assertEqual((second["passed"], second["cheat"]), (True, True))

	def test_a_grademe_with_no_exam_is_one_of_practice(self):
		session = self.started()
		session.exam = None
		session.keep_grade(True)
		self.assertEqual(self.store.grades()[0]["source"], "practice")

	def test_the_end_goes_to_the_history_and_the_saved_exam_away(self):
		session = self.started()
		session.save()
		session.count_attempt()
		session.pass_level()
		self.clock.now += 600
		self.assertEqual(session.keep_end("finish", 600.4), KEPT)
		self.assertIsNone(self.store.load())
		self.assertEqual(self.store.history(), [{
			"exam": "rank02", "title": "Exam Rank 02", "started_at": 1000.0,
			"ended_at": datetime.fromtimestamp(1600.0).isoformat(timespec="seconds"),
			"levels_passed": [1], "grade": 25.0, "attempts": 1, "oks": 1, "seconds": 600,
			"mode": "exam", "end": "finish",
		}])

	def test_the_history_says_when_the_cheat_menu_was_used(self):
		session = self.started()
		session.cheated = True
		self.assertTrue(session.history_entry("finish", 60)["cheat"])

	def test_an_end_the_history_cannot_take_waits_for_it(self):
		"""The history unreadable for a while: the end waits in pending.json, session.json goes."""
		session = self.started()
		session.save()
		history = self.store.history_file
		def write(path, text):
			if Path(path).name == history.name:
				full_disk()
			write_atomic(path, text)
		with mock.patch("pal42.session.write_atomic", side_effect=write):
			self.assertEqual(session.keep_end("finish", 60), WAITING)
		self.assertIsNone(self.store.load())
		self.assertEqual([end["end"] for end in self.store.waiting()], ["finish"])

	def test_an_end_kept_nowhere_leaves_the_saved_exam_to_resume(self):
		"""A full disk: LOST, and session.json stays as last saved."""
		session = self.started()
		session.save()
		with mock.patch("pal42.session.write_atomic", side_effect=full_disk):
			self.assertEqual(session.keep_end("finish", 60), LOST)
		self.assertEqual(self.store.load(), session.snapshot())
		self.assertEqual(len(self.store.lost), 1)

	def test_an_abandoned_exam_counts_no_more_than_its_duration(self):
		"""Abandoned or timed out 20 minutes after its end: 180 minutes spent, not 200."""
		session = self.started("exam")
		self.clock.now += 200 * 60
		self.assertEqual(session.forget("abandoned"), KEPT)
		self.assertEqual(self.store.history()[0]["seconds"], 180 * 60)
		self.assertEqual(self.store.history()[0]["end"], "abandoned")

	def test_a_revision_has_no_duration_to_cap_its_time(self):
		session = self.started("revision")
		self.clock.now += 200 * 60
		session.forget("abandoned")
		self.assertEqual(self.store.history()[0]["seconds"], 200 * 60)

class TestLoadSaved(StoreTest):
	"""./42pal again after the terminal was closed: the exam to resume, or why there is none."""

	def save(self, minutes_ago=10, variant="echo_first#5", **fields):
		"""rank02 started `minutes_ago`, at level 2, saved; with `fields` changed."""
		self.store.save(Session(**{**dict(
			exam="rank02", level=2, variant=variant, started_at=self.clock.now - minutes_ago * 60,
			mode="exam", attempts=2, oks=1, failures=1, passed_levels=[1], next_grademe_at=self.clock.now + 30,
			warned=False, cheat=True), **fields}))

	def load(self, catalog=ECHO_CATALOG):
		return load_saved(self.store, lambda: (catalog, ECHO_THEMES), self.clock, self.rng)

	def no_catalog(self):
		self.fail("the catalog was loaded, with no exam to put back")

	def test_nothing_to_resume_without_a_store(self):
		self.assertEqual(load_saved(None, self.no_catalog, self.clock, self.rng), Resumed())

	def test_nothing_to_resume_when_nothing_was_saved(self):
		self.assertEqual(load_saved(self.store, self.no_catalog, self.clock, self.rng), Resumed())

	def test_the_saved_exam_comes_back_as_it_was(self):
		"""The same level, subject, counts and waits; its time kept running while away."""
		self.save(10)
		resumed = self.load()
		session = resumed.session
		self.assertEqual((resumed.gone, resumed.timed_out), (None, None))
		self.assertEqual((session.exam.id, session.level, session.variant.id, session.mode),
			("rank02", 2, "echo_first#5", "exam"))
		self.assertEqual((session.attempts, session.oks, session.failures, session.passed_levels),
			(2, 1, 1, [1]))
		self.assertEqual((session.started_at, session.next_grademe_at), (1000.0 - 600, 1030.0))
		self.assertEqual((session.warned, session.cheated), (False, True))
		self.assertEqual(session.retry, self.exam.retry["hard"])
		self.assertIs(session.clock, self.clock)
		self.assertIs(session.rng, self.rng)
		self.assertIs(session.store, self.store)
		self.assertEqual(session.time_left(), 170 * 60)
		self.assertEqual(session.wait_left(), 30)
		# Still saved: the exam goes on.
		self.assertIsNotNone(self.store.load())

	def test_a_revision_comes_back_with_its_soft_waits(self):
		self.save(600, mode="revision")
		session = self.load().session
		self.assertEqual((session.mode, session.retry), ("revision", self.exam.retry["soft"]))
		self.assertEqual(session.time_left(), math.inf)

	def test_the_ends_waiting_for_the_history_are_written_first(self):
		self.store.folder.mkdir(parents=True)
		self.store.pending_file.write_text(json.dumps([{"exam": "rank02", "started_at": 1.0, "end": "finish"}]),
			encoding="utf-8")
		self.assertEqual(load_saved(self.store, self.no_catalog, self.clock, self.rng), Resumed())
		self.assertEqual([end["started_at"] for end in self.store.history()], [1.0])
		self.assertFalse(self.store.pending_file.exists())

	def test_an_exam_whose_time_ran_out_while_away_goes_to_the_history(self):
		"""Started 200 minutes ago (180 allowed): kept as "time", with 180 minutes spent."""
		self.save(200)
		resumed = self.load()
		self.assertIs(resumed.timed_out, resumed.session.exam)
		self.assertEqual(resumed.timed_out.id, "rank02")
		self.assertIsNone(resumed.gone)
		[end] = self.store.history()
		self.assertEqual((end["end"], end["seconds"], end["levels_passed"], end["cheat"]), ("time", 180 * 60, [1], True))
		self.assertIsNone(self.store.load())

	def test_a_subject_gone_from_the_catalog_cannot_be_resumed(self):
		self.save(10, variant="gone#3")
		self.assertEqual(self.load(), Resumed(gone="gone#3"))
		self.assertIsNone(self.store.load())
		self.assertEqual(self.store.history(), [])

	def test_an_exam_gone_cannot_be_resumed(self):
		self.save(10, exam="rank99")
		self.assertEqual(self.load(), Resumed(gone="echo_first#5"))
		self.assertIsNone(self.store.load())

	def test_an_exam_already_in_the_history_is_never_resumed_nor_kept_twice(self):
		"""Its session.json could not be removed at its end: removed now."""
		self.save(10)
		self.store.add_history({"exam": "rank02", "started_at": self.clock.now - 600, "end": "finish"})
		self.assertEqual(load_saved(self.store, self.no_catalog, self.clock, self.rng), Resumed())
		self.assertEqual(len(self.store.history()), 1)
		self.assertIsNone(self.store.load())

	def test_the_end_saved_by_an_older_42pal_goes_to_the_history(self):
		"""A session.json with its end in it (the 42pal of 2026-12-02): that end is kept, the file removed."""
		end = {"exam": "rank02", "started_at": self.clock.now - 600, "end": "time"}
		self.save(10, ended=end)
		self.assertEqual(load_saved(self.store, self.no_catalog, self.clock, self.rng), Resumed())
		self.assertEqual(self.store.history(), [end])
		self.assertIsNone(self.store.load())

	def test_an_old_end_kept_nowhere_leaves_its_session_json(self):
		"""A full disk: that end can go nowhere, so session.json stays until it can."""
		self.save(10, ended={"exam": "rank02", "started_at": self.clock.now - 600, "end": "time"})
		with mock.patch("pal42.session.write_atomic", side_effect=full_disk):
			self.assertEqual(load_saved(self.store, self.no_catalog, self.clock, self.rng), Resumed())
		self.assertIsNotNone(self.store.load())
		self.assertEqual(self.store.history(), [])

	def test_the_saved_values_come_back_though_an_update_changed_what_the_seed_draws(self):
		def echo(*values):
			return make_exercise(name="echo_first", assignment_name="echo_$mode",
				expected_files=("echo_$mode.c",), params=(Param("mode", values),),
				oracle=echo_oracle, generate_tests=echo_tests)
		before, updated = echo("common", "only_first"), echo("only_first", "common")
		params = draw(before, 5).params
		# The same seed draws the other value since the update.
		self.assertNotEqual(draw(updated, 5).params, params)
		self.save(10, params=params)
		session = self.load(Catalog({"echo_first": updated}, [])).session
		self.assertEqual((session.variant.id, session.variant.params), ("echo_first#5", params))
