# 29 · MG-MMS19 MG-SP00 / MG-SP01 release notes

Date: 2026-12-02. Platform target: Odoo19 Enterprise / Odoo.sh.
Local verification platform: actual Odoo19 Community source, Python3.12,
PostgreSQL16.16. Production acceptance: not performed.

## Changes

- Adopted maritime product name and staged requirements without discarding
  earlier working model identities.
- Added a separate maritime profile and foundation master-data extensions.
- Added explicit role foundation and a scoped native OWL control center.
- Added thirty numbered technical/operating documents, an indexed requirement
  register, primary-source benchmarking and architecture decisions.
- Added assessment, development validation, migration/deployment preparation,
  backup/recovery procedure and source-only package generation.

## Compatibility and installation

Existing `mg.vessel`, `mg.voyage`, `mg.shipment`, `mg.location`, approval and
audit identities remain. The new profile does not uninstall existing logistics
applications or migrate financial records silently. It excludes land/container
and the old land-coupled accounting dependency. No charts, entities, currencies,
ships or authority policies are seeded as production facts.

Install/upgrade only on development or a restored staging copy first. Review
`20_DATA_MIGRATION.md` and `21_DEPLOYMENT_GUIDE.md`. Do not change the production
branch or connect production merely because common-code tests passed.

## Verification

Final run results, exact test counts and artifact paths are recorded in
`26_IMPLEMENTATION_STATUS.md`; full test strategy and UAT remain separate.
Enterprise/Odoo.sh acceptance is Blocked by unavailable licensed source/project
access. Full MG-SP02–20 capabilities remain outside this release and are listed
in the backlog and limitations; no customer acceptance is asserted.

Final local results: clean 34/0/0, final maritime upgrade 34/0/0, legacy compatibility 64/0/0.
Four actual Chromium language/viewport scenarios passed; screenshots and a
structured report are in `docs/evidence/`. Backup/restore and committed-fixture
preservation passed within their explicitly stated local scopes. No Enterprise
build or Odoo.sh release was executed.

Code review: [draft PR1](https://github.com/yalnajjar2/odoo1/pull/1), feature branch to19.0. Remote workflow status is independent of the completed local evidence; no production merge or deployment has been performed.
