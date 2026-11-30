---
name: odoo-runbot
description: >-
  Read-only JSON API of Odoo's runbot (CI): bundles, batches, builds, commit
  statuses, build logs and known errors. Use when checking why a PR or branch
  is red on runbot, reading a runbot.odoo.com link, reading a build's failing
  logs, finding the test tag to rerun a failed test locally, or investigating
  a runbot error (when it appeared, is it random, what broke it).
---

# Runbot API

`https://runbot.odoo.com/runbot/api` documents the routes, their parameters
and the keys they return, in plain text. Fetch it before the first query:
`curl -s https://runbot.odoo.com/runbot/api`.

Query the routes with anonymous `curl -s ... | jq`. Projects restricted to
some groups need a login, so anonymous results leave out their errors. Tell
the user when one seems to be missing.

## From a runbot link

Do not read the HTML page of a link. It is large and made for a person, and
`robots.txt` disallows the site, so a fetch tool refuses it. Read the same
record with `curl` through the API. For most pages, insert `/api` after
`/runbot`:

- `/runbot/bundle/<slug>` → `/runbot/api/bundle/<slug>`
- `/runbot/batch/<id>` → `/runbot/api/batch/<id>`
- `/runbot/build/<id>` → `/runbot/api/build/<id>`
- `/runbot/batch/<id>/build/<id>` → `/runbot/api/build/<id>`, without the
  batch
- a link that ends with `/error/<id>` → `/runbot/api/error/<id>`

For a link with both a batch and a build, read the build, its parent
(`parent_id`) and its children. Read the batch only when you need more
context.

## Limits, states and extra keys

- A route takes 50 ids at most, and the `limit` of the errors route is 50 at
  most. Past it, the route returns a 400 HTML page that gives the maximum.
- On a bad id or parameter value, the route returns a 500 HTML page with no
  detail. `jq` fails on both pages. Check the request against the
  documentation.
- A `running` build has finished its tests and keeps its instance up, so its
  result is final. A `waiting` build waits for its children.
- The batches of `batch_history` also have `global_state` and `commits`, so
  you can compare batches without fetching each one.
- The error route gives `breaking_pr` and `fixing_pr`, with
  `breaking_pr_url` and `fixing_pr_url`. They are false when runbot does not
  know them.

## Why is this PR or branch red

1. `bundle?pr=odoo:<number>` (or `bundle/<branch name>`) gives `last_batch.id`.
   A false `last_batch` means the bundle has no batch to read. While its
   `global_state` is false (no build yet), `pending`, `testing` or
   `waiting`, more failures can still come. Say so when you report.
2. `batch/<id>?depth=0` gives the slots. Without `depth=0` a batch is over
   100 KB. Keep the slots that are not ok:

   ```sh
   curl -s 'https://runbot.odoo.com/runbot/api/batch/<id>?depth=0' | jq '
     [.[0].slots[] | {trigger: .trigger.name, id: (.build.id? // null),
                      result: (.build.global_result? // null)}
      | select(.result != "ok")]'
   ```

   A null `id` means the slot has no build, so nothing failed there.
3. Fetch the failing builds in one call and keep the builds that failed on
   their own:

   ```sh
   curl -s 'https://runbot.odoo.com/runbot/api/build/<ids>?depth=2' | jq '
     [.. | objects | select(has("local_result"))
      | select(.local_result != "ok"
               or (.global_result != "ok" and (.children | length) == 0))
      | {id, result: .local_result, logs: [.logs[] | {level, canonical_tag,
           known_error, message: .message[0:300]}]}]'
   ```

   A build in the result with an ok `result` has failing children past the
   depth. Fetch it by id.
4. For each log line of these builds:
   - `canonical_tag` is the test tag of the test that logged it. Pass it to
     `--test-tags` to run that test alone locally.
   - A `known_error` whose `active` is true means runbot already knows the
     failure, so the change likely did not cause it. When `active` is
     false, that error was fixed and the line can be another failure with
     the same text. Treat it as not known.
   - Some lines only count or repeat the failures: the test counts
     (`1 failed, 0 error(s) of 1489 tests`,
     `Module test_lint: 1 failures, 0 errors of 25 tests`),
     `At least one test failed when loading the modules.`, and the lines of
     type `runbot` that start with `Error found in logs:`,
     `Traceback found in logs:` or `Warning found in logs:`. The other
     lines of the build explain them, or the text log in `log_files` when
     there is no other line.
   - A line without `canonical_tag` can still be a failure. Style, policy
     and upgrade checks do not come from a test.
5. For a failure that runbot does not know, check the base branch. The
   `base_reference_batch_id` of the batch is the batch of the base branch
   that runbot matched to the merge base of the branch (false when it found
   none). Run step 2 on it and look at the same trigger:
   - It fails there with the same line: the change did not cause it.
   - It is ok there: the change caused it.
   - It has no build there: the base proves nothing. Judge on the line.
6. A trigger can fail for a reason that is not in the code, such as a pull
   request still in draft. The `purpose` of its trigger in the slot says
   what it checks.

You are done when you have classified every failure of every `ko`/`warn`
build from step 3 as a known error, as already failing on the base, as
caused by the change, or as not about the code.

## What broke it

1. `error/<id>` gives `breaking_pr`. When it is not false, it is the answer.
2. Otherwise, for each version the error was seen in, compare the commits
   of `previous_batch_id` with those of `first_seen_batch_id`. The culprit
   is likely in that range. A random error can first appear long after the
   commit that caused it, so the range proves nothing when `random` is true.
3. An open error with a `fixing_pr` has a pull request meant to fix it. A
   false `next_batch_id` means no batch finished since the error was last
   seen, so it may still happen.
