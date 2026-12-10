"""The full screen (pal42/cli/tui.py) uses only what the shells make public.

The two front ends share the shells (pal42/cli/shell.py, pal42/cli/practice.py)
and, through them, the core (pal42/exam_session.py, pal42/practice.py). The
full screen reads the exam through shell.session and the public methods of
the shells: never a name starting with _, which a shell may change at will.

Run all the tests from the project root with: python3 -m unittest -v
"""

import ast
import unittest
from pathlib import Path

TUI = Path(__file__).resolve().parent.parent / "pal42" / "cli" / "tui.py"

# The names a shell goes by in tui.py: shell, self.shell, app.shell... and practice.
SHELL_NAMES = {"shell", "practice"}

def is_private(name):
	"""_name is private; __dunder__ is Python's, not the shell's."""
	return name.startswith("_") and not name.startswith("__")

def private_shell_names(source):
	"""The private names of a shell that `source` uses: [(line, code)], [] when there is none.

	A private name read or called on a shell, and, in a class of `source`
	whose name holds "Shell" (a shell of the full screen), a private name
	of self or a private method it defines (one that replaces the shell's).
	"""
	tree = ast.parse(source)
	found = []
	for node in ast.walk(tree):
		if isinstance(node, ast.Attribute) and is_private(node.attr):
			receiver = node.value
			name = receiver.attr if isinstance(receiver, ast.Attribute) else getattr(receiver, "id", None)
			if name in SHELL_NAMES:
				found.append((node.lineno, ast.unparse(node)))
	for cls in ast.walk(tree):
		if not (isinstance(cls, ast.ClassDef) and "Shell" in cls.name):
			continue
		for node in ast.walk(cls):
			if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and is_private(node.name):
				found.append((node.lineno, f"def {node.name}"))
			elif (isinstance(node, ast.Attribute) and is_private(node.attr)
					and isinstance(node.value, ast.Name) and node.value.id == "self"):
				found.append((node.lineno, ast.unparse(node)))
	return sorted(found)

class TestTuiCalls(unittest.TestCase):
	"""No private name of a shell in tui.py."""

	def test_the_full_screen_uses_no_private_name_of_a_shell(self):
		self.assertEqual(private_shell_names(TUI.read_text(encoding="utf-8")), [])

	def test_a_private_name_of_a_shell_is_found(self):
		"""The check itself: each way a private name could come back is seen."""
		source = (
			"left = shell._time_left()\n"
			"themes = self.shell._catalog()\n"
			"practice._grade_and_show = None\n"
			"class ScreenShellMixin:\n"
			"\tdef _status(self, text):\n"
			"\t\treturn self._spinner\n"
		)
		self.assertEqual(private_shell_names(source), [
			(1, "shell._time_left"), (2, "self.shell._catalog"), (3, "practice._grade_and_show"),
			(5, "def _status"), (6, "self._spinner"),
		])

	def test_public_names_and_others_private_names_are_not_counted(self):
		"""shell.session, a dunder, textual's own private names: not a shell's private name."""
		source = (
			"left = shell.session.time_left()\n"
			"kind = shell.__class__\n"
			"self.app._handle_exception(error)\n"
			"class SessionScreen:\n"
			"\tdef _on_mount(self):\n"
			"\t\tself._held = True\n"
		)
		self.assertEqual(private_shell_names(source), [])
