# MG-SP05 · Increment 01 — operational reports and voyage types

Status: In Progress; new code is Implemented — Not Verified until actual Odoo CI completes.
Baseline: SP04 (45858a60661af9eb77f5919a00ddfddc344c3e30). No changes to core or production.

## Refined scope before implementation
- MG-REQ-12-001: retain existing lifecycle, reservation and tests; concurrent reservation regression remains to be rerun.
- MG-REQ-12-002: first deliver voyage classification on existing mg.voyage and include it in approval material fields. Independent leg/port clocks, port-call state history and type-specific readiness are follow-up work.
- MG-REQ-12-003: separate versioned budget/forecast/readiness/closure records remain unimplemented. Report forecast ETA is evidence only and does not replace these records or modify approved voyage dates.
- MG-REQ-13-001: extend existing mg.voyage.noon.report without renaming records or removing uniqueness. Preserve the historical noon default and enforce typed required data for departure, arrival, loading, discharge, delay, in-port, bunkering, sea passage and technical reports. Event types and clocks are checked on linked reports; no implicit stock/accounting posting.

## Verification
Nine Odoo TransactionCase tests cover classification/legacy compatibility, matching event, cross-voyage link and chronology, linked-clock write guard, typed payload, quantities/forecast, and context defaults. Run existing cumulative SP04 clean/upgrade and mixed regression on disposable Community19 database. The SP05 CI reuses the existing regression script. Inspect actual logs; no execution is claimed by adding these tests.

## Remaining
Independent planned port calls and leg clocks, append-only correction/version history, concurrency verification for linked clocks, restricted-user/multi-company regressions specifically for new fields, operational readiness for ballast/positioning, complete weather/technical validation, immutable readiness/exception records, explicit forecast/budget/close revisions, bilingual UI acceptance, licensed Enterprise/Odoo.sh development and owner UAT. No production deployment or phase completion claimed.

## CI failure and corrective action — 2026-12-08

Initial cumulative CI [run 48069762943](https://github.com/yalnajjar2/odoo1/actions/runs/48069762943) reported 0 failed, 1 error of 255 tests; foundation [run 48069762928](https://github.com/yalnajjar2/odoo1/actions/runs/48069762928) also failed. The archived Odoo installation log establishes that TestSP05Reports.setUpClass reused a values dictionary mutated by the native approval create method. The second voyage creation correctly rejected protected approval fields. Correct the fixture using independent dict copies; do not weaken production approval protection. Add positive payload and rejected-write regression cases and expose failure diagnostics in CI. Rerun required; no successful SP05 execution is inferred.

The original review request #6 was closed by the account owner. Preserve its state; CI now also runs on pushes to this exact development branch. No merge or deployment is triggered by these workflows.
