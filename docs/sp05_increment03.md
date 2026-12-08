# MG-SP05 · Increment 03 — execution and evidence

Baseline `a38dd6167e781b70ee10dd75a8daaac4e41a23fb` passed [foundation](https://github.com/yalnajjar2/odoo1/actions/runs/48074680254) and [cumulative SP05](https://github.com/yalnajjar2/odoo1/actions/runs/48074680641) CI.

This increment adds opt-in enhanced voyage control, independent leg clocks from immutable evidence, ordered connected leg readiness, ballast/positioning cargo handling, operational completion gate, and typed append-only records for budget, forecast, readiness, exception, financial review, administrative close and reopening. Actor, clock and revision are server-controlled. Forecasts do not amend approved plans. Budgets are planning snapshots, not approvals, commitments or a ledger. Existing voyages keep previous behavior until explicitly enabled during planning. A controlled executed voyage cannot be returned to draft by routine replan; a reviewed amendment process remains a separate requirement.

Company and vessel isolation extend to the new records. The revision update serializes operations on the same voyage; dedicated simultaneous-connection clock tests are still required. Five new test methods cover lifecycle, evidence immutability, forged evidence, readiness rejection and forecast chronology. New code remains unverified until actual CI succeeds.

Remaining acceptance: explicit budget approval, fuller report corrections/versioning and consequences, dedicated concurrency and cross-user tests, complete bilingual UI and upgrade from the actual prior source, Enterprise/Odoo.sh and owner UAT. Operational closure is not financial closing; SP15/16 remain responsible for accounting and budget control. No production deployment.

## Acceptance increment

Added four further regression methods (budget analytic links, close/reopen evidence, port clock history and completion gate, restricted-vessel access), Arabic translations for primary new screens, a real PostgreSQL two-connection reservation and leg-start race harness, and shared parent revision locking for report/event mutations. All new acceptance evidence is pending actual execution. Prior baseline ran 269 clean and 269 upgrade methods, zero failures/errors. Do not treat the candidate version as verified until the new logs are reviewed. Full translation review, report corrections and target deployment acceptance remain outstanding.

## Release candidate corrective action — 2026-12-08

CI runs 48085742942 and 48085743362 failed. The cumulative Odoo log showed two AccessErrors in the budget snapshot and close/reopen test fixtures: the test actor lacked the logistics manager role and the legacy accounting read role. Preserve all production controls. Test budget denial with a restricted operator, then authorized creation. Verify pure maritime close/reopen and legacy denial without posted P&L evidence separately; add a legacy accounting test with native draft then posted journal entries, proving closure and reopening history without bypassing the accounting gate. New CI and dedicated concurrency remain pending.

Verified baseline e4bd668: cumulative and foundation CI succeeded; 279 install and 279 upgrade methods, zero failures/errors. Both concurrency scripts passed. See `docs/sp05_acceptance.md` for remaining acceptance work.
