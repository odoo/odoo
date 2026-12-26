---
name: odoo-git
description: >-
  Odoo's git conventions: commit message format ([TAG] scope: header, a
  why-first body, reference trailers), which branch a change targets, branch
  naming, and pull request hygiene. Use when writing or amending a commit
  message, choosing the branch a fix or feature goes to, or opening or
  updating a pull request on an Odoo repository.
---

# Odoo git conventions

These conventions apply to every commit and pull request on an Odoo repository
(community, enterprise, and their forks). They are house rules, not general git
advice.

## Commit message

A commit message is a header `[TAG] scope: summary`, a blank line, a body that
says **why** the change is made, and reference trailers last, one per line.

```
[FIX] bookshop: keep open orders visible after a book is archived

Steps to reproduce:
- Archive a book that still has open orders
- Open the customer's portal page

Issue: the open orders of that book are gone from the page, so the
customer loses track of what they are still waiting for. They should
stay listed until they are delivered.

This happens because the order list was searched through the book
with the default active filter, so archiving the book filtered its
orders out.

After this commit, the order list searches orders directly, with
active_test disabled on the book relation, so an archived book still shows
its open orders until they are delivered.

task-1234
opw-5678
```

```
[IMP] bookshop, *: bugfix and improvements

Fixed the order list and improved the portal page. Also updated the tests.
```

The second message mixes fixes with improvements, uses a vague noun phrase
for the summary, and says what changed without explaining why.

### Header

- `[TAG]`, a space, the scope, a colon, a space, then the summary. Use the
  module's technical name or the relevant framework or repository subsystem
  (`orm`, `core`, `tools`, `skills`). Several modules:
  `[FIX] bookshop, portal:`. Many modules: the main one then `*`
  (`[REF] bookshop, *:`), or `*` alone for a transversal change; the body
  then lists the modules the `*` stands for.
- The summary completes the sentence "if applied, this commit will ...": an
  imperative verb, no trailing period, about 50 characters.
- The entire header should fit 70ish characters (closer to 80 when the module
  name is long).
- "bugfix", "improvements", "changes" are not summaries.
- Tags:

  | Tag | Use |
  | --- | --- |
  | `[FIX]` | bug fix, in stable or in master |
  | `[IMP]` | incremental improvement, the default in master |
  | `[REF]` | refactoring, a feature heavily rewritten |
  | `[ADD]` | new module |
  | `[REM]` | removed resources: dead code, views, modules |
  | `[MOV]` | files or code moved without content change, so history follows |
  | `[REV]` | revert of an earlier commit |
  | `[PERF]` | performance: speed, memory, query or RPC count |
  | `[CLN]` | cleanup |
  | `[LINT]` | lint pass |
  | `[I18N]` | translation files |
  | `[REL]` | release |
  | `[MERGE]` | merge commit |
  | `[CLA]` | signing the contributor license agreement |

### Body

The diff gives the what. The rest of the message comes from outside it: the
why and who it affects from the task, ticket, or reporter; the reported
scenario from the ticket; benchmark figures from a measurement; the reason
for a revert from the regression it answers. Reading the code tells you what
it can do wrong, never what was reported. Ask the author for what the
message needs and the conversation does not hold: for a fix, the ticket or
issue and the reported scenario; for a feature, the task and who asked for
it. When the answer is not at hand, write from what the code and the tests
show, then tell the author which parts are derived and which are missing,
and offer to amend. A plausible guess presented as the report is worse than
a question; a missing section is a review round trip.

- Why first: the purpose of the change, what was wrong for whom. The diff
  already shows what changed; describe the what only for a technical choice,
  and then say why that choice. "The PO team asked for it" is not a why.
- For a feature or an improvement, describe what it does and for whom.
- For a bug fix, give the steps that reproduce the bug: what to do, what
  happens, what should happen. Lead with the reported case; the test shows
  which cases the fix covers, and the other ones can follow. A fix message
  without the reported steps is not finished.
- In a body of three paragraphs or more, each paragraph opens with the
  words that say its role: the steps ("Steps to reproduce:"), what goes
  wrong ("Issue:", "Before this commit,"), the cause ("This happens
  because"), the fix ("After this commit,"), a side fact ("Note that").
  The tense alone does not tell the reader whether a paragraph describes
  the old code, criticizes it, or describes the fix, so an unmarked body
  gets read again and again. "Before this commit, ... After this
  commit, ..." is a common shape for the why and the outcome.
- For `[PERF]` commits, include a Benchmark section in the commit message.
  Describe the workload and relevant record counts, and report before/after
  measurements with the speedup or reduction for the metric improved.
  Include several dataset sizes when useful to demonstrate scaling. The
  figures come from a run, yours or the author's; ask for them when you
  have none.
- Wrap at about 72 characters. Be complete rather than short: the message is
  the whole change for most readers, and a linked task or ticket is not
  readable outside Odoo. Complete means every part that applies: what is
  wrong and for whom, why it happens, what the change does and the
  constraint that decides this approach (not the options it rules out),
  and the related work it builds on. It never means every fact of the work.
- Leave out what the diff already holds: a list of the edits, a line
  removed on the way, a query-by-query breakdown the test already lists
  (a `[PERF]` keeps its Benchmark). Leave out the alternatives that were
  not chosen, tried or not: the message says what the change does and why.
  Test each sentence: does it help the reader see the problem or the
  need, why, what the change does, why this way, or what it builds on?
  If not, cut it.
- ASCII punctuation only, header included: no em dash, curly quotes or
  ellipsis character. A message is searched for with what a reviewer can type;
  see [Plain ASCII punctuation in comments and messages](../odoo-guidelines/guidelines/comments.md#plain-ascii-punctuation-in-comments-and-messages).

### Trailers

- Include applicable references, one per line, after the body: `task-123`
  (task), `opw-123` (support ticket), `Fixes #123` (a GitHub issue this
  commit closes), `Co-authored-by: Name <email>`. Ask the author for the
  task, ticket, or issue; link what exists and leave the trailer out
  otherwise. Never invent a reference.
- A runbot error is referenced the same way, by the full URL of its page,
  `https://runbot.odoo.com/odoo/error/123`, not `runbot-123`. The merge bot
  links `task-` and `opw-` references, but nothing links `runbot-123`, and
  its number does not say whether it is an error or a build.
- `Co-authored-by` names a person. Credit no AI tool or agent, in the
  commit message or in the PR description: no `Co-authored-by: Claude
  <noreply@anthropic.com>`, `Co-authored-by: Copilot <copilot@github.com>`
  or "Generated with ..." line. The author answers for the change, whatever
  tool wrote it. Remove the lines a tool adds by default.
- Leave generated metadata to the bots: the merge bot adds PR linkage
  (`closes odoo/odoo#123` or `Part-of: odoo/odoo#123`), `Signed-off-by`, and
  `Related: odoo/enterprise#123`. Forward-port tooling adds provenance such as
  `X-original-commit` and `Forward-port-of`; the latter may appear in the PR
  body rather than the commit message. Preserve generated metadata and
  tooling-generated merge and release messages.

## Branches and pull requests

- Target: a bug affecting supported stable versions goes to the oldest
  affected supported stable version where the fix meets stable policy, not
  to the version where the bug was reported or seen. Fix bugs specific to
  master on master. A feature or any unstable change goes to master; a
  localization goes to either. A fix merged in a stable version is
  forward-ported to the newer versions by the bots; nothing ports it to an
  older one.
- Find the oldest affected version from git:
  - List the supported versions first. `git ls-remote --heads <remote>`,
    `<remote>` being the remote of the Odoo repository, shows the version
    branches that exist (`N.0`, `saas-N.M`, `master`; ignore `staging.*`
    and `tmp.*`), so a branch created since you last looked is not
    missed; it also shows dead versions, so ask the author which ones are
    still supported. Never take the list from memory nor from the
    branches the clone has fetched, and fetch each supported one with
    its destination, which a clone with a narrow refspec needs to keep
    it: `git fetch <remote> 18.0:refs/remotes/<remote>/18.0 ...`.
  - When the faulty line is known, find the commit that brought it:
    `git blame -L <start>,<end> <remote>/<version> -- <file>`, or `git
    log -S'<faulty line>' <remote>/<version> -- <file>` when blame lands
    on a later edit of the line. Keep the `-- <file>`: it limits
    `git log -S` to the history of that file, a few seconds instead of
    many minutes over the whole history. The oldest version that has
    that commit is the oldest supported branch listed by `git branch -r
    --contains <sha> --list '<remote>/*'`: it only sees the branches the
    clone has. A forward-port is a new commit on each version, and the
    commit found on a recent version is often one. Its `X-original-commit`
    trailer names an older copy or the original: follow the trailers until a
    commit has none, and run the command on that commit. When a trailer
    names a commit that no fetched branch contains (the clone does not
    have it, or the command lists nothing), the original is on a
    version that was not fetched, a dead one older than the supported
    ones or between two of them: run the command on the last commit of
    the chain that a fetched branch contains. Then look for the faulty
    code on the supported version below the one found, and go down one
    version at a time while it is there; the oldest version that has it
    is the target. An original on a dead version, a move, a reformat or
    a backport made by hand can all leave the faulty code there.
  - Only when no commit is found this way, try to reproduce the bug on
    the oldest supported version that has the feature, then on the next
    one up, and stop at the first version where it reproduces: that
    version is the target. The newer ones need no check.
- One pull request per patch: never open the same patch against several
  branches. If the forward-port needs manual help, do it in the forward-port
  PR the bot opened.
- Branch name: `<target>-<topic>` (`19.0-order-archive-fix`). Odoo employees
  append their Odoo handle (`master-bookshop-portal-chgo`); the handle need
  not be three letters. Take the handle from the user's existing branches,
  and ask when none shows it. The bots suffix their forward-ports with
  `-fw`.
- One logical change per commit, and one module per commit unless the change
  is inseparable; a move is its own `[MOV]` commit before the `[REF]` that
  edits the moved code.
- Development branches live on `odoo-dev` for Odoo employees and on a
  personal fork for external contributors; the PR is opened against `odoo`.
  Update the target locally with `git fetch origin <target>:<target>`: a
  target branch only fast-forwards and never carries local commits. Rebase
  the branch on it and push with `--force-with-lease`; when the push is
  rejected because the remote branch moved, `git pull --rebase` the branch
  first. Never merge the target into the branch.
- Rebase on the target branch before submitting and whenever it conflicts;
  squash fixups into the commit they fix. A PR carries only the commits that
  should land, never "address review" commits or merge commits.
- A change to a stable version follows the
  [odoo-stable-policy](../odoo-stable-policy/SKILL.md) skill; a PR
  description explains why, as the commit message
  does, and links the relevant task, ticket, or issue when one exists.
- A bug fix comes with a test that reproduces it when one is possible. Run
  it once on the code without the fix and see it fail: a test that passes
  either way proves nothing. The same holds for an existing test said to
  cover the case: it counts only if it fails once the fix is undone. A
  flaky test made stable by a fix outside the test is not the
  reproduction: without the fix it only goes back to flaky, which the CI
  reads as noise. Add a test that fails every time without the fix.
- The description of a pull request of one commit is not hard-wrapped:
  each paragraph is a single line, also when the description reuses the
  commit body; line breaks only separate paragraphs, list items, trailers and
  code blocks. GitHub shows each line break of a description as a line break,
  so on a screen narrower than 72 characters a wrapped description
  alternates long and short lines. The commit keeps its wrapping: by
  default, the merge bot keeps the commit message of such a pull
  request, not its description.
- An external contributor signs the CLA in the PR, once.
