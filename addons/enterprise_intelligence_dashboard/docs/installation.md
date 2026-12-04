# Odoo.sh staging installation and rollback

This guide is a procedure, not evidence of deployment. No production installation or production approval is implied.

This is a **Python server addon**, not an Apps ZIP-importable data module. Use Git deployment on Odoo.sh or an extracted server addons directory on-premise. The ZIP importer omits `data/files/*.json` and Python models; moving just the JSON does not make this addon importable. For the reported FileNotFoundError and exact Arabic instructions, see [Odoo.sh installation](odoo-sh-installation-ar.md).

## Prerequisites

1. Use Odoo 19 with the native Spreadsheet/Dashboards modules and the dependencies listed in this addon's `__manifest__.py` available on the addons path. Confirm the Enterprise license and source availability for any Enterprise-only dependencies in the target project.
2. Use a development branch and an Odoo.sh staging build with a sanitized backup or approved representative data. Take a restore point before installing/upgrading.
3. Review the manifest, security rules, generated workbook JSON and [scope matrix](scope.md). Confirm the desired finance definitions, active companies, currencies and native user groups.
4. Reference images must be supplied before exact visual acceptance. An empty database is not sufficient for accounting or performance acceptance.

## Install

1. Commit the extracted addon folder to a directory directly discoverable through the project's actual addons paths. A folder at repository root is suitable when that root is in the Odoo.sh user addons paths. This full-source checkout also exposes its nested addon through the tracked repository-root symlink. Do not assume recursive discovery or upload only the ZIP archive.
2. Push the development branch and let Odoo.sh build staging. Check dependency resolution and module import logs.
3. In staging, update the Apps list and install **Enterprise Intelligence Command Center** using technical name `enterprise_intelligence_dashboard`.
4. Assign EID roles and required native business permissions to test users. Select one active company and open the EID dashboard group.
5. Verify each of the seven workbooks, both languages, every live source, each supported filter, and native drill-through. Confirm empty sources show no fabricated operational samples.
6. Re-run the suite and the financial/inventory reconciliation procedure described in [validation](validation.md). Record actual outcomes and screenshots.

For a controlled shell environment, adapt the existing project's database/configuration options rather than inventing credentials:

```sh
./odoo-bin -d STAGING_DB -i enterprise_intelligence_dashboard --stop-after-init --without-demo
./odoo-bin -d STAGING_DB --test-enable --test-tags /enterprise_intelligence_dashboard --stop-after-init
```

Run install before tests when dependencies or schema are not installed. Odoo.sh may use its own test/build options instead of these example commands.

## Upgrade and template changes

Inspect `noupdate` behavior in data XML before upgrading. EID templates are code-owned and loaded from their language-specific JSON on readonly requests; editing the stored snapshot is not a supported customization path. Change and regenerate the reviewed source templates instead. Native EID duplicates retain their governance markers, including when copy defaults try to remove them. They remain code-owned templates with the same role gate. Independently authored personal workbooks require their own access and scope review.

Generated definitions should be reproducible through the tracked generator. Regenerate only on a development branch and inspect JSON diffs before deploying.

## Acceptance and production

Production promotion requires approved test results, finance/stock reconciliation, actual-role security checks, measured performance at representative scale and user acceptance. The module's presence in staging does not establish readiness for the full original scope.

## Rollback

- Prefer restoring the staging/production restore point according to the existing project policy if installation or an upgrade changes unexpected data.
- A code rollback alone does not reverse installed module records or schema. Check native module uninstall dependencies before uninstalling.
- The addon does not own sales invoices, payments, quants or purchase orders and must not delete business records in a rollback.
- Restore access configuration and previously backed-up custom workbooks as needed, then verify native sources and EID menus again.
