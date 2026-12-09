# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import Command, fields, models
from odoo.exceptions import ValidationError


class AccountPayment(models.Model):
    _inherit = "account.payment"

    loyalty_card_id = fields.Many2one(
        string="Gift Card", comodel_name="loyalty.card", readonly=True, index="btree_not_null"
    )

    # === ACTION METHODS === #

    def action_post(self):
        """Override of `account_payment` to debit the gift card of gift card payments.

        Like payments by token, the payment is posted first and then paid by a transaction, whose
        post-processing cancels the payment should the transaction fail.
        """
        res = super().action_post()

        payments_need_tx = self.filtered(
            lambda p: p.loyalty_card_id and not p.payment_transaction_id
        )

        for payment in payments_need_tx.sudo():
            # Retry on a concurrent debit, not spend the balance twice
            payment.loyalty_card_id._lock_balance()
            payment._check_gift_card_balance()
            payment._create_gift_card_transaction()

        return res

    # === BUSINESS METHODS === #

    def _check_gift_card_balance(self):
        """Ensure that the gift card can pay the payment amount.

        Note: self.ensure_one()

        :return: None
        :raise ValidationError: If the currencies differ or the available balance is insufficient.
        """
        self.ensure_one()

        card = self.loyalty_card_id
        if card.currency_id != self.currency_id:
            raise ValidationError(
                self.env._(
                    "The gift card %(code)s is in %(card_currency)s and can't pay in %(currency)s.",
                    code=card.code,
                    card_currency=card.currency_id.name,
                    currency=self.currency_id.name,
                )
            )

        if self.currency_id.compare_amounts(self.amount, 0) <= 0:
            raise ValidationError(
                self.env._("The gift card %(code)s has no balance left.", code=card.code)
            )

        available_amount = card._get_available_amount()
        if self.currency_id.compare_amounts(self.amount, available_amount) > 0:
            raise ValidationError(
                self.env._(
                    "The gift card %(code)s only has %(amount)s available.",
                    code=card.code,
                    amount=self.currency_id.format(amount=available_amount),
                )
            )

    def _create_gift_card_transaction(self):
        """Create the transaction that debits the gift card and process it immediately.

        Note: self.ensure_one()

        :return: The gift card transaction.
        :rtype: payment.transaction
        """
        self.ensure_one()

        provider = self.payment_method_line_id.payment_provider_id
        tx = self.env["payment.transaction"].create({
            "provider_id": provider.id,
            "payment_method_id": provider.payment_method_ids[:1].id,
            "reference": self.env["payment.transaction"]._compute_reference(
                provider_code=provider.code, prefix=self.memo
            ),
            "amount": self.amount,
            "currency_id": self.currency_id.id,
            "partner_id": self.partner_id.id,
            "operation": "offline",
            "payment_id": self.id,
            "loyalty_card_id": self.loyalty_card_id.id,
            "invoice_ids": [Command.set(self.invoice_ids.ids)],
        })
        self.payment_transaction_id = tx

        # There is no hold to capture: the card is debited right away, in the same request
        tx._process_gift_card_update("done")
        return tx
