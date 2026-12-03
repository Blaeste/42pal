"""Tests of pal42.checks: the checks made on a compiled program.

Run all the tests from the project root with: python3 -m unittest -v
"""

import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pal42.checks import MemoryUnchecked, defines_main, memory_report, used_functions
from pal42.model import TestCase
from pal42.runners.c import CRunner
from tests.test_runner_c import fake_tool

# printf with two values: gcc keeps it a printf (one "%s\n" would become a puts).
USES_FOUR = r"""#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>

int	main(int ac, char **av)
{
	char	*s;

	s = malloc(4);
	printf("%d %s\n", ac, av[0]);
	write(1, "x", 1);
	free(s);
	return (0);
}
"""

class TestUsedFunctions(unittest.TestCase):
	"""used_functions(program): the library functions a program calls."""

	def setUp(self):
		self.tmp = tempfile.TemporaryDirectory()
		self.work = Path(self.tmp.name)

	def tearDown(self):
		self.tmp.cleanup()

	def build(self, code):
		"""Compile `code` and return the program."""
		source = self.work / "prog.c"
		source.write_text(code, encoding="utf-8")
		result = CRunner().compile([source], self.work, "prog")
		self.assertTrue(result.ok, result.output)
		return result.binary

	def test_lists_the_library_functions_without_the_c_runtime(self):
		"""malloc, printf, write, free; not __libc_start_main and the like."""
		self.assertEqual(used_functions(self.build(USES_FOUR)), {"free", "malloc", "printf", "write"})

	def test_a_byte_that_is_not_utf8_from_nm_is_no_crash(self):
		nm = fake_tool(self.tmp.name, "nm_42pal",
			r'[ "$1" = -u ] && printf "                 U caf\351\n                 U write\n"; exit 0')
		self.assertEqual(used_functions(self.build(USES_FOUR), nm=str(nm)), {"caf\ufffd", "write"})

	def test_without_nm_nothing_is_refused_and_nothing_crashes(self):
		"""nm missing on a machine: the check is skipped, no function listed."""
		self.assertEqual(used_functions(self.build(USES_FOUR), nm="no_such_nm_42pal"), set())

class TestStudentObjects(unittest.TestCase):
	"""The checks on the student's objects (.o), without any test main."""

	def setUp(self):
		self.tmp = tempfile.TemporaryDirectory()
		self.work = Path(self.tmp.name)

	def tearDown(self):
		self.tmp.cleanup()

	def objects(self, files):
		"""Compile {name: code} and return the objects of these files."""
		sources = []
		for name, code in files.items():
			(self.work / name).write_text(code, encoding="utf-8")
			sources.append(self.work / name)
		result = CRunner().compile(sources, self.work, "prog")
		self.assertTrue(result.ok, result.output)
		return result.objects

	def test_a_function_of_another_student_file_is_not_counted(self):
		"""ft_putchar is in a.c and called in b.c: only write comes from outside."""
		objects = self.objects({
			"a.c": "#include <unistd.h>\n\nvoid\tft_putchar(char c)\n{\n\twrite(1, &c, 1);\n}\n",
			"b.c": "void\tft_putchar(char c);\n\nint\tmain(void)\n{\n\tft_putchar('x');\n\treturn (0);\n}\n",
		})
		self.assertEqual(used_functions(*objects), {"write"})

	def test_defines_main_tells_whether_the_student_wrote_a_main(self):
		"""A function exercise must not have a main in the rendu."""
		with_main = self.objects({"m.c": "int\tmain(void)\n{\n\treturn (0);\n}\n"})
		self.assertTrue(defines_main(*with_main))
		function = self.work / "f.c"
		function.write_text("int\tf(void)\n{\n\treturn (1);\n}\n", encoding="utf-8")
		compiled = CRunner().compile([function], self.work, "f",
			extra=[self.work / "m.c"])
		self.assertFalse(defines_main(*compiled.objects))

LEAK = "#include <stdlib.h>\n\nint\tmain(void)\n{\n\tchar\t*s;\n\n\ts = malloc(10);\n\ts[0] = 0;\n\treturn (0);\n}\n"
NO_LEAK = LEAK.replace("\treturn (0);", "\tfree(s);\n\treturn (0);")
# Killed by a signal under valgrind: with no memory error, or by the one valgrind saw.
DIVIDES_BY_ZERO = "int\tmain(int ac, char **av)\n{\n\t(void)av;\n\treturn (10 / (ac - 1));\n}\n"
# n < 0 never comes: the stack overflows first (and the compiler sees an end, no -Winfinite-recursion).
ENDLESS_RECURSION = ("int\tf(int n)\n{\n\tvolatile char\tb[1000];\n\n\tif (n < 0)\n\t\treturn (0);\n\tb[0] = n;\n\treturn (f(n + 1) + b[0]);\n}\n\n"
	"int\tmain(void)\n{\n\treturn (f(0));\n}\n")
READS_NULL = "int\tmain(void)\n{\n\treturn (*(volatile int *)0);\n}\n"
# A pointer to the middle of the block: "possibly lost", which valgrind shows with its stack but is no error here.
POSSIBLY_LOST = "#include <stdlib.h>\n\nchar\t*g_p;\n\nint\tmain(void)\n{\n\tg_p = malloc(10);\n\tg_p += 5;\n\treturn (0);\n}\n"

@unittest.skipUnless(shutil.which("valgrind"), "valgrind is not installed")
class TestMemoryReport(unittest.TestCase):
	"""memory_report(program, test): what valgrind says about memory."""

	def setUp(self):
		self.tmp = tempfile.TemporaryDirectory()
		self.work = Path(self.tmp.name)

	def tearDown(self):
		self.tmp.cleanup()

	def build(self, code):
		(self.work / "prog.c").write_text(code, encoding="utf-8")
		result = CRunner().compile([self.work / "prog.c"], self.work, "prog")
		self.assertTrue(result.ok, result.output)
		return result.binary

	def test_clean_program_gives_an_empty_report(self):
		"""Every malloc has its free: nothing to report."""
		self.assertEqual(memory_report(self.build(NO_LEAK), TestCase()), "")

	def test_leak_gives_valgrind_report_without_its_prefixes(self):
		"""A malloc without free: "definitely lost", without the ==pid== marks."""
		report = memory_report(self.build(LEAK), TestCase())
		self.assertIn("10 bytes in 1 blocks are definitely lost", report)
		self.assertNotIn("==", report)
		# The line of the malloc, thanks to -g: main (prog.c:7).
		self.assertIn("main (prog.c:7)", report)

	def test_a_clean_program_that_returns_42_is_clean(self):
		"""42 is also the code valgrind gives for an error: with nothing in its report, it is the program's."""
		self.assertEqual(memory_report(self.build(NO_LEAK.replace("return (0);", "return (42);")), TestCase()), "")

	def test_a_program_killed_without_memory_error_is_unchecked(self):
		"""valgrind only says how it died (SIGFPE): neither clean nor a leak, leaks are known at the end."""
		self.assertEqual(memory_report(self.build(DIVIDES_BY_ZERO), TestCase()),
			MemoryUnchecked(timed_out=False, signal="SIGFPE", timeout=30.0))

	def test_the_stack_overflow_valgrind_tells_is_no_memory_error(self):
		"""valgrind tells of the stack overflow with no stack of its own: how it died, not an error found."""
		self.assertEqual(memory_report(self.build(ENDLESS_RECURSION), TestCase()),
			MemoryUnchecked(timed_out=False, signal="SIGSEGV", timeout=30.0))

	def test_a_block_possibly_lost_is_shown_by_valgrind_but_no_leak(self):
		"""Only definite and indirect leaks are errors: valgrind's exit code says whether it found one."""
		self.assertEqual(memory_report(self.build(POSSIBLY_LOST), TestCase()), "")

	def test_a_program_that_exits_with_1_is_clean(self):
		"""1 is also the code of a valgrind that fails: the log, not the code, tells them apart."""
		self.assertEqual(memory_report(self.build(NO_LEAK.replace("return (0);", "return (1);")), TestCase()), "")

	def test_a_valgrind_that_cannot_start_is_unchecked_not_clean(self):
		"""Its tool missing: valgrind says so on its stderr and writes no log, the program never runs."""
		with mock.patch.dict(os.environ, {"VALGRIND_LIB": str(self.work / "nothing")}):
			self.assertEqual(memory_report(self.build(LEAK), TestCase()),
				MemoryUnchecked(timed_out=False, signal=None, timeout=30.0, exit_code=1))

	def test_the_memory_error_valgrind_saw_before_the_end_is_reported(self):
		"""The invalid read that killed the program is a memory error, found for sure."""
		report = memory_report(self.build(READS_NULL), TestCase())
		self.assertIn("Invalid read of size 4", report)
		self.assertIn("main (prog.c:3)", report)
		self.assertNotIn("==", report)

def fake_valgrind(folder, log, then):
	"""A valgrind that writes `log` in the file of its --log-file, then runs the shell commands `then`."""
	return fake_tool(folder, "valgrind_42pal",
		'for arg in "$@"; do case "$arg" in --log-file=*) log="${arg#--log-file=}";; esac; done\n'
		f"printf '%b' '{log}' > \"$log\"\n{then}")

def accepts_dwarf_5():
	"""True when clang is here and compiles with -gdwarf-5."""
	if not shutil.which("clang"):
		return False
	with tempfile.TemporaryDirectory() as tmp:
		(Path(tmp) / "x.c").write_text("int\tmain(void)\n{\n\treturn (0);\n}\n", encoding="utf-8")
		return CRunner(("clang", "-gdwarf-5")).compile([Path(tmp) / "x.c"], tmp, "x").ok

@unittest.skipUnless(shutil.which("valgrind") and accepts_dwarf_5(), "valgrind, or clang with -gdwarf-5, is missing")
class TestDwarf5(unittest.TestCase):
	"""valgrind 3.18 cannot read all of DWARF 5, the default of clang 14: it says so in its log, even with -q."""

	def setUp(self):
		self.tmp = tempfile.TemporaryDirectory()
		self.work = Path(self.tmp.name)

	def tearDown(self):
		self.tmp.cleanup()

	def build(self, code):
		(self.work / "prog.c").write_text(code, encoding="utf-8")
		result = CRunner(("clang", "-Wall", "-Wextra", "-Werror", "-gdwarf-5")).compile([self.work / "prog.c"],
			self.work, "prog")
		self.assertTrue(result.ok, result.output)
		return result.binary

	def test_a_leak_is_still_a_leak(self):
		report = memory_report(self.build(LEAK), TestCase())
		self.assertIn("10 bytes in 1 blocks are definitely lost", report)
		self.assertIn("main (prog.c:7)", report)
		self.assertNotIn("dwarf", report.lower())

	def test_a_clean_program_is_clean_with_no_warning(self):
		self.assertEqual(memory_report(self.build(NO_LEAK), TestCase()), "")

class TestUnfinishedMemoryCheck(unittest.TestCase):
	"""valgrind stopped by the timeout: what it had found so far (a fake valgrind)."""

	def setUp(self):
		self.tmp = tempfile.TemporaryDirectory()
		self.program = Path(self.tmp.name) / "prog"

	def tearDown(self):
		self.tmp.cleanup()

	def test_a_timeout_without_memory_error_is_unchecked(self):
		"""A program too slow under valgrind may be right: neither clean nor a leak."""
		valgrind = fake_valgrind(self.tmp.name, "", "sleep 10")
		self.assertEqual(memory_report(self.program, TestCase(), timeout=0.5, valgrind=str(valgrind)),
			MemoryUnchecked(timed_out=True, signal=None, timeout=0.5))

	def test_the_memory_errors_found_before_a_timeout_are_reported(self):
		"""An invalid write already in the log is a memory error, found for sure."""
		valgrind = fake_valgrind(self.tmp.name,
			"==7== Invalid write of size 1\\n==7==    at 0x401136: main (prog.c:5)\\n", "sleep 10")
		self.assertEqual(memory_report(self.program, TestCase(), timeout=0.5, valgrind=str(valgrind)),
			"Invalid write of size 1\n   at 0x401136: main (prog.c:5)\n")

	def test_a_valgrind_that_fails_by_itself_is_unchecked(self):
		"""Out of memory: its own figures, its own stack (==pid==, at 0x...: ???), then "cannot continue" and 1."""
		valgrind = fake_valgrind(self.tmp.name,
			"--7-- core    :     8,388,608/    8,388,608 max/curr mmapped\\nhost stacktrace:\\n"
			"==7==    at 0x5804284A: ??? (in /usr/libexec/valgrind/memcheck-amd64-linux)\\n"
			"==7==     Valgrind\\047s memory management: out of memory:\\n==7==     Valgrind cannot continue.  Sorry.\\n",
			"exit 1")
		self.assertEqual(memory_report(self.program, TestCase(), valgrind=str(valgrind)),
			MemoryUnchecked(timed_out=False, signal=None, timeout=30.0, exit_code=1))

	def test_a_leak_is_reported_whatever_valgrind_says_of_itself(self):
		"""It cannot read some debug information (DWARF 5): its own lines, not the program's, left out of the report."""
		valgrind = fake_valgrind(self.tmp.name,
			"### unhandled dwarf2 abbrev form code 0x25\\n--7-- WARNING: Serious error when reading debug info\\n"
			"==7== 10 bytes in 1 blocks are definitely lost in loss record 1 of 1\\n"
			"==7==    at 0x4848899: malloc (in /usr/libexec/valgrind/vgpreload_memcheck-amd64-linux.so)\\n==7== \\n",
			"exit 42")
		self.assertEqual(memory_report(self.program, TestCase(), valgrind=str(valgrind)),
			"10 bytes in 1 blocks are definitely lost in loss record 1 of 1\n"
			"   at 0x4848899: malloc (in /usr/libexec/valgrind/vgpreload_memcheck-amd64-linux.so)\n")

	def test_a_warning_without_a_stack_is_no_leak(self):
		"""The program gives 42, and valgrind wrote a warning: no error comes without its stack."""
		valgrind = fake_valgrind(self.tmp.name,
			"==7== Warning: set address range perms: large range [0x1, 0x2) (defined)\\n", "exit 42")
		self.assertEqual(memory_report(self.program, TestCase(), valgrind=str(valgrind)), "")

class TestWithoutValgrind(unittest.TestCase):
	"""A machine without valgrind."""

	def test_without_valgrind_the_report_is_none(self):
		"""None means "could not check", which is not the same as "clean"."""
		with tempfile.TemporaryDirectory() as tmp:
			(Path(tmp) / "prog.c").write_text(LEAK, encoding="utf-8")
			program = CRunner().compile([Path(tmp) / "prog.c"], tmp, "prog").binary
			self.assertIsNone(memory_report(program, TestCase(), valgrind="no_such_valgrind"))
