# MG-SP05 actual verification

Application source: `7699b8dc7de580bfff7d0e8d2247c50919ac4b4c` on feature/mg-mms19-sp05-voyage-control.
Review: [draft PR8](https://github.com/yalnajjar2/odoo1/pull/8), stacked on SP04.
Actual runtime: Odoo19 Community common code, Python3.12, PostgreSQL16.16. Enterprise/Odoo.sh and owner UAT remain separate gates.

## Executed local gates

- Clean install281 and upgrade281 methods,0 failures/0 errors, every test-bearing addon in the real15-addon maritime closure.
- Full20-addon maritime+legacy regression311 methods,0/0. `scripts/sp05_mixed_validate.py` derives all suite/test dependencies and rejects reused fixture databases or changed source.
- Exact released-SP04 upgrade rehearsed248 source blobs and retained IDs, authority, executing departure, native commercial math and frozen private bytes.
- Separate physical PG backends verified reservation overlap rejection, half-open adjacency, actual execution exclusion beyond planned expiry and one filed report per UUID with unchanged receipt/authority/revision on exact retry.
-36 native forms (EN/AR, desktop/mobile) and2 Kanban, plus real independent approval, readiness/departure, sea-leg and port actions,76-byte native file upload/download/freeze, correction lineage, approved-estimate forecastv2 and administrative close/reopen. Zero page errors, RTL/LTR and no horizontal document overflow in the tested viewports.
- Native Odoo19 translation export/import covers341 unique SP05 sources. Static/traceability checks pass; they are additional checks, not substitutes for native tests.

Canonical15-addon SHA256: `3e6dc54ad553cf074f8264a1b450f50ac95fbcf6ee95d583c596a1c9df1eda1b`.
Mixed20-addon SHA256: `941f77e183dec98ef4e3c17f47d3287f323c59c023d91afab8454441dc54c820`.
All proof reports are in docs/evidence/sp05-*.json; actual native install/upgrade/mixed logs are included in the local release archive's verification folder. The packager independently checks source fingerprints, nonempty Odoo summaries, all selected test modules, proof success and per-entry archive hashes.

## Reproduction

Run `bash scripts/sp05_validate.sh` with a NEW disposable MG_DB_NAME matching mg_*test*.
Run `.venv/bin/python scripts/sp05_mixed_validate.py --database mg_mms_sp05_mixed_test_<unique>` for cumulative clean regression.
Run `scripts/sp05_preservation.py` on a NEW mg_mms_sp05_preservation_test_* database, then `scripts/sp05_concurrency.py --database <installed_disposable_db>`.
Seed a separate installed test DB with `scripts/sp05_ui_seed.py`, start Odoo on loopback with native rtlcss on PATH, run `node scripts/sp05_ui_smoke.mjs <private_fixture_json>`, then run the seed cleanup command. Never publish the private fixture/password file.
Build `scripts/sp05_package.py --evidence` only after all required local reports match the frozen sources.

## Acceptance limits

The checks cover the stated operational slice and common-code compatibility. They do not certify Enterprise/Odoo.sh, owner UAT, all browsers/accessibility, maritime technical/legal decisions, financial budget availability/closing, bunker valuation or a complete offline client. Broader requirements12-003/13-001 remain In Progress and ship-to-shore13-002 remains Not Implemented. The released model remains mg.voyage.cargo for allocations; no shadow alias/table was added.

## Remote CI

All five workflows passed on35f2b23188355747dbb73a0d744f43df86b1f06b. SP02–SP05 each executed311 install/311 upgrade methods with0 failures/0 errors on the actual20-addon/18-test-module closure. Foundation executed62/62 and preserved existing values. SP05 physical races passed against the same15-addon source hash. Actual run/job URLs and summaries: [CI evidence](evidence/sp05-ci-result.json). The validation-count correction changed tooling only, with no addon-source changes.
