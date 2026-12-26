# MG-SP07 verification — 2026-12-13

Status: **Verified** for the stated Community19 common-code slice. Enterprise,
Odoo.sh and owner UAT remain Blocked. No production merge or database access.

Application commit `6b67390131a38c7ec403f10661394dcf91ff4e81` retains base
`6e90cf7ccdc26623fbbe9b0894df340c31d502f3` and existing identifiers.
18-addon SHA256 `4b4c78c170bb1f1ca32117744ccb097fe5d653e94556ec3e8761cdb1f36cd0a6`.
23-addon compatibility SHA256 `68c2209ed614641b1da8f9b475402bee8adb0ae3d9f95cae5b84fbff434c5be5`.
Documentation-only followups retain these application bytes.

| Evidence | Actual outcome |
|---|---|
| [Native maritime](evidence/sp07-maritime-validation.json) |18 addons,393 clean /393 upgrade,0 failures/errors |
| [Native compatibility](evidence/sp07-mixed-validation.json) |23 addons,424 clean /424 upgrade,0 failures/errors |
| [Physical races](evidence/sp07-concurrency.json) |Four distinct connections: evidence/submission, competing appointment, document successor, duplicate issue; exactly one winner and authorized retry |
| [Released-source preservation](evidence/sp07-preservation.json) |300 actual SP06 Git blobs, old-source native install/workflows then current upgrade; source IDs/clocks/approvals/bytes retained |
| [Bilingual browser](evidence/sp07-ui.json) |EN/AR desktop/mobile,16 native forms, independent approval/review/issuance,4 native PDFs matching stored SHA256;0 page errors |
| [Remote CI](evidence/sp07-ci-result.json) |Seven green workflows on application commit; SP07 run49164754827 independently repeated393/393 and424/424, four races and exact old-source preservation |
| [Static](evidence/sp07-static.json) |0 errors;2 pre-existing heuristic isolation warnings reviewed separately |
| [Traceability](evidence/sp07-traceability.json) |Executable test references and actual native PO importer validated |

The browser gate used synthetic isolated records and three distinct ordinary
roles per language. PDA/FDA drafts and existing native bill/payment associations
were prepared by the fixture API; native approval, accounting review, close,
issuance and artifact download were executed through the real web client.
Separate native Form tests cover creation of new PDA and document records.
Native financial counts stayed8 moves/16 lines/4 payments, stock counts stayed0.
Cleanup archived fixture accounts and source entities and removed credentials.
No production or real customer/employee data is included in public evidence.

The receipt-clock regression now uses an actually contemporaneous load fixture;
the runtime immutability and filing-clock guards are unchanged. Hidden product
lookups are checked as the original writer before ORM computations. Evidence
uploads lock/touch the source before testing its draft state. Approval routing
uses the actual source voyage; callers cannot select a different policy context.

## Scope and remaining work

- Appointments, PDA/FDA gross claims, variance explanation, native financial
  references and independent immutable review are delivered. Full treasury
  execution/settlement and partial vendor-bill allocation are Not Implemented.
- Dated authority, independent issue, native PDF, private immutable bytes,
  version replacement/cancellation and retained shipment projection are delivered.
  One approved-content template serves configured document kinds; complete
  jurisdiction-specific legal templates, digital Sign and legal eBL are pending.
- Official FAL/Compendium exchange, actual provider connections and offline
  capture are not claimed. Enterprise Documents/Sign need licensed source.
- MG-SP08 is In Progress in a separate branch; laytime engine unit tests alone
  do not verify the full native claims lifecycle.

Review [PR10](https://github.com/yalnajjar2/odoo1/pull/10),
[design](sp07_design.md), [status](26_IMPLEMENTATION_STATUS.md) and
[limitations](28_KNOWN_LIMITATIONS.md). No owner acceptance is inferred.
