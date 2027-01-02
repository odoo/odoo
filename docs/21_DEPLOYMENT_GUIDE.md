# MG-MMS 19 deployment guide

## Target and present evidence

Target platform: **Odoo 19 Enterprise on Odoo.sh**. Current local checkout is the
actual **Odoo 19 Community** fork at revision
`aa255c890a231708f4b16a467edf9a8235b0020a`. Licensed Enterprise addons and Odoo.sh
project access were not supplied. Local installation results must not be called
Enterprise/Odoo.sh certification; that acceptance remains **Blocked**.

Odoo's official Odoo.sh documentation describes GitHub-backed projects, branches,
builds and the development/staging/production workflow. Use the current official
[Odoo 19 Odoo.sh documentation](https://www.odoo.com/documentation/19.0/administration/odoo_sh.html)
and the authorized project's actual settings when establishing the target.

## Repository layout

- Custom maritime addons: `custom_addons/`.
- Shared compatible existing addons remain in place; the new suite manifest
  determines its actual dependency closure.
- `scripts/mms_assess.py`: safe source/edition assessment.
- `scripts/sp06_validate.sh`: current guarded clean/upgrade test entry point; prior phase validators retain their own reproducible scopes.
- `.github/workflows/mg-mms-sp06.yml`: current Community-source CI; retained phase/foundation workflows provide cumulative compatibility checks; none deploys.
- `deployment/release-checklist.md`: evidence gates for release.
- `migration/`: preservation policy and future versioned migration instructions.

The supplied repository is a public fork containing upstream Community source.
Odoo.sh supplies its own Odoo/Enterprise runtime; custom project addons must be
discovered from repository subdirectories rather than used to overwrite that
runtime. Odoo.sh's supported project configuration and subscription must be
verified before linking the repository. The package excludes proprietary source,
databases, filestore, secrets and virtual environments.

## Development build

1. Use a feature branch and open a reviewable pull request against the approved
   integration branch. Do not update production directly.
2. Confirm source edition/version, addon manifests and dependency graph. Preserve
   existing model and XML IDs. Review CI artifacts and recorded test summaries.
3. Connect the authorized Odoo.sh project to the approved repository/branch using
   project administrator access. No project/production connection is performed by
   the local development scripts.
4. Configure Odoo 19 and licensed Enterprise access through Odoo.sh. Do not commit
   subscription credentials, connection tokens or proprietary source to this
   public fork. Keep optional Enterprise integrations separated until verified.
5. Install `mg_maritime_suite` in the development database. Run real addon tests
   using the project's supported build/test configuration and inspect the log.
6. Record the Odoo.sh build URL, exact revisions, installed modules and outcome.

## Staging and UAT

Use an authorized isolated copy of the intended target. Before running workflows,
ensure the staging copy is neutralized: real outbound emails, banks, supplier/API
connectors, webhooks and scheduled external effects must be disabled or routed to
explicit test endpoints. Review both standard Odoo.sh neutralization and custom
integration jobs; do not assume that a staging label alone makes custom side
effects harmless.

Verify real Enterprise APIs for Assets, Documents, Sign, Payroll, Expenses,
Spreadsheet and any enabled optional bridges. Run installation, upgrade,
company/vessel access, attachment/report, workflow and localization tests. Carry
out the UAT scenarios with process owners and classify each outcome using the
approved statuses. No acceptance may be inferred from the number of modules.

## Production promotion

Production is a separate approval boundary. Before promotion, obtain the approved
release/build, UAT sign-off, company policies, localization review, active backup,
restore evidence and a target-specific rollback plan. Record who may prepare,
review, approve, execute and reconcile the release. Do not connect to or alter
production based on routine development authorization.

After an authorized promotion, verify registry startup, installed module versions,
scheduled jobs, security, source-linked reports and a limited approved smoke
workflow. Monitor errors and integration queues. Re-enable externally effective
connectors only under the release plan, using securely supplied credentials.

## Local reproduction

From the full supplied checkout, create `.venv` with `scripts/runtime_setup.py` and
start the existing loopback development PostgreSQL helper if necessary. Run:

```bash
MG_DB_NAME=mg_mms_sp03_test MG_TEST_HTTP_PORT=18083 \
  bash scripts/sp03_validate.sh
```

Use a new database name for clean-install evidence. The development PostgreSQL
helper uses local fixture authentication and is not a production configuration.
Do not copy it to an Odoo.sh or public server deployment.

## SP01 to SP02 upgrade gate

Use a restored, isolated database with a matching filestore and record the
previous custom-addon source revision/package. Upgrade the entire changed
maritime closure through `sp02_validate.sh` in explicit upgrade mode only on a
guarded disposable local test copy, or the target's supported Odoo upgrade
mechanism in authorized staging. Do not interpret a new-suite installation alone
as an upgrade of already-installed shared dependencies.

Review `mg_logistics_approval`, `mg_maritime_governance`, `mg_maritime_security`,
`mg_maritime_audit`, `mg_maritime_suite` and any changed domain anchors as one
reviewed release. The suite adds security/audit without uninstalling old addons.
Confirm preserved source/XML IDs, values/history and operational timestamps.
New requests and decisions are additive evidence; there is no fabricated
historical approval backfill.

An old approved/ongoing voyage without a SP02 immutable request fails closed
when a new validity check consumes its authority. An explicit governance officer
uses **Request Reapproval**; the current route makes independent decisions while
the voyage keeps its operational state. Rejection does not return it to planning.
Safety suspension remains available. Financial review/close require valid new
authority. Plan this review with operations before the staging rollout.

Review static vessel assignments and explicit restricted/fleet-wide groups,
including all accumulated roles. Existing public/token evidence must still be
inaccessible outside source scope after upgrade; do not publish new maritime
evidence. Check certificate-bound file hashes. Inspect security audit and
scheduled expiry/escalation jobs without enabling provider side effects.

The evidence package binds executed validation to a SHA-256 custom-addon source
fingerprint. Any addon edit after validation requires a new relevant validation
run before `scripts/sp02_package.py --evidence` can produce a release package.
Packaging is not an installation or production promotion.

## SP02 to SP03 upgrade gate

Preserve the reviewed SP02 source and matching database/filestore backup. On an
isolated restored copy, upgrade the complete changed maritime dependency closure
and install `mg_vessel_management` through the suite. Do not uninstall existing
vessel, voyage, approval or security addons. Model/XML identities, operational
states, approval snapshots and legacy evidence must survive the additive upgrade.

For an already-existing guarded local test database, select explicit upgrade mode:

```bash
MG_DB_NAME=mg_mms_sp03_upgrade_test SP03_VALIDATION_MODE=upgrade \
  MG_TEST_HTTP_PORT=18083 bash scripts/sp03_validate.sh
```

The database must already exist in this mode; use a new disposable name and omit
`SP03_VALIDATION_MODE` for clean installation. The script's actual dependency
plan and executed test-bearing modules are authoritative. Full target-platform
upgrade evidence belongs in `26_IMPLEMENTATION_STATUS.md`; these commands do
not connect to production or verify Enterprise by themselves.

Configure the Agreement Manager role, enabled companies and vessel assignments
explicitly. Configure an approved company policy for the `mg.vessel.agreement`
source model. No contract, legal party, allocation, production authority band or
operational company is supplied as data. Confirm all-vessels access on shared
contracts and their approval/evidence records, including accumulated privileges.

Before rollout, rehearse an existing vessel's real native drill-downs and the
complete agreement path: prepare, independent approval, manager activation,
amendment draft, independent approval, explicit cutover and as-of responsibility
resolution. Compare prior term/snapshot/file hashes and stable IDs. Missing or
ambiguous applicable responsibilities must stop allocation rather than pick a
visible record. The matrix creates no invoices, payments or ledger balances.

Use `scripts/sp03_package.py --evidence` only after the coordinated current-source
run. It rejects a tested-addon fingerprint mismatch and includes release evidence
without private runtime fixtures, tokens, database or filestore copies. Archive
integrity is not installation, owner acceptance or production authorization.

## Rollback

Never assume reverting a Git commit reverses migrated data. Follow the reviewed
previous-build plus matching backup/filestore recovery procedure, considering any
transactions written after deployment. See `20_DATA_MIGRATION.md` and
`25_BACKUP_RECOVERY.md`. No production deployment or rollback was executed in
the current development phases.

SP03 adds a global MMSI uniqueness check. Inspect duplicate nonempty maritime
identities on the restored staging database before installing/upgrading. Resolve
any conflict through approved data stewardship; the upgrade does not silently
merge vessels, delete transactions or manufacture new marine identities. A
constraint failure is a blocked data-migration gate, not permission to discard
existing records.

## SP04 release commands

Use a feature branch and draft PR; install `mg_maritime_suite` to pull the14-addon maritime closure including native CRM/Sales dependencies. Local tests use Community19 common code. Run `MG_DB_NAME=mg_mms_sp04_test bash scripts/sp04_validate.sh`, then the concurrency/preservation harnesses and UI smoke as documented in the SP04 report. Package with `python3 scripts/sp04_package.py --evidence`. Enterprise build, Odoo.sh staging, owner UAT and independently approved production release remain separate gates.

## Local Arabic CSS prerequisite

The native Odoo RTL asset pipeline requires `rtlcss` on the Odoo process PATH.
The SP04 local rehearsal uses task-local rtlcss4.3.0 under
`.runtime/node-tools/node_modules/.bin`, installed with
`npm install --prefix .runtime/node-tools rtlcss@4.3.0`. Start the disposable UI
server with that directory prepended to PATH and `--http-interface=127.0.0.1`.
If RTL assets were generated before the converter was installed, regenerate
only the disposable database's cached `/web/assets/` RTL CSS attachments; do not
delete private maritime evidence. Odoo.sh/Enterprise must verify its own standard
runtime dependency before Arabic acceptance. This changes neither Odoo core nor
the product's translation direction.

## MG-SP05 build and review sequence

Install `mg_maritime_suite` on the feature branch to compose the 15-addon maritime closure including `mg_voyage_control`; do not add the land-dependent legacy suite to the product install. Use a new disposable database, for example `MG_DB_NAME=mg_mms_sp05_release_test bash scripts/sp05_validate.sh`. The harness tests actual clean install and upgrade and records selected modules/tags/source fingerprints. A distinct mixed-regression run selects both suites for compatibility testing only.

Run the SP05 physical-connection race, genuine prior-source preservation and native bilingual UI harnesses, then `python3 scripts/sp05_package.py --evidence`. Keep disposable account credentials and UI image captures local; published evidence must omit private state/secrets. Local UI binds loopback and includes task-local `rtlcss` on PATH for Arabic. Exact commands/results and artifact hashes belong to the final release report.

Review the draft PR and repeat installation/upgrade on licensed Enterprise19/Odoo.sh development/staging. Neither local Community tests nor a ZIP authorize production. Retain the database+filestore backup, rollback point, staged migration integrity checks and named owner UAT before independently approved production release.

## MG-SP06 local build and staging gates

Develop the additive cargo bridge on a feature branch over the retained SP05 source. Derive the actual custom-addon dependency closure from manifests; do not install future empty modules or import the legacy land suite into the maritime profile. The cargo bridge uses the native stock package-type model, not a second inventory application.

Run the phase-specific clean installation, upgrade, full retained-suite regression, actual released-source preservation and separate-connection concurrency harnesses against new disposable test databases. Root coordinates database ownership; do not seed or mutate a database while its test/upgrade process is running. Freeze addon bytes before final bilingual UI/proof runs and reject changed-source fingerprints or empty native test summaries. Scripts and evidence names are specified by the final root release record, not assumed from a preceding phase.

A successful Community19 build prepares a reviewable local artifact; it does not deploy Enterprise/Odoo.sh or production. Licensed source, development/staging access, approved UAT, backup/rollback rehearsal and a separate production authorization remain required. Respect the current remote-publication review boundary; an upload rejection is not permission to publish the same payload by another route.

Current local release commands use explicit disposable databases:

```bash
MG_DB_NAME=mg_mms_sp06_review_test bash scripts/sp06_validate.sh
.venv/bin/python scripts/sp06_concurrency.py --database mg_mms_sp06_review_test
.venv/bin/python scripts/sp06_preservation.py --database mg_mms_sp06_preservation_test_review
.venv/bin/python scripts/sp06_mixed_validate.py --database mg_mms_sp06_mixed_test_review
.venv/bin/python scripts/sp06_package.py --evidence
```

The mixed runner defaults to a NEW both-suite database; explicit `--mode upgrade`
can rehearse all21 addons on an existing disposable mixed profile. Product
installation remains the16-addon maritime closure. Package creation requires
actual final UI and log-backed proof as well; command presence alone is not
verification. The resulting `dist/mg-mms19-sp06.zip` contains custom sources and
review evidence for an existing Odoo19 runtime, not Odoo core or an Enterprise
licence. Validate the actual Odoo.sh addons layout against platform-supplied
standard modules before any independently approved target release.


## حزمة التثبيت المرحلي الحالية

دليل النشر العربي المعتمد لهذه الحزمة هو [دليل التثبيت](../deployment/INSTALL_AR.md). الحزمة dist/mg-mms19-staging.zip تضم الإضافات البحرية الحالية ووحدة الوقود الجزئية وبيان الملفات والبصمات. تستهدف بيئة تطوير أو اختبار، ولا تمثل إصدار إنتاج معتمد. معلومات المراحل السابقة أعلاه تاريخية؛ راجع [الحالة الشاملة](31_FULL_BRIEF_STATUS_AR.md) قبل التثبيت.
