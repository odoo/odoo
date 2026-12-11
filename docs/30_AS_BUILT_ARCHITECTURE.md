# As-Built Architecture — MG-SP00 / MG-SP01

**Brief:** MG-MMS 19 maritime-only specification, 2026-12-02. **Repository:** yalnajjar2/odoo1, public Odoo fork. **Local feature branch:** feature/mg-mms19-sp00-sp01. **Vendor baseline:** Odoo 19.0 aa255c890a231708f4b16a467edf9a8235b0020a. Remote default 19.0 was inspected; local work is not production deployment.

## Preservation

The ten prior custom logistics addons remain. mg.vessel, mg.voyage, mg.shipment, mg.location, approvals, immutable audit/history and analytic links are retained. New maritime wrappers extend existing IDs/tables. Legacy land/container and land-dependent accounting bundle remain outside the new suite closure.

| Addition | Responsibility | Evidence boundary |
|---|---|---|
| mg_maritime_core | Company/partner/port and General Cargo master extensions | Actual models/rules/views/tests; results in status |
| mg_maritime_governance | Maritime role/security surface over approval/audit | Full DoA/delegation not implied |
| mg_maritime_dashboard | Native foundation control center/design tokens | Real accessible data, not eight complete future dashboards |
| mg_maritime_suite | Installs implemented maritime capabilities | Suite installation does not accept full product |

Source manifests/runtime registry are authoritative. [Data dictionary](09_DATA_DICTIONARY.md) records field contracts; [dependencies](08_MODULE_DEPENDENCIES.md) distinguish current wrappers from planned capabilities. No empty package is added to inflate module counts.

## Runtime/trust

Native Web Client/ORM/XML/OWL/SCSS operate over Odoo PostgreSQL/private attachments. Company/rule/field/method controls apply at the server. Role labels do not replace accumulated-rights tests. Standard HR/Maintenance/Inventory/Analytic models are reused. Standard Accounting remains the only future financial authority, without full new maritime closing/budget claims in SP01.

## Not as-built

Enterprise-only source and Odoo.sh environment; full responsibility/estimation/laytime; cargo loading/tally; agency accounts; bunker/PMS/hull/drydock; complete crew/QHSE/environment/insurance; finance/budget/treasury/intercompany; offline ship/shore; and the full dashboard catalog remain future requirements. Baseline subsets do not complete those domains.

Current commands/results belong in [status](26_IMPLEMENTATION_STATUS.md), [test strategy](18_TEST_STRATEGY.md), [release notes](29_RELEASE_NOTES.md) and [limitations](28_KNOWN_LIMITATIONS.md). Prior docs/verification.md is retained historical logistics evidence. No item is Accepted without owner UAT and no Community run is relabelled Enterprise verification.
