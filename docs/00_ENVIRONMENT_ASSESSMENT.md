# MG-SP00 — repository and environment assessment

Assessment date: **2026-12-02 UTC**. Product: **MG-MMS 19 — Majestic Global
Maritime Management System**. The active scope is MG-SP00 and MG-SP01; the
previous broader logistics application is retained as historical, compatible code.

## Repository evidence

| Item | Observation | Status |
|---|---|---|
| Supplied checkout | `/workspace/odoo1` | Verified |
| Configured remote | `https://github.com/yalnajjar2/odoo1.git` | Verified by local Git; public GitHub metadata inspected by project lead |
| Remote type/default branch | Public fork of `odoo/odoo`, default `19.0` | Verified by GitHub metadata |
| Starting source revision | `aa255c890a231708f4b16a467edf9a8235b0020a` | Verified |
| Working branch | `feature/mg-mms19-sp00-sp01` | Verified locally |
| Existing custom code | Ten first-release logistics addons; existing valid maritime/shared identifiers retained | Verified on disk |
| New maritime addons | Additive under `custom_addons/`; actual dependency closure is generated from the suite manifest | In Progress until final installer evidence |
| Remote feature branch / PR | Feature branch pushed; [draft PR1](https://github.com/yalnajjar2/odoo1/pull/1) targets19.0 | Verified for code review only; no merge/deployment |

The branch was created from the supplied checkout while preserving its untracked
custom work. The final source was committed and pushed to the feature branch for draft review. No production branch or production database was modified.

## Runtime evidence

| Capability | Observed result | Acceptance boundary |
|---|---|---|
| Odoo runtime | `Odoo Server 19.0` from the actual local source | Community source verification |
| Python | Python 3.12 development virtual environment, `.venv` | Local test tooling |
| PostgreSQL | 16.16 development instance, loopback `127.0.0.1:55432` | Isolated fixture databases only |
| psycopg2 | 2.9.9 development binary distribution | Native psycopg2 API; no LDAP addon installed |
| Standard applications | CRM, Sales, Purchase, Stock, Accounting, Analytic, Maintenance, HR and Project source available | Model APIs must still be checked per feature |
| Enterprise source | `web_enterprise`, `account_asset`, `documents`, `sign`, `hr_payroll` not present | Blocked for edition-specific implementation/verification |
| Odoo.sh project | No project/build connection supplied | Blocked for actual development/staging builds |
| External provider connections | No production credentials or provider access supplied | Not Implemented; mock evidence only |

`scripts/mms_assess.py` records an up-to-date safe JSON snapshot at
`.runtime/mms-environment.json`. It strips userinfo and query strings from remote
URLs and does not read business tables or environment credential values. The
report describes source availability, not installed database application state.

## Preservation findings

The definitions `mg.vessel`, `mg.voyage`, `mg.shipment`, `mg.location`,
`mg.company.mixin`, `mg.approval.mixin` and `mg.audit.event` exist. They remain the
stable identifiers. The maritime suite does not depend on historical land,
container or legacy logistics accounting addons simply to obtain a maritime
feature. An existing database may retain those addons; no automatic uninstall or
record deletion is proposed.

## Constraints and next actions

1. Build and test the additive maritime foundation against available Odoo 19
   source, retaining the target Enterprise architecture boundary.
2. Verify the same suite on a licensed Enterprise/Odoo.sh development build
   before reporting Enterprise installation as Verified.
3. Test installation and upgrade with fixture data; retain real log summaries.
4. Run an isolated database-plus-filestore restore exercise. Its limited result
   is documented in `25_BACKUP_RECOVERY.md` and must not be described as a full
   production recovery certification.
5. Keep legal entities, operational ships, currencies and authority amounts as
   approved configuration/import data; none is inferred from company geography.

Local historical test evidence from 2026-12-01 established 43 passing tests for
the earlier logistics release. Those results do not certify the new maritime
foundation. Current-phase evidence is recorded separately in implementation
status and release notes after the new installer and upgrade runs finish.
