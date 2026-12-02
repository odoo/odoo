# 29 · MG-MMS19 MG-SP02 cumulative release notes

Date: 2026-12-02. Target: Odoo19 Enterprise / Odoo.sh. Available verification
runtime: actual Community19 source, Python3.12, PostgreSQL16.16. Enterprise
installation, Odoo.sh staging and owner acceptance remain separate gates.

## Changes over SP00/SP01

- Extended retained approval identities with immutable material/policy requests,
  append-only principal/actor decisions and policy version history.
- Added effective company/model/department/vessel/voyage/budget-key/risk routing,
  company-currency normalization, quorum/sequential/exclusive modes, expiry and
  live source-access/policy checks.
- Added independently activated dated/capped delegation, explicit policy-defined
  emergency routes and review-only escalation.
- Added related company/model/beneficiary exposure aggregation with a protected
  shared company revision/lock for concurrent submissions.
- Added `mg_maritime_security`: static vessel assignments, explicit restriction
  and fleet override groups, accumulated-role rules, source/target checks and
  private evidence with original-actor native binary authorization.
- Added `mg_maritime_audit`: successful native permission-mutation history,
  original actor and ID metadata, no credential or API-key payloads.
- Added explicit ongoing-voyage reapproval preserving operational state, actual
  timestamps/history and safety suspension; no invented historical approval.
- Added critical Odoo ORM/HTTP tests, physical-connection race rehearsals,
  source-bound validation/package tooling and bilingual operating documentation.

## Compatibility and upgrade behavior

The suite version is `19.0.2.0.0`. Its actual closure is eleven custom addons;
`mg_maritime_security` and `mg_maritime_audit` are additive dependencies. Existing
`mg.vessel`, `mg.voyage`, `mg.shipment`, `mg.location`, policy and audit identities
remain. Legacy land/container/land-coupled accounting are outside this profile and
are neither silently migrated nor uninstalled.

Upgrade every changed installed dependency on a restored staging copy first.
Legacy approved states have no fabricated immutable SP02 request and fail closed
when new validity checks consume authority. An explicit governance reapproval
obtains current independent evidence without resetting execution. Review company
and static vessel assignments and existing evidence access before rollout.
See [deployment](21_DEPLOYMENT_GUIDE.md) and [design](sp02_design.md).

No chart, legal entity, functional currency, ship, named personnel, authority
band or financial policy is provisioned as an operational fact. The version does
not grant financial posting, payment execution, statutory waivers or Enterprise
application rights through a maritime job title.

## Verification and release gates

Final actual counts, source fingerprint, concurrency/preservation/UI reports and
remote CI URL belong to [implementation status](26_IMPLEMENTATION_STATUS.md).
Current common-code clean/upgrade runs passed85 methods each, and the mixed
regression passed115, all0 failures/0 errors. Physical-connection races, genuine
SP01-source preservation and16 bilingual responsive form renders passed.
See linked status evidence for exact boundaries; owner acceptance remains open.
Retained SP01 evidence remains historical foundation evidence.

Public common-code CI is independent of licensed Enterprise/Odoo.sh staging.
Feature branch review does not merge or deploy production. All later full
commercial/technical/financial/ship-shore/BI capabilities remain tracked in
`BACKLOG.md` and [limitations](28_KNOWN_LIMITATIONS.md); parity with commercial
benchmark products is not asserted.
