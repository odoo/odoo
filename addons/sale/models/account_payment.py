# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import fields, models
from odoo.exceptions import UserError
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

    def _compute_available_journal_ids(self):
        """Override of `account` to offer the journals of the order's company."""
        order_payments = self.filtered("sale_order_id")
        super(AccountPayment, self - order_payments)._compute_available_journal_ids()
        for company, payments in order_payments.grouped("company_id").items():
            super(AccountPayment, payments.with_company(company))._compute_available_journal_ids()

    def _compute_currency_id(self):
        """Override of `account` to keep the currency of the order, whatever the journal."""
        order_payments = self.filtered("sale_order_id")
        super(AccountPayment, self - order_payments)._compute_currency_id()
        for payment in order_payments:
            payment.currency_id = payment.sale_order_id.currency_id

    def action_post(self):
        """Override of `account` to pay the invoices of the orders and confirm paid quotations."""
        if self.filtered(
            lambda payment: (
                payment.sale_order_id
                and payment.payment_token_id
                and payment.currency_id.is_zero(payment.amount)
            )
        ):
            raise UserError(self.env._("A saved card can't be charged an amount of zero."))
        res = super().action_post()
        self._process_order_payments()
        return res

    def _process_order_payments(self):
        """Pay the invoices of the orders of the payments and confirm the paid quotations."""
        orders = self.sale_order_id.with_context(clean_context(self.env.context))
        orders.invoice_ids.filtered(
            lambda invoice: invoice.state == "posted"
        )._reconcile_order_payments()
        orders._filtered_access("write").filtered(
            lambda order: (
                order.state in ("draft", "sent") and order._is_confirmation_amount_reached()
            )
        ).sudo().action_confirm()

    def _filtered_collected(self):
        """Return the posted payments whose charge on a saved card, if any, succeeded."""
        return self.filtered(
            lambda payment: (
                payment.state in ("paid", "reconciled")
                and payment.sudo().payment_transaction_id.state in (False, "done")
            )
        )
