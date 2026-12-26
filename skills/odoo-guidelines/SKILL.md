---
name: odoo-guidelines
description: >-
  House rules for Odoo addon code: which module code goes in, module
  structure, manifest, Python/ORM, fields, controllers, XML views and data,
  QWeb reports, access rights and record rules, performance, tests. Use when
  writing or reviewing any file in an Odoo addon outside static/ (for the
  JavaScript, Owl templates and SCSS under static/, see odoo-web-guidelines).
---

# Odoo addon guidelines

House rules for code in Odoo addons (`addons/*` and `odoo/addons/*`).
Everything an addon ships under `static/` has its own skill:
`odoo-web-guidelines`.

Guidelines are grouped by domain, one file per domain in `guidelines/`, one section per
guideline. No rule outranks another. Read the sections that match the files you are
touching instead of loading whole files.

| Guideline | Read it when |
| --- | --- |
| [Put code in the module that owns its concern](guidelines/architecture.md#put-code-in-the-module-that-owns-its-concern) | starting a feature or a fix, before writing code: deciding which module each part goes in, or whether to add a module |
| [Module structure and file naming](guidelines/module_structure.md#module-structure-and-file-naming) | creating or moving files in an addon, or adding a module |
| [Manifest](guidelines/manifest.md#manifest) | touching `__manifest__.py` |
| [Imports](guidelines/python.md#imports) | writing Python anywhere in an addon |
| [Naming and model layout](guidelines/python.md#naming-and-model-layout) | naming a model, field, method or variable; laying out a model class |
| [Translate only static literals](guidelines/translations.md#translate-only-static-literals) | user-facing strings in Python |
| [Translate one whole sentence per case](guidelines/translations.md#translate-one-whole-sentence-per-case) | a user-facing string, in Python or a QWeb template, whose wording changes with a state or a type |
| [Write one string per count: 0, 1 and more](guidelines/translations.md#write-one-string-per-count-0-1-and-more) | a user-facing string, in Python or a QWeb template, with a count before a noun |
| [Never show a repr to the user](guidelines/translations.md#never-show-a-repr-to-the-user) | putting a list, a record or any Python value in a user-facing string |
| [Keep HTML out of a translated string](guidelines/translations.md#keep-html-out-of-a-translated-string) | a user-facing string with a tag in it (`<b>`, a link) |
| [No `_()` in the code of an XML record](guidelines/translations.md#no-_-in-the-code-of-an-xml-record) | writing the `code` of a server action or a cron in XML |
| [Recordsets, domains and context](guidelines/orm.md#recordsets-domains-and-context) | reading or comparing records, writing x2many values, building domains, passing context |
| [Computes, onchange and constraints](guidelines/orm.md#computes-onchange-and-constraints) | computes, onchange, constraints, indexes, `create` overrides |
| [End `_order` on a unique field](guidelines/orm.md#end-_order-on-a-unique-field) | setting a model's `_order`, or fixing records that come back in a random order |
| [Methods and extension points](guidelines/orm.md#methods-and-extension-points) | adding a model method, or one another module will override |
| [Set a state, never flip it](guidelines/orm.md#set-a-state-never-flip-it) | adding a method or a button that changes a state (archive, publish, favorite, follow) |
| [Transactions and exceptions](guidelines/orm.md#transactions-and-exceptions) | cursors, commits, savepoints, `try`/`except` |
| [Raw SQL: flush, invalidate, recompute](guidelines/orm.md#raw-sql-flush-invalidate-recompute) | `cr.execute`, `execute_query`, or any raw SQL on a model's table |
| [Call `super()` in an override, change only what differs](guidelines/overrides.md#call-super-in-an-override-change-only-what-differs) | overriding a method that another module defines |
| [Put what every path needs in `create`, `write` or `@api.ondelete`](guidelines/overrides.md#put-what-every-path-needs-in-create-write-or-apiondelete) | adding what must happen on each creation, change or deletion of a record |
| [Fields](guidelines/fields.md#fields) | declaring or modifying field definitions |
| [Controllers](guidelines/controllers.md#controllers) | touching `controllers/` or `@route` |
| [Views, actions and data records](guidelines/xml.md#views-actions-and-data-records) | touching `views/`, `data/`, or any XML records |
| [Anchor view inheritance on names, never on position](guidelines/xml.md#anchor-view-inheritance-on-names-never-on-position) | extending or overriding an existing view |
| [QWeb PDF reports](guidelines/reports.md#qweb-pdf-reports) | report templates or `_get_report_values` |
| [Access rights](guidelines/security.md#access-rights) | touching `security/` (`ir.access.csv`, groups) |
| [Batch ORM calls](guidelines/performance.md#batch-orm-calls) | ORM calls (`create`/`search*`/aggregates) inside a loop |
| [Use search_fetch when the domain and the rules are simple](guidelines/performance.md#use-search_fetch-when-the-domain-and-the-rules-are-simple) | a `search` whose records are read afterwards |
| [Do not read an x2many that grows without bound](guidelines/performance.md#do-not-read-an-x2many-that-grows-without-bound) | reading messages, followers, members, logs, or any x2many that can reach thousands of rows |
| [Performance conventions](guidelines/performance.md#performance-conventions) | code that loops over records or filters query results |
| [Tests](guidelines/tests.md#tests) | touching `tests/` or running tests |
| [Freeze the cursor time with mock_datetime_and_now](guidelines/tests.md#freeze-the-cursor-time-with-mock_datetime_and_now) | a test that uses `freeze_time`, or checks `create_date`, `write_date` or a value taken from `cr.now()` |
| [Check a JSON-RPC call by its result, never by its status](guidelines/tests.md#check-a-json-rpc-call-by-its-result-never-by-its-status) | a test that calls a route with `url_open` or `make_jsonrpc_request` |
| [Run the postcommit hooks a test depends on](guidelines/tests.md#run-the-postcommit-hooks-a-test-depends-on) | a test of a webhook, a sync, or anything else queued on `cr.postcommit` |
| [Clear the cache before acting as a restricted user](guidelines/tests.md#clear-the-cache-before-acting-as-a-restricted-user) | a test that calls code with `with_user`, `with_company` or `@users` |
| [Assert only on the records the test created](guidelines/tests.md#assert-only-on-the-records-the-test-created) | a test that asserts on a search, a count or a name lookup |
| [Plain ASCII punctuation in comments and messages](guidelines/comments.md#plain-ascii-punctuation-in-comments-and-messages) | writing a comment, a docstring, a user-facing string, or a commit message |
| [Comment a deviation the requirements force](guidelines/comments.md#comment-a-deviation-the-requirements-force) | a requirement (spec, ticket, caller) makes the code break one of these guidelines |
| [No comment unless the code cannot show why](guidelines/comments.md#no-comment-unless-the-code-cannot-show-why) | adding or editing a comment in code |

A change to a released version (17.0, saas-19.4, ...) also follows the
`odoo-stable-policy` skill, which says how to tell a released version from
master.

To add or restructure a guideline, follow [AUTHORING.md](AUTHORING.md).
