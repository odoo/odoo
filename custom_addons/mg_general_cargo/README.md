# MG-MMS General Cargo — MG-SP06

Native Odoo19 general-cargo and breakbulk operations over the retained
`mg.shipment`, `mg.shipment.line` and `mg.voyage.cargo` identities. Vessel holds,
hatches, cranes, contacts, products, units and package types reuse their existing
native records.

## Cargo Operations Workspace

The General Cargo menu opens actual maritime shipment records in Kanban, list,
form, pivot and graph views. Its dedicated primary form preserves the native
shipment workflow and chatter. The original logistics shipment action and
non-maritime records retain their existing interface.

Cargo lines register commodity, gross/net weight in kilograms, package count,
dimensions, stowage factor, handling instructions and dangerous-goods references.
The package register binds each physical cargo package to its source line.
Voyage allocation planning uses metric tonnes and cubic metres, with explicit
cargo-line, hold, hatch and stowage references. Smart buttons open the actual
shipment packages, allocations, tallies and survey records.

Planning forms respect the backend planning lock, including committed voyages
linked to a shipment that still has a Draft shipment state. Views do not grant
permissions or replace the server's source, company or vessel checks.

## Loading, discharge and survey evidence

Tally and survey forms optionally bind a same-voyage port call and record a stated event time, server receipt, filing actor,
revision lineage and stored binary evidence. Filing makes the facts and bound
files permanent. A reasoned correction creates a new linked draft and keeps the
old report and its files with the old revision.

Allocation cards show the effective loaded, discharged and on-board quantities
calculated by the backend. Historical report revisions remain visible in their
registers. The planning pivot aggregates allocation planning quantities; it does
not add historical tally revisions into a second cargo balance.

Cargo condition, damage, shortage and securing observations preserve the stated
findings and their source reference. The vessel's approved loading and securing
plans and verified technical limits remain authoritative; this workspace does
not certify stability, structural strength or a legal claim.

## Accounting and inventory boundary

These records describe cargo transported for customers. Registering cargo,
packages or tally observations does not create company-owned inventory, stock
valuation or accounting entries. Financial recognition, claims and authorized
maritime document issuance belong to their relevant native integration phases.

## Languages and verification

Scoped maritime styles use the shared navy/blue/teal/gold palette, logical CSS
properties, responsive native layouts and the Odoo font stack. Arabic terms must
be exported and imported through the actual Odoo19 translation tools; the native
Arabic web client requires its standard `rtlcss` runtime dependency.

The project root coordinates clean installation, upgrades, business/security
tests, preservation, concurrency and bilingual browser evidence. Actual status
and release outcomes are recorded in `docs/26_IMPLEMENTATION_STATUS.md` and the
SP06 evidence reports. Source presence alone does not establish verification.
Enterprise/Odoo.sh and owner UAT remain separate gates.
