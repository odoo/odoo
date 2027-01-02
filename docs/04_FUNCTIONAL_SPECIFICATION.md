# Functional Specification — SP00 and SP01

## Implemented-domain contracts

The maritime release extends current native records: mg.vessel remains vessel identity; mg.voyage remains voyage identity; mg.shipment remains the shared cargo/shipment anchor; mg.location remains port/location identity. Record and external IDs are retained. Legacy land/container apps remain on disk for compatibility but are outside the maritime suite.

| Workspace | First-slice behavior | Explicitly later |
|---|---|---|
| Company setup | Configure maritime profile using standard companies | Legal incorporation, localization and group policies |
| Maritime partners | Standard-partner maritime service-role flags | Agency SLA, responsibility and credit rules |
| Ports/terminals | Retained locations; identification, hierarchy and restrictions | Official FAL exchange and port clearance |
| Vessel 360° foundation | General Cargo particulars and hold/hatch/crane masters | Full transactional fuel, insurance and financial consolidation |
| Reference data | Company-bound classifications, operation areas and package types | Licensed catalogs and statutory applicability matrix |
| Control center | Accessible real-record counts and installed navigation | Eight complete cross-domain dashboards |
| Governance baseline | Existing server approval/audit and maritime role catalog | Full multi-dimensional versioned delegation engine |

## Master rules

Company-owned codes are unique in their defined scope. Entered maritime identifiers use format/checksum checks where applicable. Missing optional values differ from invalid entered values. UN/LOCODE format validation is not registry verification. Capacity/dimension values must be finite and nonnegative. Hold/hatch/crane records belong to one vessel/company; direct RPC/context values cannot attach foreign-company children. Used records are archived instead of losing history.

No test fleet or effective financial policy is production seed data. Technical particulars must cite approved vessel documents before SP06 operational loading controls rely on them. Holds and cranes do not calculate stability or certify engineering safety.

## Existing voyage baseline

The retained voyage has draft/planned/pending/approved/ready/in-progress/suspended/completed/review/closed/rejected/cancelled actions and half-open interval overlap checking. Readiness currently checks configured certificate coverage, minimum crew, critical maintenance, legs, cargo and DWT. This is a subset of the required flag/GT/area/voyage/cargo matrix.

Without the old land-dependent accounting bridge, voyage close is an administrative review-and-note transition. The new suite must not call it the completed SP15 financial-closing wizard. A later close must review invoices, accrual decisions, fuel/agent advances, claims and analytic completeness without universally requiring collection of receivables.

## Future contracts

SP04 preserves original estimate versions and independent forecasts. SP06 adds packages/allocations/tally and separates customer cargo from owned stock. SP07 adds legal issue authority and immutable document revisions. SP08 explains laytime counting periods and separates claims from recognition. SP09 reconciles ROB with stock. SP10 produces unique scheduled maintenance jobs and controlled completion. SP12 protects personnel/medical/payroll data. SP16 avoids repeated reservation/commitment/actual/payment counting. SP17 authenticates deferred events and excludes offline financial approval/payment.

## MG-SP04 commercial vertical slice

Native CRM opportunity → existing Sales quotation → maritime fixture with vessels/laycan and optional versioned agreement → independent approval → manager fix/native Sales confirmation → native service invoicing. No duplicate invoice generator exists. Active agreement coverage and live quotation terms are rechecked before fixing.

A commercial study derives laden/ballast sea days, port days, fuel, revenue, voyage contribution, operating result, explicit-policy TCE and unit economics. Draft scenarios and revised forecasts create linked records with reasons and sensitivity factors. Posted analytic results are displayed separately. See [SP04 design](sp04_design.md) for formulas and limitations; executed status belongs in document26.

## MG-SP05 voyage control and vessel reporting

Implemented source, pending the final verification recorded in document26:

- The retained voyage gains an explicit voyage type, optional native commercial fixture/study anchors, stable reference and permanent legal entity. Existing unknown classifications remain unknown.
- Voyage approval, readiness, departure, suspension, resumption and completion retain the shared server workflow. Passage and port-call states are separate. Active sailing/arrived operations block operational completion; actual departure cannot be reset through planning.
- Ten report types use distinct event, issue, receipt and creation clocks. Filing freezes facts and stored uploaded bytes; corrections append a reasoned new revision. Authenticated UUID replay returns the existing report identity only after source authorization.
- Readiness/close records capture administrative evidence. Approved-estimate budget-basis/forecast histories retain their source versions and currency. They do not reserve funds, certify statutory readiness, or establish SP15 financial closing.

Full cargo handling, PDA/FDA, bunker reconciliation, technical consequences and ship/shore offline capture remain their later vertical slices.
