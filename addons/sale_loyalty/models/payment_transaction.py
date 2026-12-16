# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import ValidationError

from odoo.addons.payment_loyalty.const import PROVIDER_CODES


class PaymentTransaction(models.Model):
    _inherit = "payment.transaction"

    def _post_process(self):
        """Override of `sale` to not send the payment mail for loyalty card transactions."""
        gift_card_txs = self.filtered(lambda tx: tx.provider_code in PROVIDER_CODES)
        super(PaymentTransaction, self - gift_card_txs)._post_process()
        super(
            PaymentTransaction, gift_card_txs.with_context(skip_payment_succeeded_mail=True)
        )._post_process()

    def _can_pay_with_loyalty_card(self):
        """Override of `payment_loyalty` to debit loyalty cards for the payments of orders."""
        return bool(self.sale_order_ids) or super()._can_pay_with_loyalty_card()

    def _pay_with_loyalty_card(self, card):
        """Override of `payment_loyalty` to not pay the products that top up the card.

        The transaction amount is reduced to the amount of the order that the card can pay.
        """
        self.ensure_one()
        if self.state == "draft" and len(self.sale_order_ids) == 1:
            payable_amount = self.sale_order_ids._get_loyalty_card_payable_amount(card)
            if self.currency_id.compare_amounts(payable_amount, 0) <= 0:
                raise ValidationError(
                    self.env._(
                        "The card %(code)s can't pay the rest of this order.", code=card.code
                    )
                )
            if self.currency_id.compare_amounts(self.amount, payable_amount) > 0:
                self.with_context(
                    payment_safe_write=True  # No API call was made; safe to replay
                ).amount = self.currency_id.round(payable_amount)
        return super()._pay_with_loyalty_card(card)

    def _check_amount_and_confirm_order(self):
        """Override of `sale` to not confirm the orders when a loyalty card amount is held.

        The customer may still change the order; it is confirmed when they complete the checkout.
        The loyalty cards debited from the payment form confirm the orders like other payments.
        """
        return super(
            PaymentTransaction,
            self.filtered(lambda tx: tx.provider_code not in PROVIDER_CODES or tx.state == "done"),
        )._check_amount_and_confirm_order()

    @api.model
    def _cron_void_abandoned_gift_card_holds(self):
        """Release the loyalty card amounts held for more than one day by quotations."""
        self.search([
            ("provider_code", "in", PROVIDER_CODES),
            ("state", "=", "authorized"),
            ("last_state_change", "<", fields.Datetime.now() - timedelta(days=1)),
            ("sale_order_ids.state", "in", ("draft", "sent")),
        ])._void_gift_card_holds()
