# MG-SP08 reviewed contractual laytime — verification

2026-12-14. **Verified** for this stated common-code subset. The complete SP08
claims phase is **In Progress**. No owner UAT is Accepted. Licensed Enterprise,
Odoo.sh and approved production release remain separate gates.

Application commit `bbc4cacbccae856bd419c3c948807233a9d21db7`; the subsequent
merge of owner-merged PR11 adds no application differences. The followup retains
these exact source bytes:

- 19-addon maritime SHA256 `faec1186c58a6744ccb225889f6876cbbdea036ff011e3cbb13afe17d1f2a361`.
- 24-addon mixed SHA256 `3737d431bada8ed1843c0deb0c49ed4e1b23b117b0388a559d96226b9e411785`.

| Actual gate | Result |
|---|---|
| [Native maritime](evidence/sp08-maritime-validation.json) |420 clean installation /420 upgrade methods;0 failures/errors, all test-bearing modules executed |
| [Native compatibility](evidence/sp08-mixed-validation.json) |451 clean /451 upgrade methods across24 addons;0 failures/errors |
| [Physical concurrency](evidence/sp08-concurrency.json) |Five actual distinct PostgreSQL connections: duplicate calculation, stale submitted child, competing successor, first voyage anchor and first port anchor |
| [Released-source preservation](evidence/sp08-preservation.json) |334 verified SP07 Git blobs; actual old native workflows and approved agency/PDA/issued PDF upgraded while IDs, snapshots, clocks, stored bytes and shipment projection remain exact |
| [Bilingual browser](evidence/sp08-ui.json) |Four actual native EN/AR desktop/mobile calculation/result/independent-review scenarios;0 page errors, preserved sealed hashes,0 new financial/stock transactions |
| [Native PO/traceability](evidence/sp08-traceability.json) |Actual Odoo19 translation importer and executable references pass |
| [Static](evidence/sp08-static.json) |0 errors;2 retained heuristic warnings unrelated to this subset |

The27 new native methods comprise13 independent engine examples and14 ORM
workflows. The cases cover calendar/phase exceptions, fractional expiry,
reversible versus independent allowance, weekend working/all-time-saved,
notional-expiry audit, DST ambiguity and invalid financial/time inputs.
Native workflows use a genuinely activated vessel agreement and fixed charter
fixture, immutable filed NOR/SOF/handling events and independent ordinary actors.
No authority/rate/calendar is installed as an operative production policy.

Physical races use committed synthetic fixtures, distinct backends, actual row
locks and stale snapshots. Duplicate calculation retries return the same result;
submitted terms, one-successor lineage and first source anchors fail closed.
No race is simulated by sequential assertions alone. Synthetic statements and
fixture accounts/company are archived; private credentials are removed.

Browser drafts/source facts were API-prepared. Calculation, result drilldown,
submission and independent approval were performed in the native web client.
The source hash remains the same before/after. A separate native Form test
checks new-record creation. This is not full claims business-owner acceptance.
Shared inherited status labels may still display English in Arabic; full
linguistic/editorial acceptance is pending.

The previous-source rehearsal installed the exact18-addon SP07 source from
`a601dc7cc53c9413161aab9c1cb1a0c2eb089abf`, tree
`4f6f77f8ec0cf2f4c39a05317096a946fb1c3e1c`. It seeded real old independent
approvals and issued canonical PDF bytes before loading current addons. It
preserved those bytes and denied an overwrite after upgrade; it manufactured
no laytime calculations, claims or accounting transactions for old records.

## Remaining boundary

The delivered model is an independently reviewed contractual calculation.
Full Estimated→Prepared→Submitted→Disputed→Agreed→Accounting Recognition→
Settled→Closed claims, time-bar escalation, deadfreight/off-hire and other
non-laytime dispute types remain Not Implemented. No calculation or approval
creates invoices, stock movements, payments or a parallel ledger. Inter-port
gaps and extra shifts are not automatically counted; notice hours are elapsed.

PR11 was owner-merged at initialfb300430 before the followup fixes. The current
followup adds source anchoring and working native Arabic translation references;
those fixes require their own review. No merge/deployment is performed by the
agent. Actual remote CI was read back: all eight workflows passed on
`58a3f1fb6fffe3cf4a8d5b1a9aedb9e264aac369`. SP08 run49392762363 independently
repeated420/420 maritime,451/451 mixed, five physical races and real SP07 PDF
preservation. [Downloaded-job evidence](evidence/sp08-ci-result.json) binds the
same application fingerprints. Documentation-only followups retain those bytes. See [design](sp08_design.md), [status](26_IMPLEMENTATION_STATUS.md)
and [limitations](28_KNOWN_LIMITATIONS.md).


Review [PR12](https://github.com/yalnajjar2/odoo1/pull/12). No owner acceptance or production deployment is inferred.

PR12 was merged into19.0 as46cffd83719. This is a source merge, not Enterprise/Odoo.sh or production deployment acceptance.
