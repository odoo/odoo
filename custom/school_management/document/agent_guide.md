# Agent Guide — Odoo 19.0

This document helps AI agents understand and navigate this codebase.

---

## Project Overview

**Odoo 19.0** is a full-licensed ERP/CRM suite — Python backend, OWL (Odoo Web Library) frontend, PostgreSQL-only database. Version `19.0.0 FINAL`. License: LGPL-3.

Entry point: `odoo-bin` → `odoo.cli.main()`.

---

## Directory Structure

```
C:\Odoo\odoo\
├── odoo/                  # Core library (ORM, HTTP, CLI, services, tools)
│   ├── orm/               # ORM: models, fields, domains, environments, registry
│   ├── cli/               # CLI commands (server, shell, scaffold, db, module, etc.)
│   ├── http.py            # HTTP/WSGI layer, Controller base, @route decorator
│   ├── sql_db.py          # PostgreSQL connector (psycopg2 wrapper)
│   ├── tests/             # Core test framework (TransactionCase, HttpCase, Form)
│   ├── tools/             # Utilities (config, translate, sql, image, safe_eval, etc.)
│   ├── modules/           # Module loading, registry, migration, manifest parsing
│   ├── service/           # RPC service layer, server implementation
│   ├── release.py         # Version: (19, 0, 0, FINAL, 0)
│   └── exceptions.py      # UserError, AccessError, ValidationError, etc.
├── addons/                # ~632 standard addons (sale, account, stock, crm, web, etc.)
│   └── <module>/
│       ├── __manifest__.py
│       ├── __init__.py
│       ├── models/        # ORM model definitions
│       ├── views/         # XML view definitions
│       ├── security/      # ir.model.access.csv, record rules
│       ├── data/          # Data files loaded on install
│       ├── demo/          # Demo data
│       ├── controllers/   # HTTP routes
│       ├── wizard/        # Transient models
│       ├── static/        # Frontend assets (JS, SCSS, XML templates)
│       ├── tests/         # Python tests
│       └── i18n/          # Translations (.po/.pot)
├── odoo/addons/           # Core addons (base + ~24 test modules)
├── custom/                # Custom addons: school_management, school_eLearning,
│                          # school_employees, school_inventory (stub), school_crm (stub),
│                          # school_public_holiday, school_purchase, school_website
├── setup/                 # Packaging (deb, rpm, win32, wsgi example)
├── debian/                # Debian/Ubuntu packaging
├── doc/                   # Documentation
├── venv/                  # Python 3.12.8 virtual environment
├── odoo-bin               # Main entry point
├── odoo.conf              # Runtime configuration
├── requirements.txt       # Pinned Python dependencies
├── ruff.toml              # Ruff linter config
├── setup.py               # Package setup
├── setup.cfg              # Flake8 config
├── start_odoo.ps1         # Windows launcher (adds wkhtmltopdf to PATH, starts server)
├── CONTRIBUTING.md        # Contribution guidelines
└── LICENSE                # LGPL-3
```

---

## Tech Stack

| Layer | Technology |
|-------|-----------|
| Language | Python 3.10–3.14 (venv: 3.12.8) |
| Database | PostgreSQL ≥ 13 (psycopg2) |
| Web/WSGI | Werkzeug + gevent/greenlet |
| Templating | Jinja2 |
| ORM | Custom (`../../../odoo/orm`) |
| Frontend | OWL (Odoo Web Library), SCSS, custom asset bundling |
| XML/HTML | lxml |
| Image | Pillow |
| PDF | reportlab, PyPDF2 |
| i18n | Babel, polib, num2words |
| Excel | openpyxl, xlrd, xlwt, xlsxwriter |
| Testing | unittest + freezegun + custom Odoo test framework |
| Linting | Ruff (primary), Flake8 (secondary) |

---

## ORM Architecture (`../../../odoo/orm`)

This is the heart of Odoo. All business objects extend `BaseModel`.

### Key files

| File | Lines | Purpose |
|------|-------|---------|
| `models.py` | ~7130 | BaseModel: CRUD, search, compute, constraints, caching, recordsets |
| `fields.py` | ~1938 | Field base class with storage, computation, defaults, constraints |
| `fields_relational.py` | ~1779 | Many2one, One2many, Many2many |
| `domains.py` | ~2043 | Domain expression AST (AND, OR, NOT, conditions) |
| `environments.py` | ~964 | Environment (cr, uid, context, su, transaction/cache) |
| `registry.py` | ~1296 | Per-database model registry, cache layers, schema ops |
| `commands.py` | — | Command enum: CREATE(0), UPDATE(1), DELETE(2), UNLINK(3), LINK(4), CLEAR(5), SET(6) |
| `decorators.py` | — | @api.depends, @api.constrains, @api.onchange, @api.ondelete, @api.model |

### Core concepts

- **Models** — define `_name` (table), `_description`, `_inherit` (inheritance), CRUD methods
- **Fields** — Char, Text, Html, Integer, Float, Monetary, Boolean, Date, Datetime, Selection, Binary, Image, Json, Many2one, One2many, Many2many
- **Domains** — first-order logical expressions for filtering records
- **Environments** — each request runs in an Environment with cursor, user ID, context, and superuser flag
- **Registry** — singleton per database holding all model classes and cache layers
- **Recordsets** — set-like objects returned by search/browse, support record manipulation

### Field options (common)

`compute`, `store`, `default`, `required`, `readonly`, `copy`, `groups`, `company_dependent`, `tracking` (chatter), `index`, `unique`, `ondelete`

---

## Module Structure

Every addon follows this pattern:

```
module_name/
├── __manifest__.py      # Metadata: name, version, depends, data, demo, assets, hooks
├── __init__.py          # Python package init (imports models/, controllers/, etc.)
├── models/              # ORM model files (imported from __init__.py)
├── views/               # XML view definitions (form, tree, kanban, search, etc.)
├── security/            # ir.model.access.csv + record rule XML
├── data/                # Default data loaded on install (XML, CSV)
├── demo/                # Demo data (loaded with --without-demo=False)
├── controllers/         # HTTP routes (Python, inherits web.controllers)
├── wizard/              # Transient models (wizard forms)
├── static/              # Frontend assets
│   └── src/             # JS, SCSS, XML templates, images
├── tests/               # Python tests (test_*.py)
│   └── __init__.py
├── i18n/                # Translations (.po, .pot)
└── README.md
```

### Manifest (`__manifest__.py`) key fields

```python
{
    'name': 'Module Name',
    'version': '19.0.1.0.0',
    'category': 'Sales',
    'summary': 'Short description',
    'description': 'Long description',
    'depends': ['sale', 'stock'],
    'data': [
        'security/ir.model.access.csv',
        'views/sale_views.xml',
        'data/sequence_data.xml',
    ],
    'demo': ['demo/sale_demo.xml'],
    'assets': {
        'web.assets_backend': [
            'module_name/static/src/**/*.js',
            'module_name/static/src/**/*.scss',
        ],
    },
    'installable': True,
    'auto_install': False,
    'post_init_hook': 'post_init_hook',
    'external_dependencies': {'python': ['openpyxl']},
    'license': 'LGPL-3',
}
```

---

## Configuration

### `odoo.conf` (runtime)

```ini
db_name = odoo
db_host = localhost
db_port = 5432
db_user = odoo
addons_path = addons,custom,odoo/addons
http_port = 8070
gevent_port = 8072
```

### `../../../requirements.txt`

106 lines of pinned dependencies. Supports Python 3.10–3.14 with version-conditional pins.

### `../../../ruff.toml`

- Target: Python 3.10
- Preview mode enabled
- Rule sets: E, F, W, I (isort), UP, SIM, TRY, PLC/PLE/PLW, and many more
- `F401` (unused import) suppressed in all `__init__.py` files
- isort: `odoo` = first-party, `odoo.addons` = local-folder

---

## Development Commands

### Start server

```powershell
python odoo-bin -c odoo.conf
```

### Initialize database

```powershell
python odoo-bin -c odoo.conf -d <dbname> -i base --stop-after-init
```

### Install/upgrade a module

```powershell
python odoo-bin -c odoo.conf -d <dbname> -i <module> --stop-after-init   # install
python odoo-bin -c odoo.conf -d <dbname> -u <module> --stop-after-init   # upgrade
```

### Interactive shell

```powershell
python odoo-bin shell -c odoo.conf -d <dbname> --no-http
```

### Scaffold a new module

```powershell
python odoo-bin scaffold <module_name> custom/
```

### Run tests

```powershell
# All tests for a module
python odoo-bin -c odoo.conf -d <dbname> --test-enable -i <module> --stop-after-init

# Specific test tags
python odoo-bin -c odoo.conf -d <dbname> --test-enable --test-tags=<tag> -i <module> --stop-after-init
```

### Linting

```powershell
ruff check .          # lint
ruff format .         # format
```

### List databases

```powershell
python odoo-bin db -c odoo.conf --list
```

---

## Test Framework

Tests live inside each addon in `tests/` subdirectories.

### Base classes (`../../../odoo/tests/common.py`)

- **`TransactionCase`** — each test gets a fresh transaction, rolled back after
- **`HttpCase`** — tests HTTP endpoints (starts a test server)
- **`BaseCase`** — common utilities
- **`tagged('tag1', 'tag2')`** — decorator for selective test execution

### Form test helper (`../../../odoo/tests/form.py`)

Server-side Form view simulator — writes field values, triggers onchange, validates constraints without a browser.

### Test conventions

- Files: `tests/test_<topic>.py`
- Classes: `class TestSomething(TransactionCase):`
- Methods: `def test_<behavior>(self):`
- Tags: `@tagged('standard', 'fast')` or `@tagged('-at_install', 'post_install')`

### Dedicated test addons

- `../../../odoo/addons`: `test_orm/`, `test_rpc/`, `test_http/`, `test_access_rights/`, etc.
- `../../../addons`: `test_crm_full/`, `test_discuss_full/`, `test_mail_full/`, `test_website/`, etc.

---

## Key Exception Types (`../../../odoo/exceptions.py`)

| Exception | Use |
|-----------|-----|
| `UserError` | User-facing error (displayed in UI alert) |
| `ValidationError` | Constraint violation on record values |
| `AccessError` | Insufficient permissions |
| `AccessDenied` | Authentication failure |
| `MissingError` | Record not found |
| `LockError` | Database lock timeout |
| `ConcurrencyError` | Record modified by another user |
| `CacheMiss` | Field value not in cache |

---

## HTTP Layer (`../../../odoo/http.py`)

- **`Controller`** — base class for HTTP controllers
- **`@route('/path', type='http', auth='user', methods=['POST'])`** — route decorator
- **`request`** — thread-local object with `env`, `cr`, `uid`, `context`, `session`, `params`
- Auth types: `none`, `public`, `user`, `internal`
- Static files served from addon `static/` directories

---

## Important Patterns

### Inheritance

```python
class SaleOrder(models.Model):
    _name = 'sale.order'
    _inherit = ['mail.thread', 'mail.activity.mixin']  # mixin inheritance
```

### Computed fields

```python
total = fields.Float(compute='_compute_total')

@api.depends('line_ids.price')
def _compute_total(self):
    for rec in self:
        rec.total = sum(rec.line_ids.mapped('price'))
```

### Constraints

```python
@api.constrains('date_start', 'date_end')
def _check_dates(self):
    for rec in self:
        if rec.date_start > rec.date_end:
            raise ValidationError("Start must be before end.")
```

### Onchange (client-side only)

```python
@api.onchange('partner_id')
def _onchange_partner_id(self):
    self.email = self.partner_id.email
```

### Relational field commands

```python
# Write to one2many/many2many
order.write({'line_ids': [
    (0, 0, {'name': 'New line', 'price': 100}),   # CREATE
    (1, existing_id, {'price': 200}),               # UPDATE
    (2, existing_id),                                # DELETE (remove + unlink)
    (3, existing_id),                                # UNLINK (remove only)
    (4, existing_id),                                # LINK
    (5, 0, 0),                                      # CLEAR all
    (6, 0, [id1, id2]),                             # SET (replace all)
]})
```

---

## Addon Categories (high-level)

| Category | Key addons |
|----------|-----------|
| Core | `web`, `mail`, `bus`, `http_routing` |
| Business | `sale`, `purchase`, `account`, `stock`, `mrp`, `crm`, `project`, `hr` |
| eCommerce | `website`, `website_sale`, `website_slides` |
| POS | `point_of_sale`, `pos_restaurant`, `pos_*` (~30 modules) |
| Marketing | `mass_mailing`, `marketing_card`, `social_media` |
| Localization | `l10n_*` (~200+ country modules) |
| Payment | `payment_stripe`, `payment_paypal`, `payment_adyen`, `payment_*` (~20+) |
| Integrations | `google_*`, `microsoft_*`, `sms_twilio` |
| Spreadsheets | `spreadsheet`, `spreadsheet_dashboard_*` |
| Testing | `test_*` (~15+ dedicated test modules) |

---

## Git & CI

- **No CI workflows** in repo — Odoo uses internal runbot
- **No `.pre-commit-config.yaml`** — uses custom git hooks via `../../../addons/web/tooling/enable.sh`
- **Pre-commit hook** runs `npm run format-staged` (ESLint --fix on staged JS files)
- **JS tooling**: ESLint 8.x + Prettier 2.x + lint-staged (template in `addons/web/tooling/_package.json`)
- Enable JS tooling: `bash addons/web/tooling/enable.sh`

---

## Custom Addons

Custom addons live in `C:\Odoo\odoo\custom\`. `school_management` is the University ERP (manifest name **Harvard University**). The other installable addons extend it. Do not modify Odoo core addons; extend with `_inherit`.

| Addon | Manifest name | Version | Depends | Role |
|---|---|---|---|---|
| `school_management` | Harvard University | `19.0.2.3.0` | `auth_signup`, `base`, `mail`, `portal`, `product`, `web`, `spreadsheet_dashboard`, `resource` | Academic ERP. Python extra: `xlsxwriter`. `application: True`. |
| `school_eLearning` | School eLearning | `19.0.1.0.0` | `website_slides`, `school_management` | Links `slide.channel` to subjects, teachers, class sections, and enrollments. |
| `school_employees` | School Employees Integration | `19.0.1.0.0` | `hr`, `school_management` | Mirrors `university.teacher` as `hr.employee`. `post_init_hook`. |
| `school_public_holiday` | School Public Holidays | `19.0.1.0.0` | `base`, `resource`, `mail`, `school_management` | Cambodia public-holiday calendar, Excel import, schedule conflict checks. `application: True`. |
| `school_purchase` | School Purchase | `19.0.1.2.1` | `purchase_stock`, `school_management` | Class textbook procurement and stock-aware RFQs. `pre_init_hook`. |
| `school_website` | Harvard University Website | `19.0.1.0.0` | `website`, `school_management`, `im_livechat` | Public site: programs, admissions, events, jobs, about, contact, AI chatbot. `application: True`. |

`school_crm/` and `school_inventory/` contain only an empty `__init__.py`. They have no manifest and are not installable.

### `school_management` layout

Code is grouped by domain. Each package has its own `__init__.py`. Security CSVs and record-rule XML follow the same domain folders. Manifest `data` must list every XML file or those views will not load. `views/menu_views.xml` loads last.

```
school_management/
├── __manifest__.py              # 19.0.2.3.0, application True
├── models/                      # imported from models/__init__.py
│   ├── academic/                # faculty, department, program, academic_year, semester,
│   │                            # department_term, academic_assignment, classroom, subject,
│   │                            # subject_book, semester_subject, class_section,
│   │                            # class_schedule_line, curriculum, lesson_plan, timetable,
│   │                            # room_availability, timetable_conflict, course_evaluation,
│   │                            # course_registration, product_template, academic_lock
│   ├── admission/               # admission, admission_lead, admission_stage
│   ├── advising/                # advising notes and follow-up
│   ├── assignment/              # assignment + submission
│   ├── attendance/              # session, line, take/print wizards, staff attendance, holiday
│   ├── core/                    # capability, document signature, document download mixin,
│   │                            # service hour, service request, res.config.settings, ir.ui.view
│   ├── dashboard/               # school.dashboard, notice board
│   ├── enrollment/              # university.enrollment
│   ├── finance/                 # fee, fee line, fee structure, payment, fee payment wizard
│   ├── grading/                 # grade scale, assessment, report card, transcript, exam, transcript request
│   └── people/                  # teacher, student, student change request, res.users, resource.resource
├── wizard/                      # academic, attendance (views only), enrollment, grading, people
├── controllers/
│   ├── core/document_download.py
│   ├── dashboard/dashboard.py   # jsonrpc /university/dashboard/data and /filters
│   ├── grading/                 # class and exam marksheet HTTP routes
│   └── portal/student_portal.py # /my/student/dashboard, transcript request, /my/books
├── views/<domain>/              # XML views; timetable wizard form lives in views/academic/timetable_views.xml
├── security/security.xml        # groups; then security/<domain>/ir.model.access.csv + record_rules.xml
├── data/                        # core, academic, admission, attendance, dashboard, finance, grading, people
├── demo/                        # teacher_user_demo, semester_demo, attendance_demo
├── reports/                     # academic, attendance, finance, grading
├── migrations/                  # 19.0.1.2.0 through 19.0.2.3.0 (pre/post as present)
├── tests/                       # common.py plus domain packages (academic, admission, attendance,
│                                # core, dashboard, enrollment, finance, grading, people, security)
├── static/src/                  # OWL shells, attendance sheet/grid, custom gantt view, SCSS
├── scripts/                     # audit, fix, inspect, seed, verify (not part of install)
├── seed/                        # run_seed.py + seed_data.sql (not part of install)
└── document/                    # this guide, architecture, local configuration, login, BRDs
```

Persistent models (new `_name`, not `_inherit` of core):

| Area | Models |
|---|---|
| Academic | `university.faculty`, `university.department`, `university.program`, `university.academic.year`, `university.semester`, `university.department.term`, `university.academic.assignment`, `university.classroom`, `university.subject`, `university.subject.book`, `university.semester.subject`, `university.class.section`, `university.class.schedule.line`, `university.curriculum` (+ line), `university.lesson.plan`, `university.timeslot`, `university.timetable.slot`, `time.config`, `university.room.availability`, `university.timetable.conflict`, `university.course.evaluation`, `university.course.registration` (+ line) |
| People | `university.teacher`, `university.student`, `university.student.change.request` |
| Admission | `university.admission.application`, `admission.lead`, `admission.stage` |
| Enrollment | `university.enrollment` |
| Advising | `university.student.advising.note`, `university.student.followup` |
| Assignment | `university.assignment`, `university.assignment.submission` |
| Attendance | `university.attendance.session`, `university.attendance`, `university.staff.attendance`, `university.holiday` |
| Finance | `university.fee`, `university.fee.line`, `university.fee.structure`, `university.fee.structure.line`, `university.payment` |
| Grading | `university.grade.scale` (+ line), `university.assessment.category`, `university.assessment.result`, `university.report.card` (+ line), `university.transcript` (+ line), `university.exam`, `university.exam.score`, `university.transcript.request` |
| Core / dashboard | `university.capability`, `university.document.signature`, `university.document.download.mixin`, `university.service.hour`, `university.service.request`, `school.dashboard`, `university.notice.board` |

Core models extended inside `school_management`: `res.users` (`teacher_id` is the record-rule backbone), `res.config.settings`, `product.template` (`is_textbook`, ISBN, author, publisher, edition), `resource.resource`, `ir.ui.view`, `ir.actions.act_window.view`, `ir.ui.menu`.

`models/academic/academic_lock.py` is not a model. `can_maintain_closed_year_records(env)` allows writes on a closed academic year only when the context key `allow_closed_year_write` is set and the user is superuser, `group_academic_year_manager`, or `group_school_admin`.

Wizards (`TransientModel`):

| Model | Path |
|---|---|
| `university.timetable.generation.wizard` | `wizard/academic/timetable_generation_wizard.py` |
| `university.populate.class.wizard` | `wizard/academic/populate_class_wizard.py` |
| `university.year.rollover.wizard` | `wizard/academic/year_rollover_wizard.py` |
| `subject.selection.wizard` | `wizard/academic/subject_selection_wizard.py` |
| `university.student.enrollment.wizard` | `wizard/enrollment/student_enrollment_wizard.py` |
| `university.bulk.enrollment.wizard` (+ line) | `wizard/enrollment/bulk_enrollment_wizard.py` |
| `university.teacher.account.wizard` | `wizard/people/teacher_account_wizard.py` |
| `university.transcript.request.reject.wizard` | `wizard/grading/transcript_request_reject_wizard.py` |
| `university.transcript.request.override.wizard` | `wizard/grading/transcript_request_override_wizard.py` |
| `university.attendance.take.wizard` (+ line) | `models/attendance/attendance_wizard.py` |
| `university.attendance.print.wizard` | `models/attendance/attendance_print_wizard.py` |
| `university.fee.payment.wizard` | `models/finance/fee_payment_wizard.py` |

Attendance take/print and fee payment are transient models that live under `models/`, not `wizard/`. Their form XML is still loaded from `wizard/attendance/` and `views/finance/fee_payment_wizard_views.xml`.

### Security

Groups are defined in `security/security.xml` under privilege `school_management_privilege` ("Harvard University"). Odoo 19 groups them by `res.groups.privilege`, not `res.groups.category_id`.

Implied groups (what the records actually set):

| XML ID | Name | Implies |
|---|---|---|
| `group_school_user` | School User | `base.group_user` |
| `group_school_student` | Student | `group_school_user` |
| `group_school_teacher` | Teacher | `group_school_user` |
| `group_teacher_dashboard` | Teacher Dashboard | `group_school_teacher` (menu visibility, not a functional role) |
| `group_school_timetable_manager` | Timetable Manager | `group_school_user` |
| `group_school_hod` | Head of Department | `group_school_teacher` |
| `group_school_dean` | Head of Faculty | `group_school_hod` |
| `group_school_registrar` | Registrar | `group_school_user` |
| `group_school_admin` | University Administrator | `group_school_registrar`, `group_school_timetable_manager`, `base.group_system` (replace, command `6`) |
| `group_academic_year_manager` | Academic Year Manager | `group_school_admin` |

Aliases: `group_university_student`, `group_university_teacher`, `group_university_admin`. There is no `group_student_portal`.

Functional dashboard roles remain Student, Teacher/Advisor, Head of Department, Head of Faculty, Registrar, and University Administrator. Record rules scope through `res.users.teacher_id → teacher → department → faculty`. Access rights are additive, so HOD/Dean staff-attendance write limits are enforced by ACL, record rules, and the guard in `models/attendance/staff_attendance.py`. Domain ACLs live in `security/<domain>/ir.model.access.csv`. Do not grant broad `base.group_user` CRUD.

### Class section, assignments, textbooks

- `university.class.section` embeds assignments in `views/academic/class_section_views.xml`. Context defaults `default_teacher_id`, `default_section_id`, and `default_subject_id` so one2many lines inherit the class instructor.
- `university.assignment` requires `teacher_id` ("Prepared By"). `create()` falls back to `section_id.teacher_id`. If the section has no instructor it raises `ValidationError`.
- `university.subject.book` links a subject to a `product.template` with `is_textbook=True` (`required` or `recommended`). ISBN is unique on `product.template` when set.

### Fees

`school_management` keeps standalone fee and payment models (`university.fee`, `university.fee.line`, `university.fee.structure`, `university.fee.structure.line`, `university.payment`). Current Python models do not map faculties or departments onto `account.analytic.account` and do not write `analytic_distribution`. The conceptual fee write-up is still in [`university_management_system_architecture.md`](university_management_system_architecture.md).

### Demo data

- `demo/teacher_user_demo.xml`, `demo/semester_demo.xml`, `demo/attendance_demo.xml` load only with demo data (`--without-demo=False`).
- Attendance demo calls `<function model="university.attendance" name="_seed_attendance_demo"/>`. It creates missing rows and does not overwrite existing attendance. It depends on `data/attendance/demo_attendance_links.xml`.

### Timetable generation

- Wizard: `university.timetable.generation.wizard` in `wizard/academic/timetable_generation_wizard.py`.
- Form and action stay in `views/academic/timetable_views.xml` (`view_university_timetable_generation_wizard_form`, `action_university_timetable_generation_wizard`). There is no `wizard/academic/timetable_generation_wizard_views.xml`.
- Required inputs: an active academic year, a matching active semester, one or more active class sections, one or more active timeslots, a week-start date, and 1–20 weeks.
- The wizard normalizes the start date to Monday, creates `university.timetable.slot` rows, assigns the section teacher or the first teacher on the subject, and reports missing subjects, missing teachers, and conflicts.
- Generated slots inherit the section semester and academic year. Conflicts cover teacher, section, and classroom overlap.
- `_get_excluded_dates(date_start, date_end)` is the extension hook. The base wizard returns an empty set. It also skips `university.holiday` rows.
- The wizard does not force generated dates to stay inside the semester range, and it does not reject an unrelated active timeslot.

### `school_eLearning`

Extends existing models only. When adding XML, list it in `custom/school_eLearning/__manifest__.py` in dependency order. Update [`school_eLearning/document/update_auid.md`](../../school_eLearning/document/update_auid.md) when class-section eLearning behavior changes.

| File | Extends | What it adds |
|---|---|---|
| `models/slide_channel.py` | `slide.channel` | `subject_id`, `teacher_id`, `class_section_id`, `section_student_count`. Onchange keeps subject, teacher, and section consistent. Constraint rejects mismatched links. |
| `models/class_section.py` | `university.class.section` | `slide_channel_ids`, count, `action_view_slide_channels()`. Writing `teacher_id` or `subject_id` pushes those values onto linked channels. |
| `models/subject.py` | `university.subject` | Course list, count, and action. |
| `models/teacher.py` | `university.teacher` | Courses taught, count, and action. |
| `models/student.py` | `university.student` | Courses reached through `enrolled` section enrollments. |
| `models/enrollment.py` | `university.enrollment` | On confirm/enroll, adds the student partner to the section channels via `slide.channel._action_add_members`. Drop, withdraw, section change, and unlink remove that membership when no other active enrollment still needs it. |
| `controllers/main.py` | `website_slides` controller | Subclass exists; no route overrides yet. |
| `tests/test_enrollment_sync.py` | — | Enrollment ↔ channel membership. |

Views: `slide_channel_views.xml`, `subject_views.xml`, `class_section_views.xml`, `teacher_views.xml`, `student_views.xml`.

### `school_employees`

- `university.teacher.employee_id` ↔ `hr.employee.teacher_id`.
- Creating a teacher calls `_ensure_employee()` unless context `skip_employee_sync` is set. Matching an existing employee uses `work_email`.
- Synced teacher fields: `name`, `title`, `position`, `email`, `phone`, `image_1920`, `active`. Employee side mirrors name, work email, work phone, image, and active. Context keys `school_employees_from_teacher` and `school_employees_from_employee` stop the sync loop.
- `post_init_hook` creates employees for teachers that have no `employee_id`.
- Views: employee form, teacher form, menu.

### `school_public_holiday`

Owns `public.holiday` (`mail.thread`) and `school.holiday.import.log`. A holiday has Khmer name, date range, academic year, computed term, status (`upcoming` / `ongoing` / `past`), and an optional linked `university.notice.board`. `date_start` / `date_end` are import aliases of `date_from` / `date_to`.

Extends:

- `university.timetable.slot` — `on_holiday`, `allow_on_holiday`, override reason, cancel reason.
- `university.timetable.generation.wizard` — `skip_public_holidays` (default True) fills `_get_excluded_dates`.
- `university.holiday`, `university.academic.year`, `university.class.section`, `university.exam`, `university.attendance.session`, `university.attendance`, `university.staff.attendance`, `university.notice.board`, `school.dashboard`.

Wizards: `wizard.import.public.holiday` (+ line), `wizard.reschedule.session`. Data: `data/holiday/cambodia_holidays.xml`, `public_holiday_data.xml`. Backend assets patch the schedule and calendar side panel. Tests: `tests/holiday/`.

### `school_purchase`

Owns `university.book.requirement` (per section, subject, textbook product, vendor, free stock, purchase qty, linked PO line). States: `draft`, `ready`, `rfq`, `done`.

Extends:

- `university.class.section` — enrollment deadline, book KPIs, `action_compute_book_requirements`, `action_create_book_purchase`, `action_close_enrollment_for_books`. Purchase quantity is required quantity minus free stock.
- `university.subject` and `university.enrollment` — book-need helpers used by that computation.
- `purchase.order` — `class_section_id` plus class enrollment counts. RFQs are draft and grouped by vendor.

`pre_init_hook` deletes orphan `school_management` XML IDs that used to define the book-purchase UI (`view_purchase_order_form_inherit_class_book` and the related class/subject/enrollment views, action, and menu). Book-purchase UI now lives in this addon: `views/procurement/class_book_purchase_views.xml`, `views/procurement/book_requirement_views.xml`. Security: `security/procurement/`. Tests: `tests/procurement/test_book_procurement.py`.

### `school_website`

Public controllers (`auth='public'`, `website=True`):

| Route | Controller |
|---|---|
| `/courses`, `/courses/degree/<degree_type>`, `/courses/<program_id>` | `controllers/academic/courses.py` |
| `/admission/apply`, `/admission/thank-you` | `controllers/admission/admission.py` |
| `/events`, `/events/category/<notice_type>` | `controllers/dashboard/events.py` |
| `/jobs`, `/aboutus`, `/about`, `/contact` | `controllers/core/main.py` |

Extends `website`, `website.menu`, `website.visitor`, `chatbot.script`, `chatbot.script.step`, `discuss.channel`, and `res.config.settings`. `chatbot.script.use_ai` sends visitor text to OpenAI, Google Gemini, or OpenRouter. The key is the bot's `ai_api_key`, else `api_key` in `odoo.conf`, the `API_KEY` environment variable, or Website Settings. Frontend JS `chatbot_ai_patch.js` is in `web.assets_frontend`, `im_livechat.assets_embed_core`, and `mail.assets_public`.

### Notes / gotchas (Odoo 19 specifics)

- Kanban templates use `t-name="card"` (renamed from `kanban-box`).
- Kanban images use `<field name="image_1920" widget="image" .../>`. The legacy `kanban_image()` helper was removed.
- `<group>` inside a `<search>` view does not accept `expand` or `string`.
- Manifest `data` must list every XML file, including `views/menu_views.xml`.
- `<i class="fa-...">` icons need a `title` attribute.
- Closed academic years are locked unless `allow_closed_year_write` is in the context and the caller passes `can_maintain_closed_year_records`.
- `school_purchase` must be upgraded after removing book-purchase XML from `school_management`; the pre-init hook only cleans the known orphan XML IDs.
- `school_public_holiday/wizard/holiday/public_holiday_import_wizard_views.xml` is an empty compatibility stub. The import wizard views are in `holiday_import_wizard_views.xml`.

## External References

- [Odoo Documentation](https://www.odoo.com/documentation/master)
- [Developer Tutorials](https://www.odoo.com/documentation/master/developer/howtos.html)
- [Coding Guidelines](https://www.odoo.com/documentation/latest/contributing/development/coding_guidelines.html)
- [CONTRIBUTING.md](../../../CONTRIBUTING.md)
- [`local_configuration_guide.md`](local_configuration_guide.md) — install/upgrade/verify the addon; use `start_odoo.ps1` to launch Odoo with wkhtmltopdf on `PATH`.

```
                                 ┌──────────────────────────────────────────────┐
                                 │       University Management System           │
                                 │        (Simplified Scope Illustration)       │
                                 └──────────────────────┬───────────────────────┘
                                                        │
          ┌───────────────────────────┬─────────────────┴─────────────┬───────────────────────────┐
          ▼                           ▼                               ▼                           ▼
┌──────────────────┐        ┌──────────────────┐            ┌──────────────────┐        ┌──────────────────┐
│  Administrator   │        │Head of Department│            │ Teacher/Advisor  │        │     Student      │
│(Global Authority)│        │(Dept Scoped Org) │            │ (Advisees/Teach) │        │ (Personal Scope) │
├──────────────────┤        ├──────────────────┤            ├──────────────────┤        ├──────────────────┤
│• Global KPI view │        │• Managed Dept only│            │• Advisees + class│        │• Own profile &   │
│• All depts/facs  │        │• Assign advisors │            │  sections only   │          metrics (GPA,    │
│• All teachers/   │        │  within dept     │            │• Advising notes &│          attendance %,    │
│  students        │        │• Dept risk/GPA/  │            │  interventions   │          standing)        │
│• Configure risk  │        │  attendance trend│            │• Private notes   │        │• Assigned advisor│
│  thresholds      │        │• No unrelated    │            │  confidential    │        │• Shared follow-up│
│• Closed-year     │        │  dept access     │            │• Zero fee access │          actions only     │
│  writes need the │        │                  │            │                  │        │                  │
│  context grant   │        │                  │            │                  │        │                  │
└──────────────────┘        └──────────────────┘            └──────────────────┘        └──────────────────┘
```
