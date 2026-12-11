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
