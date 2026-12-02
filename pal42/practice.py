"""Practice: subjects of one theme, one after the other, with no exam around.

Like the rest of the core, this module never prints: the terminal front-end
is in pal42/cli/practice.py.
"""

from pal42.variant import draw

def draw_practice(exercises, rng, seen):
	"""Return a variant of one of `exercises`, a subject not given yet if any is left.

	seen holds the ids of the variants given so far (exo#seed), of any theme.
	A subject is an exercise with the values drawn for it: two seeds often
	draw the same ones (a theme of 2 or 3 subjects has few combinations), so
	a variant whose subject was given is drawn again. Once every subject of
	the theme was given, any variant whose id is not in seen will do: the
	subjects come back, and the draw always ends.
	The exercise is drawn first, then a seed.
	"""
	by_name = {exo.name: exo for exo in exercises}
	given = set()
	for variant_id in seen:
		name, _, seed = variant_id.rpartition("#")
		if name in by_name:
			given.add(_subject(draw(by_name[name], int(seed))))
	# Every subject given is one of these combinations: some are left when there are more.
	left = sum(len(exo.combinations()) for exo in exercises) > len(given)
	while True:
		exo = rng.choice(exercises)
		variant = draw(exo, rng.randrange(2**31))
		if variant.id not in seen and not (left and _subject(variant) in given):
			return variant

def _subject(variant):
	"""The subject `variant` gives: its exercise and the values drawn for it."""
	return (variant.exercise.name, tuple(sorted(variant.params.items())))
