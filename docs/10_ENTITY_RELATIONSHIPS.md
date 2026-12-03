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

The implemented agreement-version/party/cost topology is described below. Future contract version→voyage allocations→voyages; contract version→cargo allocations→shipments. These intermediaries permit many vessels/cargoes/voyages per contract without copying source identity. An estimate has immutable/revised versions. Voyage→port calls→agency account versions distinguishes port operations from itinerary. Contract version→laytime calculation→explained counting periods→commercial claim preserves reviewable contractual logic.

This second topology is planned, not an assertion that those tables exist. Recognition connects operational source to standard account move lines through a later bridge. Budget source keys track alternative stages, not a second general ledger.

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
