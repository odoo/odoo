# Entity Relationships

## Physical relations in the retained and delivered slices

A company owns locations, classifications, vessel records and voyages. Standard partners identify legal owners/operators/managers. A vessel type classifies vessels. A vessel has history snapshots, certificates, crew assignments, standard maintenance equipment, hold/hatch/crane masters and scheduled voyages. An employee participates through dated crew assignments. A voyage has itinerary legs, cargo allocations and daily reports. Its cargo allocations point to the shared shipment; shipments contain lines and documentary evidence. Vessel/voyage analytic-account links are optional, not financial journals.

Important retained keys are mg.vessel.id, mg.voyage.id, mg.shipment.id and mg.location.id. Product name changes do not duplicate or renumber them. Company record ownership differs from legal vessel ownership: a managed vessel can be owned by another partner while its operational records belong to the managing company.

## Cardinality map

| Parent | Child / link | Cardinality and rule |
|---|---|---|
| res.company | mg.vessel / mg.location / mg.voyage | One-to-many owned records |
| mg.vessel.type | mg.vessel | One-to-many |
| mg.vessel | mg.vessel.history / certificate / crew.assignment | One-to-many; used parents protected |
| mg.vessel | mg.vessel.hold / hatch / crane | One-to-many; scoped code and company consistency |
| mg.vessel | maintenance.equipment | One-to-many standard equipment extension |
| mg.vessel | mg.voyage | One-to-many timed allocations; no overlapping reserved interval |
| mg.voyage | mg.voyage.leg / cargo / noon.report | One-to-many |
| mg.shipment | mg.voyage.cargo | One-to-many allocation links; quantities reconciled in SP06 |
| hr.employee | mg.vessel.crew.assignment | One-to-many intervals; overlap guarded |
| account.analytic.account | vessel/voyage links | Optional analytic references |

## Planned commercial topology

The implemented agreement-version/party/cost topology is described below. Future contract version→voyage allocations→voyages; contract version→cargo allocations→shipments. These intermediaries permit many vessels/cargoes/voyages per contract without copying source identity. SP04 implements separate original/forecast/scenario study versions, described below. Voyage→port calls→agency account versions distinguishes port operations from itinerary. Contract version→laytime calculation→explained counting periods→commercial claim preserves reviewable contractual logic.

The voyage/cargo/port/laytime allocation topology in this paragraph remains planned; the implemented SP04 commercial relations are distinguished below. Recognition connects operational source to standard account move lines through a later bridge. Budget source keys track alternative stages, not a second general ledger.

## Integrity

All company-owned parent/child links agree on company even for users authorized in both companies. Crosscompany management requires explicit agreements, not an unchecked foreign record link. Used parents archive rather than destroy history. Allocation and crew checks lock shared rows, and immutable versions preserve the historical rule that applied.


## Actual current cardinality diagram

```mermaid
erDiagram
    RES_COMPANY ||--o{ MG_VESSEL : owns_records
    RES_COMPANY ||--o{ MG_LOCATION : isolates
    RES_PARTNER ||--o{ MG_VESSEL : legal_owner
    MG_VESSEL_TYPE ||--o{ MG_VESSEL : classifies
    MG_VESSEL ||--o{ MG_VESSEL_HISTORY : records
    MG_VESSEL ||--o{ MG_VESSEL_CERTIFICATE : holds
    MG_VESSEL ||--o{ MG_VESSEL_HOLD : contains
    MG_VESSEL_HOLD ||--o{ MG_VESSEL_HATCH : opens_through
    MG_VESSEL ||--o{ MG_VESSEL_CRANE : equips
    MAINTENANCE_EQUIPMENT |o--o{ MG_VESSEL_CRANE : references
    MG_VESSEL ||--o{ MG_VOYAGE : allocated_to
    MG_LOCATION ||--o{ MG_VOYAGE_LEG : locates
    MG_VOYAGE ||--o{ MG_VOYAGE_LEG : schedules
    MG_VOYAGE ||--o{ MG_VOYAGE_CARGO : allocates
    MG_SHIPMENT ||--o{ MG_VOYAGE_CARGO : source_identity
    MG_VOYAGE ||--o{ MG_VOYAGE_NOON_REPORT : observes
    MG_VESSEL ||--o{ MG_VESSEL_CREW_ASSIGNMENT : assigns
    HR_EMPLOYEE ||--o{ MG_VESSEL_CREW_ASSIGNMENT : serves
```

The optional crane/equipment reference is checked in both directions. Reassigning
equipment to a different vessel cannot leave a linked crane inconsistent.
Shared-row binding revisions protect concurrent changes; technical master company
is derived from the vessel and cannot be forged through context defaults.


## SP02 authority and assignment topology

```mermaid
erDiagram
    RES_COMPANY ||--o{ MG_APPROVAL_POLICY : isolates
    MG_APPROVAL_POLICY ||--o{ MG_APPROVAL_POLICY_VERSION : versions
    MG_APPROVAL_POLICY ||--o{ MG_APPROVAL_REQUEST : selects
    MG_APPROVAL_REQUEST ||--o{ MG_APPROVAL_DECISION : records
    RES_USERS ||--o{ MG_APPROVAL_REQUEST : submits
    RES_PARTNER |o--o{ MG_APPROVAL_REQUEST : beneficiary
    RES_USERS ||--o{ MG_APPROVAL_DECISION : actual_actor
    RES_USERS ||--o{ MG_APPROVAL_DECISION : principal
    RES_COMPANY ||--o{ MG_APPROVAL_DELEGATION : isolates
    RES_USERS ||--o{ MG_APPROVAL_DELEGATION : principal
    RES_USERS ||--o{ MG_APPROVAL_DELEGATION : delegate
    MG_APPROVAL_POLICY |o--o{ MG_APPROVAL_DELEGATION : optional_scope
    RES_USERS }o--o{ MG_VESSEL : static_access_assignment
    RES_COMPANY ||--o{ MG_AUDIT_EVENT : isolates
    RES_USERS ||--o{ MG_AUDIT_EVENT : initiating_actor
```

A voyage links its current request through `approval_request_id`; a request
retains the source model/ID and revision without forcing the shared approval
module to depend on every domain model. It retains its captured vessel ID for
global scope rules. Requests/versions and decisions keep historical snapshots,
not related fields that follow later policy changes. Unique source revision and
actor/principal constraints protect evidence identity.

Delegation has an optional policy/model scope, not ownership of the source
record. Each decision retains the grant reference and dated identity snapshot;
revoking a grant does not rewrite an already recorded decision. Static vessel
assignments govern access separately from operational crew or voyage assignments.
No financial balance or general-ledger relation is replaced by these models.

## SP03 contract versions and vessel scope

```mermaid
erDiagram
    RES_COMPANY ||--o{ MG_VESSEL_AGREEMENT : isolates
    MG_VESSEL_AGREEMENT |o--o{ MG_VESSEL_AGREEMENT : predecessor
    MG_VESSEL_AGREEMENT }o--o{ MG_VESSEL : covers
    MG_VESSEL_AGREEMENT ||--o{ MG_VESSEL_AGREEMENT_PARTY : assigns_roles
    MG_VESSEL ||--o{ MG_VESSEL_AGREEMENT_PARTY : scopes
    RES_PARTNER ||--o{ MG_VESSEL_AGREEMENT_PARTY : identifies_party
    MG_VESSEL_AGREEMENT ||--o{ MG_VESSEL_RESPONSIBILITY : defines_cost_roles
    MG_VESSEL ||--o{ MG_VESSEL_RESPONSIBILITY : scopes
    MG_REFERENCE_TYPE ||--o{ MG_VESSEL_RESPONSIBILITY : cost_category
    RES_PARTNER ||--o{ MG_VESSEL_RESPONSIBILITY : explicit_financial_roles
    MG_VESSEL_AGREEMENT |o--o{ MG_APPROVAL_REQUEST : typed_authority_source
```

Company/reference/version is the agreement-series key; each approved version
keeps its own terms and predecessor. The amendment wizard is transient and does
not become a second legal-contract identity. Each responsibility line belongs
to a covered vessel and one configured cost category; payer, cost bearer and
revenue beneficiary may be different standard contacts. The generic approval
request bridge constrains history by every covered vessel, not one arbitrary
representative vessel. No voyage/cargo one-to-one relationship is imposed.
Future commercial allocations can link these retained version IDs without
copying ships or replacing standard accounting sources.

## SP04 native commercial topology — Verified for the stated SP04 common-code slice

```mermaid
erDiagram
    CRM_LEAD |o--o{ MG_CHARTER_FIXTURE : originates
    CRM_LEAD |o--o{ SALE_ORDER : native_opportunity
    SALE_ORDER ||--o| MG_CHARTER_FIXTURE : unique_permanent_binding
    SALE_ORDER ||--o{ SALE_ORDER_LINE : prices
    MG_VESSEL_AGREEMENT |o--o{ MG_CHARTER_FIXTURE : supplies_contract_version
    MG_CHARTER_FIXTURE }o--o{ MG_VESSEL : covers
    MG_CHARTER_FIXTURE ||--o{ MG_VOYAGE_ESTIMATE : studies
    MG_VESSEL ||--o{ MG_VOYAGE_ESTIMATE : singular_study_scope
    MG_VOYAGE_ESTIMATE ||--o{ MG_VOYAGE_ESTIMATE_LINE : assumes_revenue_cost
    MG_VOYAGE_ESTIMATE ||--o{ MG_VOYAGE_ESTIMATE_BUNKER : estimates_consumption
    PRODUCT_PRODUCT ||--o{ MG_VOYAGE_ESTIMATE_BUNKER : identifies_fuel
    MG_VOYAGE_ESTIMATE |o--o{ MG_VOYAGE_ESTIMATE : original_and_predecessor
    MG_VOYAGE_TCE_POLICY |o--o{ MG_VOYAGE_ESTIMATE : defines_methodology
    MG_VOYAGE_TCE_POLICY }o--o{ MG_REFERENCE_TYPE : selects_cost_categories
    MG_CHARTER_FIXTURE |o--o{ MG_APPROVAL_REQUEST : typed_fixture_source
    MG_VOYAGE_ESTIMATE |o--o{ MG_APPROVAL_REQUEST : typed_estimate_source
    ACCOUNT_ANALYTIC_ACCOUNT |o--o{ MG_VOYAGE_ESTIMATE : configured_actual_scope
    ACCOUNT_MOVE_LINE |o--o{ ACCOUNT_ANALYTIC_LINE : posted_allocation_source
```

A native Sales quotation has at most one fixture; each fixture must have one
quotation. A contract version can support many fixtures and many vessels; a
fixture can support many independent study versions. This does not impose a
contract-to-voyage one-to-one relationship. Later voyage/cargo allocation bridges
remain separate work; SP04 does not silently copy or convert existing voyages.

Original studies have revision 1 and no root/predecessor. A forecast/scenario
points to the immutable original and an earlier source in the same series. Company,
fixture and vessel remain the original scope. Cancelled and archived versions keep
their revision numbers. Child assumptions cannot move between studies.

The actual-result relation is a read query, not a new foreign-key financial ledger.
The configured analytic account can occur in any native analytic plan column;
`auto_account_id` selects it and native journal-item rules constrain the linked
posted source. Standard Sales retains invoice generation and native invoice-line
relations. No custom invoice generator or recognized-revenue table is introduced.

## MG-SP05 operational relationships

```mermaid
erDiagram
    MG_VOYAGE ||--o{ MG_VOYAGE_LEG : has
    MG_VOYAGE ||--o{ MG_VOYAGE_PORT_CALL : visits
    MG_VOYAGE ||--o{ MG_VOYAGE_NOON_REPORT : reports
    MG_VOYAGE ||--o{ MG_VOYAGE_READINESS : assessed
    MG_VOYAGE ||--o{ MG_VOYAGE_CLOSE : reviewed
    MG_VOYAGE ||--o{ MG_VOYAGE_BUDGET : planned
    MG_VOYAGE ||--o{ MG_VOYAGE_FORECAST : forecast
    MG_CHARTER_FIXTURE o|--o{ MG_VOYAGE : anchors
    MG_VOYAGE_ESTIMATE o|--o{ MG_VOYAGE : anchors
    MG_VOYAGE_ESTIMATE ||--o{ MG_VOYAGE_BUDGET : source
    MG_VOYAGE_ESTIMATE ||--o{ MG_VOYAGE_FORECAST : source
    MG_VOYAGE_NOON_REPORT o|--o| MG_VOYAGE_NOON_REPORT : corrected_by
    MG_VOYAGE_NOON_REPORT ||--o{ IR_ATTACHMENT : private_evidence
```

Report leg/port references, when present, belong to the same voyage. Immutable histories store their original vessel/company as well as their current source link. Planning scope additionally retains the original approved estimate scope. The diagram is operational: native journal/analytic entries remain the only recognized financial source.

## MG-SP06 cargo packages and observation lineage

```mermaid
erDiagram
    MG_SHIPMENT ||--o{ MG_SHIPMENT_LINE : contains
    MG_SHIPMENT_LINE ||--o{ MG_CARGO_PACKAGE : describes
    STOCK_PACKAGE_TYPE |o--o{ MG_SHIPMENT_LINE : classifies
    MG_SHIPMENT ||--o{ MG_VOYAGE_CARGO : retained_source
    MG_SHIPMENT_LINE |o--o{ MG_VOYAGE_CARGO : detailed_source
    MG_VOYAGE ||--o{ MG_VOYAGE_CARGO : allocates
    MG_VESSEL_HOLD |o--o{ MG_VOYAGE_CARGO : stows
    MG_VESSEL_HATCH |o--o{ MG_VOYAGE_CARGO : optional_access
    MG_VOYAGE_CARGO ||--o{ MG_CARGO_TALLY : observes
    MG_VOYAGE_CARGO ||--o{ MG_CARGO_SURVEY : records
    MG_CARGO_TALLY |o--o| MG_CARGO_TALLY : corrects
    MG_CARGO_SURVEY |o--o| MG_CARGO_SURVEY : corrects
    IR_ATTACHMENT }o--o| MG_CARGO_TALLY : private_binding
    IR_ATTACHMENT }o--o| MG_CARGO_SURVEY : private_binding
```

Optional line/hold/hatch links remain empty for genuine legacy allocations. New managed cargo requires the explicit applicable sources at readiness. The same line may be transported on sequential voyages; allocation bounds are per voyage/line and hold. Every tally/survey belongs to one retained allocation, and its company/vessel/voyage/shipment are source-derived. A predecessor has at most one correction successor, while only filed chain heads contribute to effective tally quantities. Attachment binding uses native res_model/res_id, not a second file store. Source architecture remains In Progress until root native evidence is recorded.

## MG-SP07 source and evidence relationships — In Progress

```mermaid
erDiagram
  MG_VOYAGE_PORT_CALL ||--o{ MG_PORT_AGENCY_APPOINTMENT : appoints
  MG_PORT_AGENCY_APPOINTMENT ||--o{ MG_PORT_PDA : quotes
  MG_PORT_PDA ||--o{ MG_PORT_FDA : compares
  MG_PORT_PDA ||--o{ MG_PORT_AGENT_ADVANCE : references
  ACCOUNT_PAYMENT ||--o| MG_PORT_AGENT_ADVANCE : original
  MG_PORT_FDA ||--o{ MG_PORT_INVOICE_REFERENCE : references
  ACCOUNT_MOVE ||--o| MG_PORT_INVOICE_REFERENCE : original
  MG_PORT_FDA ||--o{ MG_PORT_ACCOUNTING_REVIEW : reviews
  MG_MARITIME_DOCUMENT_TYPE ||--o{ MG_MARITIME_DOCUMENT : authorizes
  MG_MARITIME_DOCUMENT ||--o| MG_MARITIME_DOCUMENT : supersedes
  MG_MARITIME_DOCUMENT ||--o| IR_ATTACHMENT : issues
  MG_MARITIME_DOCUMENT ||--o| MG_SHIPMENT_DOCUMENT : projects
  IR_ATTACHMENT ||--o| MG_SHIPMENT_DOCUMENT : same_artifact
```

Existing voyage/port/shipment/vessel relations retain native IDs. The controlled
projection does not copy file bytes. Company and full captured asset scope apply
to each source, approval record, projection, report and file delivery.


## MG-SP08 actual native relationships

```mermaid
erDiagram
  MG_VOYAGE ||--o{ MG_LAYTIME_CASE : permanent_source
  MG_CHARTER_FIXTURE ||--o{ MG_LAYTIME_CASE : derived_fixed_contract
  MG_LAYTIME_CASE ||--o{ MG_LAYTIME_OPERATION : inputs
  MG_VOYAGE_PORT_CALL ||--o{ MG_LAYTIME_OPERATION : permanent_port
  MG_VOYAGE_EVENT ||--o{ MG_LAYTIME_OPERATION : filed_NOR_start_completion
  MG_LAYTIME_CASE ||--o{ MG_LAYTIME_CALENDAR_WINDOW : explicit_calendar
  MG_LAYTIME_CASE ||--o{ MG_LAYTIME_EXCEPTION : referenced_clause
  MG_LAYTIME_CASE ||--o{ MG_LAYTIME_RESULT : immutable_snapshots
  MG_LAYTIME_CASE ||--o| MG_LAYTIME_CASE : one_successor
```

The statement and result retain company/currency from their original source;
source anchors cannot rebind around active or archived historical statements.
There is no new ledger or invoice relation from calculation in this subset.
