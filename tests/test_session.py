"""Tests of pal42.session: the exam in progress and the history, in ~/.42pal/.

Run all the tests from the project root with: python3 -m unittest -v
"""

import errno
import json
import os
import tempfile
import unittest
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from unittest import mock

from pal42.session import Session, SessionStore, set_aside, write_atomic

SESSION = Session(
	exam="rank02", level=2, variant="char_filter#17", started_at=1_700_000_000.0,
	mode="exam", attempts=3, oks=1, failures=2, passed_levels=[1],
	next_grademe_at=1_700_000_600.0, warned=False,
)

class TestSessionStore(unittest.TestCase):
	"""SessionStore(folder): session.json and history.json in that folder."""

	def setUp(self):
		self.tmp = tempfile.TemporaryDirectory()
		self.store = SessionStore(Path(self.tmp.name) / ".42pal")

	def tearDown(self):
		self.tmp.cleanup()

	def test_saving_then_loading_gives_the_same_session(self):
		"""Every field comes back as it was, even in a new store."""
		self.store.save(SESSION)
		self.assertEqual(SessionStore(self.store.folder).load(), SESSION)

	def test_the_values_of_the_subject_are_saved_with_it(self):
		"""params, the values drawn: an update that changes the exercise cannot change the subject."""
		session = Session(**{**SESSION.__dict__, "params": {"mode": "common", "order": "first"}})
		self.store.save(session)
		self.assertEqual(SessionStore(self.store.folder).load(), session)

	def test_a_session_saved_before_the_params_is_still_read(self):
		"""An old session.json, without params: read with params None, never set aside."""
		old = {key: value for key, value in asdict(SESSION).items() if key != "params"}
		self.store.folder.mkdir(parents=True)
		self.store.session_file.write_text(json.dumps(old), encoding="utf-8")
		self.assertEqual(self.store.load(), SESSION)
		self.assertIsNone(self.store.load().params)
		self.store.save(SESSION)
		self.assertEqual(self.store.moved_aside, [])

	def test_no_session_and_a_broken_file_both_give_none(self):
		"""Nothing saved, or a file that is not a session: no session, no crash."""
		self.assertIsNone(self.store.load())
		self.store.folder.mkdir(parents=True)
		(self.store.folder / "session.json").write_text("{not json", encoding="utf-8")
		self.assertIsNone(self.store.load())

	def test_clear_removes_the_session(self):
		"""Once the exam is over, there is nothing to resume."""
		self.store.save(SESSION)
		self.store.clear()
		self.assertIsNone(self.store.load())

	def test_finished_exams_are_kept_in_the_history_across_sessions(self):
		"""Each finished exam is added; a new store finds them all, in order."""
		first = {"exam": "rank02", "levels_passed": [1], "attempts": 2, "oks": 1}
		second = {"exam": "piscine", "levels_passed": [], "attempts": 1, "oks": 0}
		self.store.add_history(first)
		SessionStore(self.store.folder).add_history(second)
		self.assertEqual(SessionStore(self.store.folder).history(), [first, second])

	def test_an_exam_already_in_the_history_is_finished(self):
		"""Same exam, same start: its end is kept, its session.json could not be removed then."""
		self.store.add_history({"exam": "rank02", "end": "finish"})
		self.assertFalse(self.store.finished(SESSION))
		self.store.add_history({"exam": "rank03", "started_at": SESSION.started_at})
		self.store.add_history({"exam": "rank02", "started_at": SESSION.started_at + 1})
		self.assertFalse(self.store.finished(SESSION))
		self.store.add_history({"exam": "rank02", "started_at": SESSION.started_at, "end": "finish"})
		self.assertTrue(self.store.finished(SESSION))
		self.store.history_file.write_text("[{", encoding="utf-8")
		self.assertFalse(self.store.finished(SESSION))

	def test_add_history_says_whether_it_was_written(self):
		"""False when the write is skipped: the shell then keeps the session.json of the exam."""
		self.assertTrue(self.store.add_history({"exam": "rank02"}))
		with mock.patch("pal42.session.write_atomic", side_effect=OSError(errno.ENOSPC, "full")):
			self.assertFalse(self.store.add_history({"exam": "rank03"}))
		self.assertEqual(self.store.history(), [{"exam": "rank02"}])

	def test_the_end_of_an_exam_is_kept_with_it(self):
		"""ended: the history entry of an exam over, kept until the history can be written."""
		session = Session(**{**SESSION.__dict__, "ended": {"exam": "rank02", "end": "finish"}})
		self.store.save(session)
		self.assertEqual(SessionStore(self.store.folder).load(), session)

	def test_broken_history_gives_an_empty_one(self):
		"""history.json cut in the middle: an empty history, no crash."""
		self.store.folder.mkdir(parents=True)
		(self.store.folder / "history.json").write_text("[{", encoding="utf-8")
		self.assertEqual(self.store.history(), [])

class TestAFileThatCannotBeRead(unittest.TestCase):
	"""Never written over: set aside to <name>.broken-<date> first, and read as nothing meanwhile."""

	def setUp(self):
		self.tmp = tempfile.TemporaryDirectory()
		self.addCleanup(self.tmp.cleanup)
		self.store = SessionStore(Path(self.tmp.name) / ".42pal")
		self.store.folder.mkdir(parents=True)

	def write(self, name, content):
		(self.store.folder / name).write_bytes(content)

	def broken(self, name):
		"""The files set aside from `name`, with what they hold."""
		return {path.name: path.read_bytes() for path in self.store.folder.glob(f"{name}.broken-*")}

	def test_a_history_cut_in_the_middle_is_kept_aside(self):
		"""The finding: 5 bytes cut off, then a new exam; before, every past exam was lost."""
		whole = json.dumps([{"exam": "rank02", "grade": 100}] * 3, indent="\t").encode()
		self.write("history.json", whole[:-5])
		self.assertEqual(self.store.history(), [])
		self.store.add_history({"exam": "rank03"})
		self.assertEqual(self.store.history(), [{"exam": "rank03"}])
		kept = self.broken("history.json")
		self.assertEqual(list(kept.values()), [whole[:-5]])
		self.assertRegex(next(iter(kept)), r"^history\.json\.broken-\d{8}-\d{6}$")
		self.assertEqual([path.name for path in self.store.moved_aside], list(kept))

	def test_wrong_root_and_wrong_encoding(self):
		self.write("history.json", b'{"exam": "rank02"}')
		self.write("grades.json", b"\xff\xfe[]")
		self.store.add_history({"exam": "rank03"})
		self.store.add_grade({"passed": True})
		self.assertEqual(list(self.broken("history.json").values()), [b'{"exam": "rank02"}'])
		self.assertEqual(list(self.broken("grades.json").values()), [b"\xff\xfe[]"])
		self.assertEqual(self.store.grades(), [{"passed": True}])

	def test_a_broken_session_is_set_aside_by_save_and_by_clear(self):
		self.write("session.json", b'{"exam": "rank02", "unknown": 1}')
		self.assertIsNone(self.store.load())
		self.store.save(SESSION)
		self.assertEqual(self.store.load(), SESSION)
		self.assertEqual(list(self.broken("session.json").values()), [b'{"exam": "rank02", "unknown": 1}'])
		self.write("session.json", b"{not json")
		self.store.clear()
		self.assertFalse(self.store.session_file.exists())
		self.assertIn(b"{not json", self.broken("session.json").values())

	def test_a_session_of_an_unknown_mode_is_broken(self):
		"""Written by hand, or by a later 42pal: not resumed, and set aside before the next write."""
		for mode in ("speedrun", "", None, ["exam"], 1):
			content = json.dumps({**asdict(SESSION), "mode": mode}).encode()
			self.write("session.json", content)
			self.assertIsNone(self.store.load(), mode)
			self.store.save(SESSION)
			self.assertEqual(self.store.load(), SESSION)
			self.assertIn(content, self.broken("session.json").values())

	def test_a_session_whose_end_is_not_a_dict_is_broken(self):
		for ended in ("finish", [1], 3):
			content = json.dumps({**asdict(SESSION), "ended": ended}).encode()
			self.write("session.json", content)
			self.assertIsNone(self.store.load(), ended)

	def test_a_file_set_aside_before_is_never_written_over(self):
		when = datetime(2026, 11, 26, 15, 30, 12)
		for content in (b"[1", b"[2", b"[3"):
			self.write("history.json", content)
			set_aside(self.store.history_file, when)
		self.assertEqual(self.broken("history.json"), {"history.json.broken-20261126-153012": b"[1",
			"history.json.broken-20261126-153012-2": b"[2", "history.json.broken-20261126-153012-3": b"[3"})

	def test_no_file_and_a_good_file_are_never_set_aside(self):
		self.store.add_history({"exam": "rank02"})
		self.store.add_history({"exam": "rank03"})
		self.store.add_grade({"passed": True})
		self.store.save(SESSION)
		self.store.clear()
		self.assertEqual(sorted(path.name for path in self.store.folder.iterdir()), ["grades.json", "history.json"])
		self.assertEqual(self.store.moved_aside, [])

class TestAFileThatCannotBeOpenedForNow(unittest.TestCase):
	"""No permission, a disk error: the file may be right, so it is neither set aside nor written over.

	Its write is skipped (skipped lists it), the exam goes on, and reading it gives nothing meanwhile.
	"""

	def setUp(self):
		self.tmp = tempfile.TemporaryDirectory()
		self.addCleanup(self.tmp.cleanup)
		self.store = SessionStore(Path(self.tmp.name) / ".42pal")
		self.store.add_history({"exam": "rank02"})
		self.store.add_grade({"passed": True})
		self.store.save(SESSION)
		self.files = (self.store.history_file, self.store.grades_file, self.store.session_file)
		self.before = {path: path.read_bytes() for path in self.files}

	def write_everything(self):
		self.store.add_history({"exam": "rank03"})
		self.store.add_grade({"passed": False})
		self.store.save(Session(**{**SESSION.__dict__, "level": 3}))
		self.store.clear()

	def assertKept(self):
		self.assertEqual({path: path.read_bytes() for path in self.files}, self.before)
		self.assertEqual(sorted(path.name for path in self.store.folder.iterdir()),
			["grades.json", "history.json", "session.json"])
		self.assertEqual(self.store.moved_aside, [])

	@unittest.skipIf(os.geteuid() == 0, "root reads a file even without the permission")
	def test_no_permission(self):
		for path in self.files:
			path.chmod(0)
			self.addCleanup(path.chmod, 0o600)
		self.assertEqual((self.store.history(), self.store.grades(), self.store.load()), ([], [], None))
		self.write_everything()
		for path in self.files:
			path.chmod(0o600)
		self.assertKept()
		history, grades, session = self.files
		self.assertEqual(self.store.skipped, [history, grades, session, session])

	def test_a_disk_error_or_too_many_open_files(self):
		for number in (errno.EIO, errno.EMFILE):
			with mock.patch.object(Path, "read_text", side_effect=OSError(number, os.strerror(number))):
				self.assertEqual((self.store.history(), self.store.grades(), self.store.load()), ([], [], None))
				self.write_everything()
			self.assertKept()
		self.assertEqual(len(self.store.skipped), 8)

class TestWrittenAtOnce(unittest.TestCase):
	"""A crash in the middle of a write leaves the file as it was, and no temporary file."""

	def setUp(self):
		self.tmp = tempfile.TemporaryDirectory()
		self.addCleanup(self.tmp.cleanup)
		self.store = SessionStore(Path(self.tmp.name) / ".42pal")
		self.store.add_history({"exam": "rank02"})
		self.store.add_grade({"passed": True})
		self.store.save(SESSION)
		self.before = {path.name: path.read_bytes() for path in self.store.folder.iterdir()}

	def assertUntouched(self):
		self.assertEqual({path.name: path.read_bytes() for path in self.store.folder.iterdir()}, self.before)

	def test_a_crash_before_the_replace(self):
		for write in (lambda: self.store.add_history({"exam": "rank03"}), lambda: self.store.add_grade({"passed": False}),
				lambda: self.store.save(Session(**{**SESSION.__dict__, "level": 3}))):
			with mock.patch("pal42.session.os.replace", side_effect=KeyboardInterrupt):
				with self.assertRaises(KeyboardInterrupt):
					write()
			self.assertUntouched()

	def test_a_crash_while_writing(self):
		with mock.patch("pal42.session.os.fsync", side_effect=KeyboardInterrupt):
			with self.assertRaises(KeyboardInterrupt):
				self.store.add_history({"exam": "rank03"})
		self.assertUntouched()

	def test_the_file_is_replaced_whole(self):
		self.store.add_history({"exam": "rank03"})
		self.assertEqual(self.store.history(), [{"exam": "rank02"}, {"exam": "rank03"}])
		self.assertEqual(sorted(path.name for path in self.store.folder.iterdir()),
			["grades.json", "history.json", "session.json"])

	def test_through_a_link_its_target_is_written(self):
		target = Path(self.tmp.name) / "kept.json"
		target.write_text("{}", encoding="utf-8")
		link = Path(self.tmp.name) / "link.json"
		os.symlink(target, link)
		write_atomic(link, '{"language": "fr"}')
		self.assertTrue(link.is_symlink())
		self.assertEqual(target.read_text(encoding="utf-8"), '{"language": "fr"}')

class TestAWriteThatFails(unittest.TestCase):
	"""A full disk, a read-only folder: the file stays as it was, its write is skipped (skipped lists it), and no error comes out.

	The exam goes on with the last good save.
	"""

	def setUp(self):
		self.tmp = tempfile.TemporaryDirectory()
		self.addCleanup(self.tmp.cleanup)
		self.store = SessionStore(Path(self.tmp.name) / ".42pal")
		self.store.add_history({"exam": "rank02"})
		self.store.add_grade({"passed": True})
		self.store.save(SESSION)
		self.files = (self.store.history_file, self.store.grades_file, self.store.session_file)
		self.before = {path.name: path.read_bytes() for path in self.store.folder.iterdir()}

	def write_everything(self):
		self.store.add_history({"exam": "rank03"})
		self.store.add_grade({"passed": False})
		self.store.save(Session(**{**SESSION.__dict__, "level": 3}))

	def assertUntouched(self):
		self.assertEqual({path.name: path.read_bytes() for path in self.store.folder.iterdir()}, self.before)
		self.assertEqual(self.store.moved_aside, [])

	def test_a_full_disk(self):
		full = OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))
		for where in ("tempfile.mkstemp", "os.fsync", "os.replace"):
			with mock.patch(f"pal42.session.{where}", side_effect=full):
				self.write_everything()
			self.assertUntouched()
		self.assertEqual(self.store.skipped, list(self.files) * 3)

	@unittest.skipIf(os.geteuid() == 0, "root writes even in a read-only folder")
	def test_a_read_only_folder(self):
		self.store.folder.chmod(0o500)
		self.addCleanup(self.store.folder.chmod, 0o700)
		self.write_everything()
		self.store.clear()
		self.store.folder.chmod(0o700)
		self.assertUntouched()
		history, grades, session = self.files
		self.assertEqual(self.store.skipped, [history, grades, session, session])

	@unittest.skipIf(os.geteuid() == 0, "root writes even in a read-only folder")
	def test_a_broken_file_that_cannot_be_set_aside(self):
		"""Not moved and not written over: left as it is, and its write skipped."""
		self.store.session_file.write_text("{not json", encoding="utf-8")
		self.store.folder.chmod(0o500)
		self.addCleanup(self.store.folder.chmod, 0o700)
		self.store.save(SESSION)
		self.store.clear()
		self.store.folder.chmod(0o700)
		self.assertEqual(self.store.session_file.read_text(encoding="utf-8"), "{not json")
		self.assertEqual(list(self.store.folder.glob("*.broken-*")), [])
		self.assertEqual(self.store.moved_aside, [])
		self.assertEqual(self.store.skipped, [self.store.session_file] * 2)
