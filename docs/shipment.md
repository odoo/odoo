# Unified shipments and containers — implementation scope

`mg_shipment` is the independent shipment source of truth. It depends on shared
logistics data, standard products and standard analytic accounting; it does not
depend on maritime or road transport. Transport domain add-ons may reference a
shipment and extend its legs without creating another shipment register.

Implemented:

- Unique group sequence and company-scoped shipment reference, customer, shipper,
  consignee, origin, destination, service and standard analytic account link.
- Cargo lines using standard products and units, positive quantities,
  nonnegative gross kilograms / cubic metres, dangerous goods markers.
- Ordered sea, road, rail, air, warehouse and other legs, carrier, planned and
  actual timestamps with chronology validation.
- Draft → planned → in transit → delivered operational workflow. Planning needs
  cargo and legs; delivery requires recorded actual completion of every leg.
  Draft/planned cancellation is supported. Direct state writes and malicious
  context defaults are rejected server-side. Native Odoo 19 row locking protects
  transitions and concurrent cargo mutations.
- Cargo and routing are locked after planning. Actual leg timestamps remain
  editable until delivery. Document revisions and immutable milestones can still
  be added after delivery. Correction events preserve original history.
- Private shipment-bound attachment references, document type, number and unique
  positive revision. The document revision and referenced attachment payload,
  binding and sharing flags cannot be overwritten or deleted. A narrow elevated
  existence lookup in the attachment guard protects evidence even from callers
  without shipment document access; it never elevates attachment content access.
- Company record rules on every company-scoped model, checked cross-company
  relations, no reparenting of child records, no deletion of used shipments.
- Native list/form/search views and chatter; no custom front-end runtime.

`mg_container` adds a single globally unique container number register with
company isolation, configurable ISO types and dimensions, optional ISO 6346
format/category/check-digit validation, owner and lessor, seal, condition,
empty/laden state, gross weight and VGM verification metadata. Standard ISO
validation can be disabled for equipment outside the standard's scope; this is
an explicit recorded field rather than an automatic acceptance of invalid codes.

Container gate-in, gate-out, transfer and interchange records update the current
location/shipment atomically. The native Odoo asset row lock protects the previous
location snapshot; origins cannot be forged, movements cannot predate the latest
movement, and journal records cannot be edited/deleted. A scoped external
reference uniqueness constraint rejects repeated events. The movement's
responsible party and creator identify custody reporting. A failed operation
rolls back both journal and asset changes in the Odoo transaction.

Actual cost/revenue ledgers are deliberately not duplicated here. Operational
delivery does not assert that delivery terms, invoicing, reconciliation or
financial settlement are complete. Finance bridging belongs to the standard
accounting integration module. The document register records supplied documents;
it does not issue a legally authorized bill of lading, provide digital signing,
or certify the document's legal validity.

## Not yet implemented in these two modules

- Consolidation/deconsolidation quantities, parent/child shipment splits and
  allocation reconciliation across partial dispatches.
- Booking/forwarding inquiry, carrier quotation comparison and service-level
  agreements; pricing/tariffs, contractual waiting/storage charges.
- Container demurrage, detention and storage accrual calculations (these are
  separate commercial concepts and have no placeholder financial totals).
- Automatic legal document issuance, QWeb printing, signatures, approval of legal
  documents, formal customs submissions or customs provider integration.
- POD capture and customer/driver portal access. A completed leg is an operational
  milestone only; road POD requirements belong to the road transport add-on.
- Production migrations, load testing, comprehensive Arabic translation, and
  transaction contention tests using two independent PostgreSQL connections.

## Verification

Post-install Odoo `TransactionCase` tests cover state and context bypasses,
required operational completion, cargo locking, cross-company relations and
visibility, immutable events/document revisions, attachment resource binding,
ISO checks, configured gross weight limits, VGM metadata, movement origins,
location updates, backdating, protected defaults and journal immutability.
See the suite verification report for actual executed results. Static compilation
alone is not evidence of successful Odoo installation.
