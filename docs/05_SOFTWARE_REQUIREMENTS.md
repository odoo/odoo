# Software Requirements Specification

## Platform

Target Odoo 19 Enterprise and Odoo.sh. Common-source development uses local Odoo 19 Community revision aa255c890a231708f4b16a467edf9a8235b0020a. Python 3.12/PostgreSQL 16 were used in the prior local release; these observations do not describe an unprovisioned Odoo.sh environment. Enterprise Assets/Documents/Sign/Payroll hooks require licensed source inspection and separate tests.

Native addons use the ORM, inheritance for extensions, new maritime models for distinct domains, native XML, and OWL/SCSS where needed. Odoo PostgreSQL is the enterprise transaction store. A future offline queue contains restricted local drafts, never a financial ledger.

| ID | Nonfunctional requirement | Acceptance |
|---|---|---|
| NFR-01 | All-channel integrity | ORM/RPC/import rejects invalid company, state, identity and capacity |
| NFR-02 | Least privilege | Combined-role, field, attachment, report and API access tests |
| NFR-03 | Transactional effect | Business effect/outbox commit or roll back together |
| NFR-04 | Concurrency | Independent connections cannot exceed an asset/budget allocation |
| NFR-05 | Audit | Actor/time/source/revision retained; operators cannot rewrite history |
| NFR-06 | Bilingual accessibility | Arabic RTL/English LTR, keyboard focus and responsive rendering |
| NFR-07 | Upgrade safety | Existing model/XML IDs and data survive tested module upgrade |
| NFR-08 | Performance | Owner-agreed workloads and measurable targets before certification |
| NFR-09 | Recovery | Restore drill verifies database+filestore and reopening controls |
| NFR-10 | Environment separation | Staging integrations mocked/disabled; production separately approved |

No response-time, fleet-size or recovery-time guarantee is invented without an agreed workload. Company/identity/operational lookups are indexed where appropriate; profiling precedes optimization. Security is never only button visibility or JS validation.

## Configuration

Legal entities, currencies, fiscal localizations, users, roles, fleet, responsibility parties and authority limits are runtime configuration. Production data and secrets do not enter Git. Test fixtures use isolated development records. Regulatory applicability carries scope and effective versions before enforcement.

## Verification

Syntax/XML/manifest/PO validation alone is insufficient. SP01 requires clean installation, upgrade, company-boundary and master-constraint tests. Enterprise, Odoo.sh, mobile/RTL visual UAT, load, backup/recovery are separately recorded gates. A file or future test name does not confer Verified status.

## MG-SP04 implementation constraints

Keep fixture binding, financial counters, revision lineage, captured FX and evidence markers server controlled. Native confirmation and invoice paths must call the same typed guards as custom actions. Serialize child edits against submission and scenario allocation against shared original state. Zero denominator is undefined; do not aggregate monetary study results across currencies. Actual accounting reads require native journal-item and analytic access.
