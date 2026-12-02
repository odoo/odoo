# Security Matrix

ACLs grant model operations; global company rules restrict company-owned records. Relation validation rejects foreign-company links even for users enabled in both companies. Field groups protect personnel/medical/financial data. Actions/reports recheck source access; attachments remain private and follow their source. Menu/OWL visibility is never authorization.

## Baseline and requested role catalog

Retained Operations User can read/create/write operational vessel/voyage records; Operations Manager adds allowed configuration/deletion of unused records. Audit Reader reads protected audit history. Maritime role labels map first-slice privileges deliberately. They do not automatically grant standard Accounting/Payroll/System Administration rights or constitute an approved organizational DoA.

| Role | Intended scope / boundary |
|---|---|
| Board | Authorized group oversight; no implied posting |
| CEO | Management review; not unrestricted administrator |
| CFO | Financial policy/review; standard financial access separately assigned |
| Commercial Director | Charter/fixture supervision; configured authority |
| Marine Operations Manager | Voyage execution; no statutory waiver |
| Technical Manager | Technical decisions under later matrix |
| Technical Superintendent | Equipment/work follow-up, not accounting |
| Marine Superintendent | Marine supervision and tested vessel scope |
| Crew Manager | Assignment work, separate sensitive HR/payroll access |
| Procurement Manager | Purchasing process, independent approval |
| Accountant | Native Accounting controls/localization |
| Treasury Officer | Preparation/evidence, independent authorization |
| Storekeeper | Native stock; third-party cargo is not owned inventory |
| Vessel Master | Assigned-vessel reporting; legal responsibility retained |
| Chief Engineer | Assigned-vessel technical reports; no offline financial approval |
| Designated Person Ashore | Safety oversight without finance blocking reports |
| QHSE Officer | Scoped incident/audit/CAPA access |
| Internal Auditor | Read evidence; no audit alteration |
| System Administrator | Controlled system configuration |
| Integration Service User | Least-privilege adapter, no shared superuser |

No individuals are preassigned. Test role combinations with standard groups as well as individual roles. Per-vessel assignment restriction is an explicit gate; labels alone do not prove it.

## Server/attachment rules

Direct state/approval internals are protected, including context defaults. Parent-derived company is checked before child insertion. Finance/report authority requires standard roles separately. Narrow audit append and existing shipment attachment-reference existence elevation are documented; no broad data-read/workflow bypass is allowed.

## Acceptance

A cannot read/write B records; A+B users cannot attach B children to A vessel; vessel-role users cannot fetch another vessel through ID/report/attachment/API; stacked roles cannot bypass company rules; creators/beneficiaries cannot approve; operators cannot edit/delete audit. Include positive access checks. Full personal-data review, production hardening and penetration certification remain assurance work.
