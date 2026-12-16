# SP08 claim lifecycle recovery

Status: In Progress — implementation not verified.

Base: `0fa37e3209d2564047fc7572c7ce22a6cde746bd` (released reviewed-laytime subset). The execution environment failed and restored an older checkout. Unpublished local lifecycle commit `311fc325187` was not recoverable from the checkout or GitHub. This branch reconstructs that work; historical test counts and fingerprints are not evidence for this new source.

The reconstruction adds separately approved commercial agreements, immutable claim events, association with existing native posted invoices/bills, native reconciliation checks, accounting correction/reopen controls and scoped deadline activities. It does not create or post accounting entries, issue payments, certify bank execution, send claims to counterparties, or implement the full SP08 acceptance scope. Native Odoo installation/upgrade, negative authorization, accounting, concurrency and browser verification remain required. Enterprise/Odoo.sh validation and owner UAT remain outstanding.

No production database or default branch is changed. Do not merge or deploy based on historical laytime-subset evidence.
