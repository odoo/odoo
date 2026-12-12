"""Policy map of the Odoo methods PortAuth guards for agents (W6.4).

Each row documents the context derived by its adapter: models/purchase_order_line.py
(write), models/account_move.py (action_post), and models/account_payment.py
(account.payment.register.action_create_payments). Tests keep the policy map
aligned with the adapters.
"""

POLICY_MAP = (
    {
        "method": "purchase.order.line.write",
        "operation": "purchase_order:write_line",
        "resource": "/purchase-orders/{encoded-po-name}/lines/{line-id}",
        "state_read": (
            "The line's draft purchase order, the line's product, quantity, UoM, discount and taxes, "
            "the order's vendor reference, currency and company, the product's attributes, "
            "and the order total projected with the proposed price and product."
        ),
        "context_fields": (
            "vendorRef", "amount", "committedAmount", "priceIncreasePct", "authorizationContext", "productId",
            "substituteAttributes",
        ),
        "constraints_checked": (
            "Odoo sends vendorRef, amount, committedAmount, priceIncreasePct and authorizationContext (poId, lineId, "
            "originalPrice, currency); the engine applies the limits the presented chain carries. Preview checks send "
            "committedAmount as zero, while the guarded write sends the proposed order total for cumulative accounting. "
            "Today's profiles (portauth_chain/profiles.py) carry an approved-vendor list, an amount cap of 12000, a "
            "priceIncreasePct cap of 5, the signed authorizationContext values, and an exact productId constraint "
            "added by Delegation 1 from the seeded Odoo substitute product. Child credentials preserve that binding. "
            "substituteAttributes are sent from trusted product-master values but are not individually bound."
        ),
        "downstream_records": (
            "The purchase order line and the purchase order totals."
        ),
    },
    {
        "method": "account.move.action_post",
        "operation": "vendor_bill:post",
        "resource": "/vendor-bills/{bill-id}",
        "state_read": (
            "The draft vendor bill, its single product line and the purchase order line it came from, "
            "the order's vendor, company and currency, and the bill total against the order total."
        ),
        "context_fields": (
            "vendorRef", "amount", "priceIncreasePct", "productId", "authorizationContext", "billId",
        ),
        "constraints_checked": (
            "Odoo sends vendorRef, the bill total as amount, priceIncreasePct, the matched purchase-line product as "
            "productId, authorizationContext and the bill's id as "
            "billId; the engine applies the limits the presented chain carries. Today's d2 profile binds billId to the "
            "signed bill exactly, carries the root's amount cap of 12000, and its validity interval is the posting "
            "window."
        ),
        "downstream_records": (
            "The posted account.move, its sequence number and its journal items."
        ),
    },
    {
        "method": "account.payment.register.action_create_payments",
        "operation": "vendor_payment:register",
        "resource": "/vendor-bills/{bill-id}/payments",
        "state_read": (
            "The wizard's bill, journal and journal type, amount, payment difference, company, currency, partner, partner "
            "bank and payment date; and the posted bill's residual, payment state, company, currency, vendor and purchase "
            "order relation."
        ),
        "context_fields": (
            "vendorRef", "amount", "priceIncreasePct", "productId", "authorizationContext", "billId", "journalCode",
        ),
        "constraints_checked": (
            "Before the verifier, the adapter refuses locally unless the chain carries the exact billId of the bill, the "
            "amount equals the bill's residual with no payment difference, the wizard's company, currency, vendor and "
            "partner bank match the bill, and the journal is a bank or cash journal. Odoo then sends the actual amount, "
            "journal code, bill and PO bindings, the matched purchase-line product as productId, and the engine applies "
            "the limits the presented chain carries. Today's "
            "d3 profile mints a payment credential with an amount cap of 8000, a journalCode list of BNK1 and an expiry "
            "of at most 30 minutes. d2 also carries vendor_payment:register, bounded only by d2's own limits: the root's "
            "12000 cap and no journal list. The shared gate requires the Payments principal to execute payment, so AP cannot pay directly with d2."
        ),
        "downstream_records": (
            "The account.payment, its journal entry, the partial reconcile, "
            "and the bill's payment_state and amount_residual."
        ),
    },
)
