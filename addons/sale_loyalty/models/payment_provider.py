# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, models


class PaymentProvider(models.Model):
    _inherit = "payment.provider"

    @api.model
    def _can_pay_with_loyalty_cards(self, sale_order_id=None, **kwargs):
        """Override of `payment_loyalty` to debit loyalty cards from the payment form of orders.

        :param int sale_order_id: The paid sales order, if any, as a `sale.order` id.
        """
        return bool(sale_order_id) or super()._can_pay_with_loyalty_cards(**kwargs)
