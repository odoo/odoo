---
name: odoo-js-tests
description: >-
  Test an Odoo change: a red/green run of committed changes (the tests of the
  addons it touches must fail without its production code and pass with it),
  and Odoo's JavaScript unit tests (Hoot, the `*.test.js` files under an addon's
  static/tests/) run through odoo-bin a whole addon at a time, split across
  parallel browser windows. Use when verifying a fix or feature, checking the
  tests of a change under review, or running, re-running or checking JS unit
  tests of any addon (community or enterprise), on any supported version.
---

# Testing Odoo changes

JS unit tests run in a headless Chrome page opened by the `WebSuite` Python test
(`addons/web/tests/test_js.py`), in one `odoo-bin` invocation that also handles the
login, the asset bundle and the pass/fail report. A `windows=<n>` option in the test tag
splits the test files between `n` browser windows, each claiming the next file from a
shared pool: whole addons, even `@web` or `@html_editor`, then run in well under
2 minutes. **Always run them multi-window**, even for a single file. Scripts referenced
below live next to this file.

## Worktrees and database

Tests always run from git worktrees of your own, never from the checkout the user works
in: preparing a run leaves uncommitted changes in the framework that must not end up in
their work. Use the ones you already work in, or set them up holding the changes under
test (an enterprise one too when enterprise addons are involved). Likewise, use a
database dedicated to the run, and an HTTP port other than the one of the user's server.

## Verify a change: red/green

A change is tested by its tests failing without it (RED) and passing with it (GREEN), in
this order: commit the change, prepare the worktree (`windows/apply.sh`, below), run RED
then GREEN, revert the preparation. Never commit while it is applied.

- **Changes**: each worktree's commits ahead of `<remote>/<base branch>`, fetched fresh
  from its odoo/odoo or odoo/enterprise remote.
- **Tests**: those of the addons the changes touch (`base` for the framework). Only their
  Hoot suites when every changed file is under `static/`, else all their tests but tours
  (`/<addon>,-/<addon>.<method>` for each method calling `start_tour`) plus their Hoot
  suites: `/<addon>:WebSuite[windows=<n>]` from saas-19.1, else
  `/web:WebSuite.test_unit_desktop[windows=<n>,@<addon>]`.
- **RED**, unless every commit is `[REF]`: revert the production changes of the non-`[REF]`
  commits, newest first: `git diff <sha>^ <sha> -- ':!**/tests/**' | git apply -R`
  (`odoo/tests/` counts as tests there: revert it by hand if the change is in it). If a
  revert does not apply, revert the whole range at once (`git diff <remote>/<base> HEAD`)
  and report it. Run the tests, restore the reverted files (`git checkout HEAD --
  <files>`), and run `apply.sh` again if they included files it changes.
- **GREEN**: the same tests on the committed change.

Run each on a freshly dropped database (`dropdb --if-exists --force <db>`) and under
`timeout <seconds>`. Python tests can take long (hours for big addons): run them in the
background. Grep the logs as described below, plus `ERROR`/`CRITICAL` records and
`skipped` tests.

Reading the results:
- tests added or changed by non-`[REF]` commits must fail in RED (else they don't test the
  change) and pass in GREEN; a RED crash may be unrelated (e.g. a symbol only the change
  adds);
- any other GREEN failure is a regression, or pre-existing: check on the base if unsure;
- a skipped RED, a timed out run and changed files outside addons are worth reporting.

## Run JS tests by hand

Prepare the community worktree:

```
windows/apply.sh <community worktree>
```

It removes the suite's 15s per-test timeout, meant for CI machines experiencing heavier
load. Before saas-20.2, it also backports the multi-window runner from `windows/patches/`.
Then run:

```
<python> <community worktree>/odoo-bin -c <odoo.conf> \
  --addons-path <community worktree>/addons[,<enterprise worktree>] \
  -d <dedicated database> -i <addon> --stop-after-init --http-port <free port> \
  --test-tags "/web:WebSuite.test_unit_desktop[windows=<n>,@<addon>]" --logfile <log file>
```

- **Test whole addons**: `@<addon>` runs every test of that addon, `@<addon1>,@<addon2>`
  several of them. Don't try to pick the tests a change affects: a run is cheap enough to
  cover the addons it touches, and those depending on it when the change is in a shared
  piece (`@web` for the web client's core).
- **`windows=<n>`**: as many as the machine handles, without taking all of its cores: the
  server and the browser need some too.
- **Modules**: with `-i`/`-u`, only the tests of the modules installed or updated in the
  run are run, and `WebSuite` lives in `web`. On a fresh database, `-i <addon>` installs
  `web` too. To re-run on a database already holding the addons, pass neither `-i` nor
  `-u` (`-u web` works too, but upgrades every module depending on it). Any other
  combination, such as `-u <addon>`, runs nothing: `WARNING ... 0 failed, 0 error(s) of
  0 tests`.
- `MobileWebSuite.test_unit_mobile` runs the same tests with the mobile preset.

Grep the log rather than reading it:
- `odoo.tests.result: <n> failed, <n> error(s) of <n> tests` counts Python tests: the
  suite is a single one;
- each window logs `[HOOT] Passed <n> tests` or `[HOOT] Failed <n> tests`: their sum is
  the number of tests run, to check against what the filters should select (a window
  may get no file);
- a failure is an `ERROR` line holding `[HOOT] Test "<full name>" failed`, and the
  window then logs a `Failed tests link` to re-run the failures in a browser;
- browser console lines name their window (`window0`, `window1`, ...).

Filters are hashed against exact suite/test full names, comma-separated, `-` to exclude:
`@<addon>/<path from static/tests/ without .test.js>` for a file,
`@<addon>/<file path>[/<suite>...]/<test name>` for a test: copy it from a
`[HOOT] Test "..."` log line, escaping `[`, `]` and `\` with `\`. A name matching nothing,
or an addon not installed, is dropped with a `Test runner did not find job with ID`
warning, and the run falls back to every test of the bundle: check for it. Narrow down
to re-run a failure only, then widen back to the addon once it passes.

A test failing only in multi-window runs likely depends on a test file run before it in
the same window: the files run in each window change from one run to the next.

Once done, discard the changes made by `apply.sh` (every uncommitted change in the files
it touches):

```
windows/apply.sh --revert <community worktree>
```
