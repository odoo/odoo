# SP08 claim lifecycle recovery

Status: In Progress — implementation not verified.

Base: `0fa37e3209d2564047fc7572c7ce22a6cde746bd` (released reviewed-laytime subset). The execution environment failed and restored an older checkout. Unpublished local lifecycle commit `311fc325187` was not recoverable from the checkout or GitHub. This branch reconstructs that work; historical test counts and fingerprints are not evidence for this new source.

The reconstruction adds separately approved commercial agreements, immutable claim events, association with existing native posted invoices/bills, native reconciliation checks, accounting correction/reopen controls and scoped deadline activities. It does not create or post accounting entries, issue payments, certify bank execution, send claims to counterparties, or implement the full SP08 acceptance scope. Native Odoo installation/upgrade, negative authorization, accounting, concurrency and browser verification remain required. Enterprise/Odoo.sh validation and owner UAT remain outstanding.

No production database or default branch is changed. Do not merge or deploy based on historical laytime-subset evidence.

## Current verification plan

Twenty-five native TransactionCase methods cover receivable/payable lifecycles, waiver exposure, independent approvals, hidden native invoices, company/vessel history, immutable snapshots, forged cached residuals, native partial/full reconciliation finality, no-op compatibility, explicit time-bar activities, batch agreement versions and native Form creation. These methods are newly authored and have not run at this checkpoint. The existing CI runs both maritime and mixed native clean installation/upgrade, retained calculation races and released-SP07 preservation. Physical claim races, bilingual browser workflows, exact released-SP08 upgrade preservation and Enterprise acceptance remain outstanding.

## First reconstructed-source CI result

GitHub Actions run `49697816712`, source commit `54eaac7e4e7249738a83c0210eabc31afbed2b20`, executed 445 native maritime clean-install test methods on source fingerprint `3c98f1ca60ec90b6a4057bee94f58c025de0591a3d9fca98002a9a7ee1e4c975`: zero assertion failures and two errors. Both errors came from passing exception tuples to Odoo TransactionCase.assertRaises, whose native implementation accepts a single exception class. The assertions now target AccessError for self-approval and psycopg2.IntegrityError for duplicate aggregate identity. This failed run is not successful validation; installation/upgrade must be repeated on corrected source. Foundation static CI passed. All other CI failures must be rechecked after this correction.

The target branch also advanced to `acd5e2721c5b45448a6e381756f2855222670c31` through an upstream Odoo19 merge. That merge changes vendor source only; custom add-ons and project documents are unchanged. Incorporate the upstream base without editing core; new CI must test the updated core.

PR14 was owner-merged as `2bb6551282fe337f918d054744fd68f1da281789` before the failed CI gates were repaired. Continue on a fresh feature branch from that actual target; the merge does not change the phase from In Progress or constitute Enterprise/UAT acceptance.

## SP08 claim native verification and remaining gates

Corrected source `d649dfba11eacfffc9573594f4fc3b035b37d91f` passed GitHub Actions `49737806585`: maritime 445 clean +445 upgrade on fingerprint `e0016a32ca1890245285547799873e47fa35aa08e254b1d2a5b5aa3c1ea8e7cf`; mixed 476 clean +476 upgrade on `b657495751f1cb0ff8d76ecd2cf244804946c13218aafdd0f7a1f40f14059078`. All 25 new claim native methods passed. Retained five calculation/source races and exact SP07 preservation passed. These results verify that source only.

Followup adds six physical claim/accounting races, eight native EN/AR desktop/mobile receivable/payable workflows, additional Arabic terms and exact released-SP08 calculation/authority preservation. **In Progress / Implemented — Not Verified** until these additions execute on their new source fingerprint. Phase acceptance, Enterprise/Odoo.sh, owner UAT and production migration remain distinct. PR15 was owner-merged as `460f5c1ab6addf93b3e9e8c48487ec983a4c8b10`; no agent merge or production deployment occurred.
