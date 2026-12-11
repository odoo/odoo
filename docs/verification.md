# Release verification — 2026-12-01 UTC

Verified on the actual local Odoo **19.0** source revision
`aa255c890a231708f4b16a467edf9a8235b0020a`, Python 3.12 and PostgreSQL 16.16.
Odoo core files were not modified. The release contains ten native custom addons.

| Check | Executed result | Evidence in workspace / release archive |
|---|---|---|
| Clean installation on a newly created database | All ten MG addons installed; **43 test methods, 0 failures, 0 errors**, exit 0 | `.runtime/clean-release-install.log` / `verification/clean-release-install.log` |
| Upgrade of all ten MG addons | **43 test methods, 0 failures, 0 errors**, exit 0 | `.runtime/release-tests.log` / `verification/release-tests.log` |
| Two independent PostgreSQL connections | Concurrent vessel reservation blocked by native lock; overlapping reservation rejected after first commit; passed | `.runtime/concurrency.json` / `verification/concurrency.json` |
| Arabic catalog import | All ten catalogs imported; nine menu/action and four workflow selection assertions passed | `.runtime/localization-full-import-check.log` / `verification/localization-full-import-check.log` |
| Static addon validation | 10 modules, 57 Python files, 22 XML files, 60 ACL rows, 10 PO catalogs; **0 errors**, 2 reviewed warnings | `.runtime/static-check.json` / `verification/static-check.json` |

Odoo's per-module statistics also count fixture setup/teardown; the test-result summary reports **43 actual test methods**, not the sum of those per-module counters. These cover shipments/containers, maritime, transport, accounting, integration and cross-domain approval governance. No claim is made that this covers all cases in the master specification.

## Reproduction

Run from the full Odoo repository root with the configured isolated development PostgreSQL container:

```bash
MG_DB_NAME=mg_logistics_release_test bash scripts/runtime_odoo.sh \
  -i mg_logistics_suite --without-demo=True --test-enable \
  --test-tags '/mg_logistics_suite,/mg_shipment,/mg_container,/mg_vessel,/mg_voyage,/mg_land_transport,/mg_logistics_accounting,/mg_logistics_integration' \
  --http-port=18070 --no-http --stop-after-init

bash scripts/runtime_odoo.sh \
  -u mg_logistics_suite,mg_logistics_core,mg_logistics_approval,mg_shipment,mg_container,mg_vessel,mg_voyage,mg_land_transport,mg_logistics_accounting,mg_logistics_integration \
  --without-demo=True --test-enable \
  --test-tags '/mg_logistics_suite,/mg_shipment,/mg_container,/mg_vessel,/mg_voyage,/mg_land_transport,/mg_logistics_accounting,/mg_logistics_integration' \
  --http-port=18069 --no-http --stop-after-init

.venv/bin/python scripts/check_concurrency.py --report .runtime/concurrency.json
python3 scripts/check_addons.py --report .runtime/static-check.json --graph docs/dependencies.mmd
```

A clean-install reproduction requires a **new empty database name**, not reusing an already installed database. Localhost DB access requires the execution environment's network permission. Test mode can start Odoo HTTP services even with `--no-http`; use different unoccupied test ports for concurrent runs.

## Reviewed warnings and limits

The static checker flags `mg.container.type` because ISO container type reference data is intentionally global and has no company field. It also flags the profitability selection wizard: it is a transient, owner-scoped model with accounting-only ACLs and explicit enabled-company checks before reporting. Four inherited related company fields in transport emit harmless redundant-default warnings in Odoo; company isolation tests pass. These warnings are not reported as test failures.

The concurrency test uses distinct physical PostgreSQL backend connections and committed fixtures in a uniquely named test company. It deletes its own operational fixtures using ORM workflows, preserves append-only audit events, and archives the evidence company. It verifies vessel reservations; it does **not** prove full TMS concurrency, sustained load, deadlock recovery or unimplemented budget commitment behavior.

Arabic assertions verify imported values and RTL language metadata, not screenshot-based mobile/RTL/PDF acceptance. No actual external provider connection, offline encrypted capture, bank execution, full authorization matrix penetration test, production backup/restore, performance certification, or upgrade from another Odoo major version was tested. See `scope.md` for all deferred capabilities.

Earlier failing/interrupted development runs are retained locally under `.runtime/` for investigation. Only the final successful release evidence is packaged. PostgreSQL and all records in these databases are development fixtures; no production system was accessed.
