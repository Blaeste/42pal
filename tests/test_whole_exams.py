"""Every exam, played from its first level to the end: it must reach 100/100.

At each level, the shell draws a subject like at the real exam; the test
hands in the reference solution of that subject, as a student would hand in
a right rendu, then types grademe. The exam must go up level by level and
end passed, kept in the history. This checks together the levels of the
exams, the draw, the subjects written, the grading and the end of an exam.

Like the other tests that go through the catalog, it plays only the exams
that hold an exercise of PAL42_EXERCISES when that variable names some
(tests.helpers): on GitHub, the exercises that changed. It is also the only
test that plays the shell through a whole exam, so it always plays one: with
no exam to play ("none": a change to the shell, the session or another
test, see tools/ci_scope.py), the shortest exam.

Run all the tests from the project root with: python3 -m unittest -v
"""

import io
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from random import Random
from unittest import mock

import pal42.cli  # noqa: F401 (puts vendor/ on the path, for rich)
from rich.console import Console

from pal42.catalog import load_catalog
from pal42.cli.shell import Shell
from pal42.cli.workspace import Workspace
from pal42.exam import list_exams, load_exam
from pal42.reference import reference_files, reference_path
from pal42.session import SessionStore
from pal42.themes import load_themes
from tests.helpers import selected_exercises

THEMES = load_themes()
CATALOG = load_catalog(themes=THEMES)

def exercise_names(exam):
	"""The names of the exercises that can be drawn in `exam`, sorted."""
	return sorted({exo.name for level in exam.playable_levels for exo in exam.exercises_at(level)})

def shortest(exam):
	"""What makes an exam quick to play: its levels, then its id (the same choice everywhere)."""
	return exam.level_count, exam.id

def exams_to_play():
	"""Every exam, or those where an exercise of PAL42_EXERCISES can be drawn; else the shortest."""
	exams = [load_exam(exam_id, catalog=CATALOG, themes=THEMES) for exam_id in list_exams()]
	return [exam for exam in exams if selected_exercises(exercise_names(exam))] or [min(exams, key=shortest)]

def hand_in(shell):
	"""Write the reference solution of the current subject in its rendu folder.

	A ref.c chooses its variant with -D flags, which the student's compile
	command does not have: they become #define lines on top of the copy.
	"""
	variant = shell.variant
	exo = variant.exercise
	rendu = shell.workspace.rendu / variant.name
	rendu.mkdir(parents=True, exist_ok=True)
	sources = reference_files(variant, reference_path(exo, CATALOG.folders[exo.name]))
	for index, (name, source) in enumerate(sources.items()):
		if index == 0 and exo.language == "c":
			defines = "".join(f"#define {flag[2:]}\n" for flag in variant.defines)
			(rendu / name).write_text(defines + source.read_text(encoding="utf-8"), encoding="utf-8")
		else:
			shutil.copy(source, rendu / name)

class TestWholeExams(unittest.TestCase):
	"""Each exam of exams/, passed with the reference solutions."""

	def test_every_exam_can_be_passed_level_by_level(self):
		for exam in exams_to_play():
			exam_id = exam.id
			with self.subTest(exam_id), tempfile.TemporaryDirectory() as tmp:
				console = Console(file=io.StringIO(), width=100, color_system=None)
				store = SessionStore(Path(tmp) / "state")
				shell = Shell(console, None, None, Workspace(Path(tmp) / "42pal_exam"), rng=Random(42),
					sleep=lambda seconds: None, mode="revision", store=store, catalog=CATALOG, themes=THEMES)
				shell.retry = exam.retry["soft"]
				shell.start(exam, exam.playable_levels[0])
				played = []
				over = False
				while not over:
					self.assertLessEqual(len(played), exam.level_count, "more grademe than levels")
					played.append((shell.level, shell.variant.id))
					hand_in(shell)
					over = shell.handle("grademe")
					text = console.file.getvalue()
					# ✗ marks a failed grademe; the trace follows it.
					self.assertNotIn("✗", text, f"{exam_id}, level {played[-1]}:\n{text[-3000:]}")
				self.assertEqual([level for level, _ in played], list(range(1, exam.level_count + 1)))
				self.assertGreaterEqual(shell.grade, 100)
				self.assertEqual(store.history()[-1]["end"], "passed")
				self.assertIn("End of the exam", console.file.getvalue())

class TestExamsToPlay(unittest.TestCase):
	"""Which exams are played, from PAL42_EXERCISES."""

	def played(self, value):
		with mock.patch.dict(os.environ, {"PAL42_EXERCISES": value}):
			return [exam.id for exam in exams_to_play()]

	def test_all_or_empty_plays_every_exam(self):
		self.assertEqual(self.played("all"), list_exams())
		self.assertEqual(self.played(""), list_exams())
		with mock.patch.dict(os.environ):
			os.environ.pop("PAL42_EXERCISES", None)
			self.assertEqual([exam.id for exam in exams_to_play()], list_exams())

	def test_names_play_the_exams_that_hold_them(self):
		played = self.played("mirror_word")
		self.assertTrue(played)
		self.assertLess(len(played), len(list_exams()))
		for exam_id in played:
			self.assertIn("mirror_word", exercise_names(load_exam(exam_id, catalog=CATALOG, themes=THEMES)))

	def test_with_no_exam_to_play_the_shortest_is_played_all_the_same(self):
		"""none (a change to the shell or the session), or an exercise of no exam: one exam, the shortest."""
		exams = [load_exam(exam_id, catalog=CATALOG, themes=THEMES) for exam_id in list_exams()]
		fewest = min(exam.level_count for exam in exams)
		for value in ("none", "no_such_exercise"):
			with self.subTest(value):
				played = self.played(value)
				self.assertEqual(len(played), 1)
				self.assertEqual(load_exam(played[0], catalog=CATALOG, themes=THEMES).level_count, fewest)
				self.assertEqual(played, self.played(value))
