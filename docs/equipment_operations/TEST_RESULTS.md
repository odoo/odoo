# Executed test evidence

Runtime: checked-out Odoo 19.0 at 82f6b4675db56be3328e5450885d823023339017,
Python 3.12.14, local PostgreSQL from pgserver 0.1.4, DB role eq_odoo.
Enterprise sources are not installed. This is NOT an Enterprise/Odoo.sh certification.

## EQ-SP02

- Fresh database eq_test, install with --without-demo, post-install tests: installation succeeded; 5 tests ran; initial result 1 failure (dynamic site rule cache).
- Fixed res.users site assignment invalidation of registry rule cache.
- Upgrade same database, re-run: **0 failed, 0 errors of 5 tests** (2026-12-11 14:49:39 UTC).
- Covered: managed equipment required setup, controlled status, deletion protection,
  immutable sequential meter values including backdated neighbors, role rejection,
  company and site record rules.
- Logs: /workspace/eq-phase2.log (initial), /workspace/eq-phase2-rerun.log (passing).
- Local foundation gate passed. Enterprise and end-to-end mobile acceptance remain open.

## EQ-SP03

- Upgrade and full module suite: **0 failed, 0 errors of 10 tests** at 14:55:04 UTC.
- Covered: independent approval, protected approval through context/defaults,
  request-to-order workflow, reservations, equipment/operator double booking,
  cancellation release, immutable assignment, expired qualifications,
  broken equipment, native open corrective maintenance, server role checks.
- Independent committed PostgreSQL transactions on disposable eq_concurrency:
  first attempt found FK lock-upgrade deadlock; replaced FOR UPDATE with
  FOR NO KEY UPDATE (compatible with FK KEY SHARE), retaining revision updates.
- Re-run on eq_concurrency2: **PASS**. One committed reservation; second transaction
  received serialization failure, retried once, then rejected overlapping reservation.
- Logs: /workspace/eq-phase3-rerun.log and /workspace/eq-concurrency2.log.
- Gantt deliberately not declared without web_gantt Enterprise validation.
  Native Calendar/List/Form dispatch views installed and XML-validated.

## EQ-SP04 (execution subset)

- Initial restricted-operator run: 3 access errors. Fixed source-request read scope
  for assigned operators and status-only elevated equipment writes after server
  authorization. No equipment master write permission was granted to operators.
- Upgrade suite at 15:00:21 UTC: **0 failed, 0 errors of 14 tests**.
- Real restricted operator creates/starts/pauses/resumes/finishes/submits a log;
  independent supervisor approves it and completes the order/request.
- Verified 1.5 productive hours + 0.5 waiting hours over a 2-hour interval,
  quantity 30 and productivity 20 per productive hour; unapproved output excluded.
- Verified downtime classification, start/end immutable meter evidence, actual
  overlap rejection, unauthorized early start, protected timestamps and segments.
- Log: /workspace/eq-phase4-rerun.log. Mobile/RTL rendering and independent shifts
  need further acceptance; this is a tested execution subset, not full phase sign-off.

## EQ-SP05 (stock issue and measured consumption subset)

- Native stock_maintenance auto-install exposed a location_id comodel collision.
  Renamed custom equipment field to operation_location_id; preserved the native
  stock location field and corrected all dependent rules/views/tests.
- Full upgrade suite at 15:05:02 UTC: **0 failed, 0 errors of 16 tests**.
- Actual stock transfer of 20 litres validated through native stock.move._action_done.
  Repeated create-transfer action returns the same picking. No measured-consumption
  record is fabricated from an issue. Missing equipment assignment is rejected.
- Consumption measurements have unique evidence, product/UoM-scoped rates and
  standard-rate alert activities; no accounting entry is created by this addon.
- Log: /workspace/eq-phase5-final.log. Purchase procurement, stock returns/net issue
  reports and battery lifecycle management remain outside this subset.

## EQ-SP06 (inspection and corrective maintenance subset)

- Full upgrade suite at 15:08:21 UTC: **0 failed, 0 errors of 18 tests**.
- A critical brake failure immediately blocks the equipment; dispatch and manual
  return-to-service fail. A native corrective maintenance request is created once.
  Release requires independent safety review, documented correction and completed
  linked maintenance. Reservation succeeds only after release.
- Checklist identity and severity are snapshots; callers cannot forge them or
  edit submitted results. Reported critical failures cannot be overwritten/deleted.
- Log: /workspace/eq-phase6-final.log. Condition-based maintenance, license expiry
  automation, incident/injury management and operating-hour MTBF/MTTR remain open.

## EQ-SP07 (commercial bridge)

- Commercial integration test at 15:12:35 UTC: **0 failed, 0 errors of 2 tests**.
- Approved 2 operating hours become one sale line at 100/hour, then a native
  invoice is posted for 200. Equipment and work order dimensions reach the journal
  line. Repeating preparation returns the same quotation; repeating invoicing
  is rejected by Odoo; altering sourced approved quantity is rejected.
- Internal operation without customer cannot generate external service sales.
- Rentals-in extend native PO lines with equipment, dates, minimum hours and
  fuel/maintenance responsibility; native purchasing/bills remain authoritative.
- Log: /workspace/eq-phase7-rerun.log. Tiered rates, automated rental overage,
  partial-log billing and canceled-allocation correction require later extensions.

## EQ-SP08 (posted cost allocations)

- Posted-cost and commercial suite: **0 failed, 0 errors of 4 tests**.
- A draft journal expense cannot be approved as actual cost. After native posting,
  a 60% share of a 100 expense produces 60 cost without creating any journal.
  Another 50% allocation is rejected; documented reversal frees that share.
- Operator/requester access to financial cost records is rejected by server ACLs.
- Estimates/standards remain separate from posted costs. Actual values use journal
  balance in company currency. Monetary aggregates reject mixed currencies unless
  grouped by currency/company; currency rounding cannot overallocate a source.
- Log: /workspace/eq-phase8-final.log. Enterprise asset book values and automated
  payroll/overhead allocation policies remain deployment-specific extensions.
