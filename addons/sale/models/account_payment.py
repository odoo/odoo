# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, fields, models
from odoo.tools import clean_context


class AccountPayment(models.Model):
    _inherit = "account.payment"

    sale_order_id = fields.Many2one(
        string="Sales Order",
        comodel_name="sale.order",
        readonly=True,
        copy=False,
        index="btree_not_null",
        check_company=True,
    )

    @api.depends("company_id", "sale_order_id")
    def _compute_available_journal_ids(self):
        """Override of `account` to offer the journals of the order's company."""
        order_payments = self.filtered("sale_order_id")
        super(AccountPayment, self - order_payments)._compute_available_journal_ids()
        for company, payments in order_payments.grouped("company_id").items():
            super(AccountPayment, payments.with_company(company))._compute_available_journal_ids()

    @api.depends("journal_id", "sale_order_id")
    def _compute_currency_id(self):
        """Override of `account` to keep the currency of the order, whatever the journal."""
        order_payments = self.filtered("sale_order_id")
        super(AccountPayment, self - order_payments)._compute_currency_id()
        for payment in order_payments:
            payment.currency_id = payment.sale_order_id.currency_id

    def action_post(self):
        """Override of `account` to pay the invoices of the orders and confirm paid quotations."""
        res = super().action_post()
        orders = self.sale_order_id.with_context(clean_context(self.env.context))
        orders.invoice_ids.filtered(
            lambda invoice: invoice.state == "posted"
        )._reconcile_order_payments()
        orders.filtered(
            lambda order: (
                order.state in ("draft", "sent") and order._is_confirmation_amount_reached()
            )
        ).sudo().action_confirm()  # Invoicing users may not have the rights to confirm orders
        return res

    def _get_paid_sale_orders(self):
        """Return the orders paid, directly or by the online transaction or its source."""
        transaction = self.payment_transaction_id
        return (
            self.sale_order_id | (transaction.source_transaction_id or transaction).sale_order_ids
        )
