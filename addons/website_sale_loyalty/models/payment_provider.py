# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, models
from odoo.http import request


class PaymentProvider(models.Model):
    _inherit = "payment.provider"

    @api.model
    def _can_pay_with_loyalty_cards(self, sale_order_id=None, **kwargs):
        """Override of `sale_loyalty` to not debit loyalty cards from the payment form of the cart.

        In the checkout, gift cards are applied with their code, and eWallets from the cart, outside
        of the payment form.

        :param int sale_order_id: The paid sales order, if any, as a `sale.order` id.
        """
        if (
            sale_order_id
            and request
            and hasattr(request, "cart")  # Only set on frontend requests
            and request.cart.id == sale_order_id
        ):
            return False
        return super()._can_pay_with_loyalty_cards(sale_order_id=sale_order_id, **kwargs)
