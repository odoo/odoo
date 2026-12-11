# Business Requirements

## Operating model

Majestic Global Shipping conducts international General Cargo operations. The platform supports ownership, charter-in/out, commercial operation, third-party management, customer/group cargo, internal/external/shared technical management and direct/agency crewing as configurable business models. Software availability does not assert that every arrangement currently exists.

Each legal company owns its operational and financial records. Authorized group oversight spans enabled companies while statutory accounting stays separate. Standard companies, partners, currencies, products, units and tax/localization remain authoritative. Countries do not automatically determine accounting currencies.

| Group | Business result | Primary phases |
|---|---|---|
| Foundation and governance | Reliable masters, permissions, approval and audit | SP00–03 |
| Commercial operations | Inquiry→estimate→fixture→contract→voyage→claim | SP04–08 |
| Technical operations | Fuel, maintenance, hull and drydock evidence | SP09–10 |
| Supply and crew | Vessel requisition→receipt and qualified onboard personnel | SP11–12 |
| QHSE and environment | Controlled safety, inspection, insurance and applicability evidence | SP13–14 |
| Finance | Posted vessel/voyage P&L, commitments, treasury and group services | SP15–16 |
| Ship/shore and intelligence | Secure deferred operational capture and real-data dashboards | SP17–18 |
| Assurance and release | Security, migration, recovery, UAT and controlled deployment | SP19–20 |

## First business slice

A manager configures the maritime company profile, standard service partners, ports and taxonomies. An authorized user extends a retained vessel record with General Cargo particulars, holds, hatches and cranes, and navigates to actual maritime records. Invalid identifiers, non-finite/negative capacities and foreign-company relations fail at the ORM boundary. No fleet, authority thresholds, management agreements or regulatory matrices are loaded as effective production policy.

## Commercial and financial boundaries

Vessel, cargo, charter and voyage relations require intermediary allocations rather than one-charter/one-voyage assumptions. Original approved estimates, forecasts and posted results remain independent. TCE is a documented commercial measure, not net income. Contractual responsibility is a dated versioned party rule, never a hardcoded charter-type default. Calculation/submission of a claim is separate from recognition.

Fuel and stock use standard Purchase/Inventory/Accounting. Receipts and consumption cannot duplicate costs. Reservations, commitments, accruals, actual expenses and payments are distinguishable measures/stages. Posted journal items are the recognized actual source. Payment registration is not bank execution; collection of every receivable is not intrinsically required to close a voyage.

## Safety and operational boundaries

Stowage records enforce configured physical limits but do not certify stability/strength. Administrative readiness cannot waive mandatory statutory conditions or replace the master. Emergency reporting never waits for financial approval. Environmental calculations carry factor versions, scope and verification status rather than applying one rule set to every vessel.

Atomic requirements with stable IDs, models, rules and acceptance tests are in [requirements.json](requirements.json). The [functional specification](04_FUNCTIONAL_SPECIFICATION.md) separates runnable foundation from future behavior. [UAT](19_UAT_SCENARIOS.md) requires owner approval before Accepted status.
