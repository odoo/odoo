# MG-MMS Chartering Desk — MG-SP04

Native Odoo 19 commercial fixtures consume existing Sales quotations and CRM
opportunities. The suite adds maritime vessel scope, a laycan window, cargo
planning, an activated contract version and independent approval evidence.
Native Sales remains authoritative for prices, taxes, customer invoicing and
order confirmation. No separate billing engine or ledger is created.

## Operating cycle

1. Prepare an opportunity and a draft or sent native Sales quotation.
2. Create a fixture referencing that quotation. Select existing vessels and an
   activated agreement covering every vessel and the entire laycan window.
3. Submit the fixture under a company-specific approval policy. An independent
   approver reviews the captured terms.
4. A Chartering Manager fixes the approved fixture. The same guard protects
   confirmation through native Sales; the order is confirmed once.
5. Create invoices through native Sales. Cancelling a fixture cancels its order;
   posted invoices remain subject to standard Accounting workflows.

Before fixing, return a submitted fixture to preparation before editing its
maritime terms. Material changes to the native quotation invalidate existing
approval. Fixed and cancelled commercial terms remain historical. Create a new
quotation and fixture for revised commitments.

## Security and evidence

All covered vessels must be accessible to an assigned-vessel user, including
archived assets. The source, native quotation, linked opportunity, approval
history and private attachments intersect native company permissions. Routine
CRM and Sales documents without maritime scope retain their native behavior.
Adding accounting or other groups does not remove global vessel restrictions.

Private fixture evidence consists of stored binary files. Submission freezes
its content and binding permanently. Standard customer-facing Sales sharing is
separate from private internal maritime approval evidence.

Chartering User grants the shared maritime operational role and native Sales
access. Chartering Manager adds explicit fixing/cancellation and commercial
configuration authority. These groups confer no accounting-posting authority.
Independent approval policies and monetary limits must be configured; none are
seeded as effective company policy.

## Views and language

Native Kanban, list, form, search, count pivot and count graph views use actual
records. Vessel 360 and native Sales/CRM smart buttons open accessible sources.
The shared commercial SCSS is scoped to these workspaces and uses logical
spacing for RTL. Arabic translations cover the implemented interface and server
messages. Monetary comparisons require a common currency; counts are the
initial pivot/graph measures.

## Boundaries

- This slice covers fixture approval and confirmation, not the complete
  charter-party, hire-schedule, brokerage, laytime or commercial-claims lifecycle.
- Native final/service invoicing is the billing path. Post-fix downpayment lines
  change frozen commercial terms and are rejected until a typed bridge is
  implemented and tested.
- Existing invoice history prevents retrospective fixture binding. Invoice
  quantities remain within approved quotation quantities. Native Sales refund
  approval is not implemented; credit notes use authorized native Accounting.
- Enterprise Documents/Sign, legal eBL, market data and provider integrations
  are not implemented by this module.
- Community runtime evidence does not establish Enterprise or Odoo.sh acceptance.

Read the project requirement register, test report and known limitations for
actual verification status. Owner UAT is required before Accepted status.
