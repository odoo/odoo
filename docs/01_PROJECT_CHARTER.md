# MG-MMS 19 — Project Charter

**Product:** Majestic Global Maritime Management System. **Business:** international General Cargo and Breakbulk shipping. **Target:** Odoo 19 Enterprise on Odoo.sh. **Current delivery:** MG-SP02 governance/security over the retained MG-SP00 assessment and MG-SP01 maritime foundation; 2026-12-02 controlling brief. This charter supersedes the earlier land-and-logistics direction without deleting compatible records or technical identifiers.

## Intended outcome

One maritime enterprise platform connects commercial fixtures and voyage estimates to operations, technical ship management, crew, QHSE and the standard Odoo financial ledger. Corporate management in Kuala Lumpur and the Turkish maritime legal entity are business context. The software does not create those legal entities, choose accounting currencies, infer contractual responsibilities or populate a fleet without approved operational data.

## Scope and staging

MG-SP00 establishes a verified repository/runtime baseline, source-based benchmarks, architecture, traceable requirements and release controls. MG-SP01 delivers configurable company/partner/port/reference data, General Cargo vessel master extensions, hold/hatch/crane registers, maritime navigation and the initial control-center experience using real records. It reuses existing approval/audit/vessel/voyage capabilities. Advanced chartering, estimation, claims, bunker, PMS, payroll, budget, financial closing and offline workflows remain subsequent vertical slices.

Each phase includes data, server rules, UI, ACLs, company consistency, tests and documentation. Installation success proves the installed slice, not the full product. The statuses are **Not Implemented**, **In Progress**, **Blocked**, **Implemented — Not Verified**, **Verified**, and **Accepted**. Only business-owner UAT can move an item to Accepted.

MG-SP02 adds versioned contextual policies, immutable approval history, independent
scoped delegation, expiry/escalation/emergency routes, cross-vessel exposure
control, explicit vessel access and native security audit. Fresh reapproval
preserves ongoing voyage state and actual timestamps.

## Responsibilities and decisions

Engineering owns routine implementation, integration contracts and test evidence. Business owners approve legal-entity data, financial policy, applicability of maritime requirements and UAT. A maritime specialist validates safe-manning, statutory, class and loading requirements. Finance validates recognition, localization and cost responsibility. Administrators control roles and deployment. No actual owner names, authority limits or production credentials are assumed.

## Current constraints

The supplied repository is a public Odoo Community fork with native custom addons. Licensed Enterprise modules and Odoo.sh access are absent; Enterprise installation and Odoo.sh acceptance are Blocked. Shared-source verification continues locally without pretending Enterprise features were tested. No production database is in scope. Proprietary commercial product code, UI and content will not be copied.

## Success and handover

SP00/01 success requires an installable maritime-only suite; preservation of existing IDs/data on upgrade; validated company and identifier constraints; working maritime navigation; bilingual master screens; reproducible tests and deployment instructions; and a truthful gap register. Full-product acceptance remains the twenty criteria in brief §51. See [requirements](requirements.json), [status](26_IMPLEMENTATION_STATUS.md), and [limitations](28_KNOWN_LIMITATIONS.md).
