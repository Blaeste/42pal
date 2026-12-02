"""Tests of pal42.update: a newer 42pal on the remote it was cloned from.

Each test builds real git repositories in a temporary folder: a bare remote,
the install (a clone of it), and another clone that pushes new commits. The
other clone also promotes main to the branch stable, as the CI of GitHub
does after a green run: the installs follow stable once it exists.

Run all the tests from the project root with: python3 -m unittest -v
"""

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pal42 import update
from pal42.update import Update, UpdateCheck, apply_update, find_update

def git(*args, cwd):
	subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True,
		env=dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t",
			GIT_COMMITTER_EMAIL="t@t"))

def commit(folder, name, message):
	(folder / name).write_text(message, encoding="utf-8")
	git("add", name, cwd=folder)
	git("commit", "-q", "-m", message, cwd=folder)

def output(*args, cwd):
	"""What git prints, without the newline at the end."""
	return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True).stdout.decode().strip()

def branch(folder):
	return output("rev-parse", "--abbrev-ref", "HEAD", cwd=folder)

def head(folder):
	return output("rev-parse", "HEAD", cwd=folder)

class Repositories(unittest.TestCase):
	"""A bare remote with one commit on main, the install, and another clone that pushes."""

	def setUp(self):
		self.tmp = tempfile.TemporaryDirectory()
		root = Path(self.tmp.name)
		self.remote = root / "remote.git"
		git("init", "-q", "--bare", "-b", "main", str(self.remote), cwd=root)
		self.other = root / "other"
		git("clone", "-q", str(self.remote), str(self.other), cwd=root)
		git("checkout", "-q", "-b", "main", cwd=self.other)
		commit(self.other, "a.txt", "first")
		git("push", "-q", "-u", "origin", "main", cwd=self.other)
		self.install = root / "install"
		git("clone", "-q", str(self.remote), str(self.install), cwd=root)
		# The variable the tests of the other modules set must not stop these.
		self.env = mock.patch.dict(os.environ, {"PAL42_NO_UPDATE": ""})
		self.env.start()

	def tearDown(self):
		self.env.stop()
		self.tmp.cleanup()

	def push(self, name, message):
		"""A new commit on main, pushed."""
		commit(self.other, name, message)
		git("push", "-q", "origin", "main", cwd=self.other)

	def promote(self):
		"""stable moves forward to main, without force: what the CI does after a green run."""
		git("push", "-q", "origin", "main:stable", cwd=self.other)

@unittest.skipUnless(shutil.which("git"), "git is not installed")
class TestUpdate(Repositories):
	"""find_update and apply_update on real repositories, with no stable on the remote: they follow main."""

	def test_nothing_new_gives_none(self):
		self.assertIsNone(find_update(self.install))

	def test_new_commits_are_found_with_their_subjects(self):
		"""Two commits pushed: count 2, the newest subject first."""
		commit(self.other, "b.txt", "feat: add b")
		commit(self.other, "c.txt", "fix: repair c")
		git("push", "-q", cwd=self.other)
		self.assertEqual(find_update(self.install), Update(2, ("fix: repair c", "feat: add b")))

	def test_apply_update_pulls_the_new_commits(self):
		commit(self.other, "b.txt", "feat: add b")
		git("push", "-q", cwd=self.other)
		ok, why = apply_update(self.install)
		self.assertTrue(ok, why)
		self.assertTrue((self.install / "b.txt").is_file())
		self.assertIsNone(find_update(self.install))

	def test_diverged_history_is_not_offered(self):
		"""A local commit the remote does not have: a pull could not go forward."""
		commit(self.other, "b.txt", "feat: add b")
		git("push", "-q", cwd=self.other)
		commit(self.install, "local.txt", "my own change")
		self.assertIsNone(find_update(self.install))

	def test_a_failed_pull_says_why_and_changes_nothing(self):
		"""A file changed by hand that the pull would overwrite."""
		commit(self.other, "a.txt", "second")
		git("push", "-q", cwd=self.other)
		(self.install / "a.txt").write_text("edited by hand", encoding="utf-8")
		ok, why = apply_update(self.install)
		self.assertFalse(ok)
		self.assertTrue(why)
		self.assertEqual((self.install / "a.txt").read_text(encoding="utf-8"), "edited by hand")

	def test_no_git_no_remote_or_turned_off_gives_none(self):
		"""A folder that is no repository, a repository with no upstream, PAL42_NO_UPDATE."""
		self.assertIsNone(find_update(Path(self.tmp.name)))
		alone = Path(self.tmp.name) / "alone"
		git("init", "-q", str(alone), cwd=self.tmp.name)
		self.assertIsNone(find_update(alone))
		commit(self.other, "b.txt", "feat: add b")
		git("push", "-q", cwd=self.other)
		with mock.patch.dict(os.environ, {"PAL42_NO_UPDATE": "1"}):
			self.assertIsNone(find_update(self.install))

	def test_offline_the_remote_is_asked_once(self):
		"""With no network, one fetch fails and the check gives up: no second wait."""
		git("remote", "set-url", "origin", str(Path(self.tmp.name) / "unreachable.git"), cwd=self.install)
		commands = []
		run = update._run

		def counted(root, *args, **options):
			commands.append(args[0])
			return run(root, *args, **options)
		with mock.patch.object(update, "_run", counted):
			self.assertIsNone(find_update(self.install))
			self.assertEqual(commands.count("fetch"), 1)
			ok, why = apply_update(self.install)
			self.assertEqual(commands.count("fetch"), 2)
		self.assertFalse(ok)
		self.assertTrue(why)

	def test_a_commit_message_git_prints_not_in_utf8_is_shown_all_the_same(self):
		"""A git set to print its log in Latin-1: the bytes are decoded with replacements."""
		commit(self.other, "b.txt", "café")
		git("push", "-q", cwd=self.other)
		git("config", "i18n.logOutputEncoding", "latin1", cwd=self.install)
		self.assertEqual(find_update(self.install), Update(1, ("caf\ufffd",)))

	def test_a_failure_that_names_a_file_not_in_utf8_says_why(self):
		"""The error of git lists the file changed by hand with the bytes of its name."""
		name = os.fsdecode(b"caf\xe9.txt")
		try:
			commit(self.other, name, "first")
		except (OSError, subprocess.CalledProcessError):
			self.skipTest("this file system refuses a name that is not UTF-8")
		git("push", "-q", cwd=self.other)
		git("pull", "-q", cwd=self.install)
		commit(self.other, name, "second")
		git("push", "-q", cwd=self.other)
		(self.install / name).write_text("edited by hand", encoding="utf-8")
		ok, why = apply_update(self.install)
		self.assertFalse(ok)
		self.assertIn("caf\ufffd.txt", why)

@unittest.skipUnless(shutil.which("git"), "git is not installed")
class TestStable(Repositories):
	"""Once the branch stable exists, the installs follow it: main reaches them after a green CI."""

	def test_a_clone_on_main_goes_over_to_stable(self):
		"""Only the promoted commits are offered; the install then follows origin/stable."""
		self.push("b.txt", "feat: add b")
		self.push("c.txt", "fix: repair c")
		self.promote()
		self.push("d.txt", "feat: not promoted yet")
		self.assertEqual(find_update(self.install), Update(2, ("fix: repair c", "feat: add b")))
		ok, why = apply_update(self.install)
		self.assertTrue(ok, why)
		self.assertEqual(branch(self.install), "stable")
		self.assertEqual(output("rev-parse", "--abbrev-ref", "@{u}", cwd=self.install), "origin/stable")
		self.assertTrue((self.install / "c.txt").is_file())
		self.assertFalse((self.install / "d.txt").exists())
		self.assertIsNone(find_update(self.install))
		self.promote()
		self.assertEqual(find_update(self.install), Update(1, ("feat: not promoted yet",)))
		ok, why = apply_update(self.install)
		self.assertTrue(ok, why)
		self.assertTrue((self.install / "d.txt").is_file())

	def test_main_ahead_of_stable_is_not_offered_until_stable_catches_up(self):
		"""The install has a commit of main that stable has not: nothing, never back."""
		self.promote()
		self.push("b.txt", "feat: add b")
		git("pull", "-q", cwd=self.install)
		self.push("c.txt", "fix: repair c")
		self.assertIsNone(find_update(self.install))
		before = head(self.install)
		ok, why = apply_update(self.install)
		self.assertFalse(ok)
		self.assertTrue(why)
		self.assertEqual((branch(self.install), head(self.install)), ("main", before))
		self.promote()
		self.assertEqual(find_update(self.install), Update(1, ("fix: repair c",)))

	def test_an_install_on_stable_already_does_not_see_main(self):
		self.promote()
		root = Path(self.tmp.name)
		on_stable = root / "on_stable"
		git("clone", "-q", "-b", "stable", str(self.remote), str(on_stable), cwd=root)
		self.push("b.txt", "feat: add b")
		self.assertIsNone(find_update(on_stable))
		self.promote()
		self.assertEqual(find_update(on_stable), Update(1, ("feat: add b",)))
		ok, why = apply_update(on_stable)
		self.assertTrue(ok, why)
		self.assertEqual((branch(on_stable), head(on_stable)), ("stable", head(self.other)))

	def test_a_single_branch_clone_fetches_stable_too(self):
		"""git clone --single-branch fetches only main: stable is fetched by its name."""
		root = Path(self.tmp.name)
		single = root / "single"
		git("clone", "-q", "--single-branch", "-b", "main", str(self.remote), str(single), cwd=root)
		self.push("b.txt", "feat: add b")
		self.promote()
		self.push("c.txt", "feat: not promoted yet")
		self.assertEqual(find_update(single), Update(1, ("feat: add b",)))
		ok, why = apply_update(single)
		self.assertTrue(ok, why)
		self.assertEqual(branch(single), "stable")
		self.assertEqual(output("rev-parse", "--abbrev-ref", "@{u}", cwd=single), "origin/stable")
		# A plain git pull works there too, now that the clone fetches stable.
		self.promote()
		git("pull", "-q", "--ff-only", cwd=single)
		self.assertTrue((single / "c.txt").is_file())

	def test_a_file_changed_by_hand_stops_the_move_and_changes_nothing(self):
		commit(self.other, "a.txt", "second")
		git("push", "-q", cwd=self.other)
		self.promote()
		(self.install / "a.txt").write_text("edited by hand", encoding="utf-8")
		before = head(self.install)
		ok, why = apply_update(self.install)
		self.assertFalse(ok)
		self.assertTrue(why)
		self.assertEqual((branch(self.install), head(self.install)), ("main", before))
		self.assertEqual((self.install / "a.txt").read_text(encoding="utf-8"), "edited by hand")
		with self.assertRaises(subprocess.CalledProcessError):
			output("rev-parse", "--verify", "--quiet", "refs/heads/stable", cwd=self.install)

	def test_a_local_branch_stable_with_commits_of_its_own_is_kept(self):
		self.push("b.txt", "feat: add b")
		self.promote()
		git("checkout", "-q", "-b", "stable", cwd=self.install)
		commit(self.install, "mine.txt", "my own change")
		mine = head(self.install)
		git("checkout", "-q", "main", cwd=self.install)
		ok, why = apply_update(self.install)
		self.assertFalse(ok)
		self.assertTrue(why)
		self.assertEqual(branch(self.install), "main")
		self.assertEqual(output("rev-parse", "refs/heads/stable", cwd=self.install), mine)

class TestUpdateCheck(unittest.TestCase):
	"""The check runs in a thread, while the student logs in."""

	def test_the_result_once_the_thread_is_done(self):
		check = UpdateCheck(lambda: Update(1, ("feat: x",)))
		check.start()
		self.assertEqual(check.result(wait=5), Update(1, ("feat: x",)))

	def test_a_check_that_takes_too_long_gives_none(self):
		import threading
		release = threading.Event()
		check = UpdateCheck(lambda: release.wait(5) and Update(1, ()))
		check.start()
		self.assertIsNone(check.result(wait=0.05))
		release.set()
