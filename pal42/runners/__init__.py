"""Runners: compile and run a student's files, one runner per language."""

from pal42.runners.c import CRunner
from pal42.runners.python import PythonRunner

def runner_for(language, command=None, timeout=None):
	"""The runner of `language`, with the compile command of the exam if given.

	command is the "compile" of an exam: the compiler and its flags for C,
	the interpreter for Python. timeout is the real time a test may take, in
	seconds. None gives the runner's own default, for each.
	"""
	runner = PythonRunner if language == "python" else CRunner
	settings = {}
	if command:
		settings["command"] = command
	if timeout is not None:
		settings["timeout"] = timeout
	return runner(**settings)
