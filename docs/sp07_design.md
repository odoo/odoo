# MG-SP07 · Ports, agency and controlled maritime documents

Status: In Progress. This is an implementation contract, not installation evidence.
The owner merged PR9 as1b864228b38c9b18151ea06e2fedbceb49cc448e and subsequently
merged upstream Odoo19 as6e90cf7ccdc26623fbbe9b0894df340c31d502f3. The latter
changes2571 upstream files and no custom addon/script/project document. SP07
starts on that current target and must test the custom suite against its actual
runtime. SP06 evidence remains bound to its named earlier runtime/source.

Reuse mg.voyage.port.call (ETA/ETD/ATA/ATD, appointed-agent planning and protected
execution), mg.location and mg.shipment.document. Do not create another port-call
or shipment-file master. New agency appointment and PDA/FDA approval sources use
the existing policy/request/decision engine, explicit company routes and whole
voyage/cargo scope. Captured vessel scope must not narrow after parent changes.
Approved economic terms and filed document bytes are permanent; corrections
retain their predecessors and authority evidence. No seeded authority limits,
legal entities, accounts, real vessel names or provider credentials.

Agency scope: appointment and contract reference; agent/service/charge lines;
quoted PDA and claimed FDA; independent approvals; native registered-advance and
posted-vendor-bill references; immutable independent accounting review; native
invoice/payment drilldown. Gross reference totals describe the selected native
records, not recognized voyage expense, available budget or bank execution.
Native Accounting remains the only ledger. Whole invoices have one active case
association; split invoice allocation, global procure-to-pay/payment authority,
budget control, financial amendments and bank execution belong to the later
accounting/treasury slices and must not be asserted by an operational review.

Document scope: versioned controlled records for multiple maritime source types,
original-actor scope on source/history/files/reports, independently approved
content, configured issuing authority and native QWeb PDF artifacts. Existing
shipment document identities remain retained and bridge to the one controlled
artifact when applicable. Optional Documents/Sign require licensed source;
a stored PDF is not a negotiable legal eBL or a digital-signature integration.

Every source/action needs company/asset/contract validation, raw-state/default
forgery protection, actual native tests, responsive EN/AR views and evidence.
Critical tests cover shared-parent races, evidence freeze, scope revocation,
financial-reference consistency, issuance/revision authority and report bytes.
No SP07 capability is Verified until its complete native gates have executed.
