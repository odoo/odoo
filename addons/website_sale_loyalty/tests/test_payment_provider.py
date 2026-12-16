# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.tests import tagged

from odoo.addons.payment_loyalty.tests.common import publish_loyalty_provider
from odoo.addons.website_sale.tests.common import MockRequest, WebsiteSaleCommon


@tagged("post_install", "-at_install")
class TestPaymentProvider(WebsiteSaleCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.gift_card_provider = publish_loyalty_provider(cls.env, "gift_card", cls.env.company)

    def _find_order_form_providers(self, order):
        """Return the providers of the payment form of the order, while the cart is open."""
        with MockRequest(self.env, website=self.website) as request:
            request.cart = self.cart
            return (
                self
                .env["payment.provider"]
                .sudo()
                ._find_available_providers(
                    order.company_id.id,
                    order.partner_id.id,
                    order.amount_total,
                    currency_id=order.currency_id.id,
                    sale_order_id=order.id,
                )
            )

    def test_gift_card_provider_is_hidden_from_checkout_payment_form(self):
        self.assertNotIn(self.gift_card_provider, self._find_order_form_providers(self.cart))

    def test_gift_card_provider_is_shown_in_payment_form_of_other_order(self):
        other_order = self.cart.copy()
        self.assertIn(self.gift_card_provider, self._find_order_form_providers(other_order))
