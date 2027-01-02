# MG-MMS Voyage Control — MG-SP05

Native Odoo19 extensions for voyage planning, independent passage and port-call
execution, daily vessel reporting and immutable operational evidence. This bridge
depends on the existing commercial/governance profile and preserves the technical
identities of `mg.voyage`, its legs, events, cargo and noon reports.

## Native workspaces

The Voyage Control Center adds actual-record Kanban, list, calendar, graph, pivot
and form views. Counts never add monetary values from different currencies.
Voyage status, passage state and port-call state remain distinct. Planned ETA/ETD
and server-recorded ATA/ATD are displayed separately. Existing native voyage
menus and actions retain their XML IDs.

Readiness records preserve configured checks at a specific time. Administrative
close/reopen records preserve reviewer and source evidence. These records do not
certify statutory readiness or complete accounting close, and do not replace the
master's legal and technical responsibilities.

## Reports and planning

Daily vessel reports preserve event, issue, receipt and recorded clocks.
Position presence is explicit; unknown location does not assert a measured0/0.
Filing freezes the reported facts. An authorized correction creates a linked
new draft; the previous filed report remains available. UUID/digest replay checks
are connected API behavior, not offline data capture or ship-to-shore sync.
Fuel consumption and remaining-on-board figures are reported observations and
create no stock moves or accounting costs.

Budget-basis and forecast histories capture approved SP04 estimates in their
stated currency. They do not reserve available budget, establish commitments,
recognize revenue or post journal entries. Actual financial close, port-agency
PDA/FDA, full bunker reconciliation and offline synchronization remain separate
implementation phases.

## Access and languages

Native company, assigned-vessel and complete commercial-source rules apply to
records and their evidence. UI visibility does not grant workflow authority.
The scoped maritime styles use logical CSS properties and the native Odoo font
stack. Arabic requires Odoo's standard `rtlcss` runtime dependency; English and
Arabic terms must be exported/imported with the actual Odoo19 translation tools.

Implementation is **Implemented — Not Verified** until the root-coordinated
installation, upgrade, security, concurrency and bilingual UI evidence passes.
Enterprise/Odoo.sh and owner UAT remain separate gates. No production data or
external provider credentials are included.
