# Security Policy

## Supported versions

Only the latest commit of the `stable` branch is supported. That is what
the update of `./42pal` installs: started in a terminal, it fetches the
remote your clone came from while you log in, then offers to move your
clone forward to the latest commit of `stable`, never backwards (see
[pal42/update.py](pal42/update.py)).
If you run an older commit, update first and check that the problem is
still there.

## Report a vulnerability

Report it privately, with GitHub's private vulnerability reporting:
<https://github.com/Blaeste/42pal/security/advisories/new> (the
**Security** tab, then **Report a vulnerability**), never in a public
issue or a pull request.

In scope:

- the update: anything that makes it install something other than the
  commits of `stable` of the remote your clone came from;
- the testers of projects: anything that makes 42pal run a tester other
  than the tag and commit it pins ([pal42/testers.py](pal42/testers.py));
- the passphrase check of the locked menu
  ([pal42/cheat.py](pal42/cheat.py)): opening it without the passphrase,
  or making 42pal run a changed `pal42/cheat.pack`;
- anything 42pal writes, deletes or runs outside the folders it uses (its
  own clone, `~/42pal_exam/`, `~/.42pal/`, its temporary files) and the
  project you ask it to test.

Out of scope: your own programs. 42pal compiles and runs the code you hand
in, and the testers run your projects, on your machine and with your
rights: that is what they are for.

In your report, give:

- what `./42pal --report` prints (nothing personal in it);
- the steps to reproduce the problem;
- what someone could do with it;
- a fix, if you have one.

## Response

42pal is a personal project, maintained in spare time: reports are handled
on a best-effort basis, with no fixed delay. A fix reaches the installs
with the next update of `stable`.
