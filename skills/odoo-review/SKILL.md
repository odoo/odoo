---
name: odoo-review
description: >-
  Review Odoo addon code against the house rules, dispatching each changed
  file to the matching odoo-guidelines, odoo-web-guidelines, and
  odoo-security material. Use when reviewing a diff, commit, PR, or module.
---

# Reviewing Odoo code

A review has two passes. The house rules, which live in three sibling skills
next to this skill's base directory and are read fresh for every review, are
the floor. The change is then judged on its merits, as its author's most
sceptical colleague would; that pass finds most of the blocking defects.

| Sibling skill | Covers |
| --- | --- |
| `../odoo-guidelines/SKILL.md` | every file outside `static/`; its table maps file types to sections in `guidelines/` |
| `../odoo-web-guidelines/SKILL.md` | every file under `static/`: JavaScript, Owl templates, SCSS, hoot tests |
| `../odoo-security/SKILL.md` | controllers, `ir.access` rows, `sudo()`, raw SQL, `eval`, public or RPC-callable methods |

## Process

1. **Scope.** Work in a local checkout of the revision under review: a
   working tree, a local branch tip, or a remote branch or PR head checked
   out at its current commit. Pin that commit and the base it is compared
   against, and take the diff between the two from the checkout, never from
   a saved copy; branches move and PRs get force-pushed. Every file the
   review reads, in the diff or around it, framework included, comes from
   that checkout; a checkout at another revision, however close, is not a
   source. How to obtain the checkout depends on the machine; do it before
   reading anything. Read each touched module's `__manifest__.py` for its
   purpose and `depends`, the commit messages, and the PR description and
   comments when there is a PR. Note the target: master, or a released
   version, read from `odoo/release.py` as the
   [odoo-stable-policy](../odoo-stable-policy/SKILL.md) skill says. Find the
   other half of the change: a branch of the same name in
   the sibling repository (enterprise for community, and the reverse),
   whether local or remote; the two halves are one change, so check it out
   alongside.
2. **Map.** List every changed file with the guideline sections that apply to
   it, taken from the sibling tables. Every file maps to at least one section:
   Python always gets Imports and Naming, anything under `static/` gets the web
   guidelines, a `tests/` file gets Tests, and a stable target adds the
   odoo-stable-policy skill to every file. A file left without a section is a
   mapping mistake to fix, never a file without rules.
3. **Read.** Open every mapped section before writing the first finding. The
   files sit in the sibling `guidelines/` folders and are short; `cat` them
   whole.
4. **Rules pass.** Judge the diff against the sections read, then against
   what the diff never shows (below).
5. **Merits pass.** The rules are the floor, not the ceiling. For every changed
   hunk, hunt for the input or state that makes it wrong: edge values,
   rounding, timezones, empty and multi-record calls, concurrency, the second
   run. Check that the commit message's claim is what the code does, that the
   tests would fail without the change, and what the change costs at scale.
   Run the [Merits checks](#merits-checks) that match the change. Give this
   pass the same legwork as the rules pass.
6. **Report.** Each finding carries file and line, the defect, the concrete
   failure scenario, a fix, and the guideline section it applies, or
   *judgement* when it came from the merits pass. A finding that rests on
   code outside the diff names the revision it was read at. Close with a
   **Guidelines read:** line listing every section opened. Flag; fix only
   what is unambiguous.

The review is complete when every changed file is mapped, every mapped section
has been read, every hunk has had both passes, and every finding names its
section or its failure scenario.

## Stable vs master

In a *stable* version, the existing file style supersedes the guidelines: keep
the diff minimal, match the surrounding code, and check the change against
the [odoo-stable-policy](../odoo-stable-policy/SKILL.md) skill.
In *master*, apply guidelines to new code, or to existing code only when a file
is under major change (do a separate *move* commit first).

## Version traps

Odoo's ORM and view/template syntax change between major versions (`attrs=`,
`<tree>`, `name_get`, `read_group` are all gone from recent versions). Before
flagging or writing an API or attribute, confirm it exists in the revision
under review (`git grep` the ORM source or a usage at that revision) rather
than trusting a remembered API.

## Merits checks

Pick the checks that match the change. Each one says what to read again,
usually code outside the diff.

- **One of several siblings.** When the change fixes or reshapes one member
  of a family that shares a pattern (the other actions of the same panel,
  the twin field, the other reports of the same document), check the others
  for the same defect. The ones that have it are fixed in the same change:
  with the same small fix in a stable version, through the shared mechanism
  in master. A change that moves one sibling off the shared pattern and
  leaves the others on it is the wrong scope, not a follow-up: it is the
  first finding of the report.
- **A new guard, early return, or `return` inside a loop.** Read the rest of
  the function and of the loop again. Work that every path still needs
  (closing a dialog, sending a notification, the next records of the
  recordset) must not be skipped. In master, a branch the guard leaves
  unreachable is removed. A guard whose condition changes gets the same
  read.
- **A claim of no behaviour change** (refactor, typing, "unchanged"). Each
  runtime line it touches keeps its old result for `None` or `undefined`, a
  missing key, an empty value and invalid data (a bad date, a language
  without data), and keeps when it runs and what it renders. A type check
  or a green test suite proves the types and the tested paths only: ask for
  a test or a probe that would fail on the difference.
- **A special case at one call site.** When the change filters a value where
  one caller reads it, list the other readers. In master, if every one needs
  the same filter, filter where the value is produced, and say so in its
  name or docstring. Otherwise keep the special case and name the readers
  checked.
- **A new parameter or prop.** One whose value the callee can compute from
  what it already gets (its other arguments, the context, its parent
  component) is dropped, unless computing it there costs a query or a loop
  the caller already paid. Two that carry one decision become one value,
  computed once where it enters.
- **A rewritten domain**, a performance change most of all. Returning the
  same records is not enough: read each condition against the others and
  against the searches before it. Drop a condition that an earlier step
  already guarantees. The step must run under the same user, `sudo()`,
  companies, language and `active_test`. Keep a condition that is there for
  an index only when a benchmark shows the gain. Two `any` on the same
  many2one under an AND need no change: the ORM merges them. On an x2many,
  do not merge them: one line that matches both differs from one line for
  each.

## Code the diff never shows

Odoo modules extend each other, including modules outside this repository
(enterprise, customer addons). Anything the diff changes may be consumed by
code it never shows: methods are overridden, fields and XML ids referenced,
templates called and inherited, data dictionaries and context keys produced
and read on both the Python and JavaScript sides. For each changed method,
field, template, key, or export, find its consumers across every addons path
available and confirm they still hold.

- Overrides: `git grep "def <name>("` and read them. Do they still call
  `super()` with valid arguments, and does the new behaviour hold with their
  additions? When the return value changes, or callers start to read it,
  each override and JavaScript patch returns it on every path, not only on
  the one that returns early. When a method is split, renamed or moved, the
  overrides of the old one are still reached.
- Renamed or removed names: grep for them in Python, XML, and JavaScript. A
  stale reference in a view, a domain, an xpath, a `patch()`, or an import
  fails only at runtime, or only when that module is installed.
- Names left without a user: when the diff removes a call or reference of a
  name, such as a method, field, model, route, prop, context key, template,
  registry key, CSS class, or JavaScript export, grep for its other users.
  - In master, a name with no user left is removed in the same change, with
    what only it used: a later cleanup rarely comes, and until then the dead
    code is read, maintained, and even converted to new APIs. A removed field
    or model also gets its `util.remove_field` or `util.remove_model` script
    in the upgrade repository.
  - In a stable version, the name stays, to keep the diff minimal, and the
    forward-port to master removes it.
  - Not users: an override, a `patch()` or a test of the name. They are
    removed with the name, in the sibling repository too.
  - Users the grep misses: a name built at runtime (`getattr` on a formatted
    string, `t-call="{{ ... }}"`) is found by its fixed part, prefix or
    suffix. A route, a method or a field known to be used from outside the
    repositories (the external API, a mobile app), or a CSS class in HTML
    saved in the database (website pages, edited mail templates), stays.
  - Code that was already unused before the change is not part of the review.
- Shared contracts: a template, a data dictionary, or a context key read in
  one place is produced in others. A new key or a changed requirement must be
  met by every producer, including the JavaScript twin of a Python one, or
  the callers the diff never touched break at render.
- The other half: for a change with a half in the sibling repository, review
  both halves together. A community test that only passes once the enterprise
  change lands is a missing reference in the commit message, not a defect in
  the test.
- In a stable version, treat a signature change as a bug on its own (see
  [odoo-stable-policy](../odoo-stable-policy/SKILL.md)).
