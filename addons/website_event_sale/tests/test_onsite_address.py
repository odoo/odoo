# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.tests import tagged

from odoo.addons.event_sale.tests.common import OnsiteAddressCommon
from odoo.addons.website_sale.controllers.main import WebsiteSale
from odoo.addons.website_sale.tests.common import WebsiteSaleCommon


@tagged('post_install', '-at_install')
class TestWebsiteEventSaleOnsiteAddress(OnsiteAddressCommon, WebsiteSaleCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        cls.WebsiteSaleController = WebsiteSale()

    def _create_cart(self, *lines, customer=None):
        return self._create_so(
            partner_id=(customer or self.customer).id,
            order_line=self._line_commands(lines),
        )

    def test_cart_with_ticket_checks_goods_quantities(self):
        """The goods of carts with tickets are collected at the venue instead of being delivered,
        but their quantities are still checked."""
        self.t_shirt.sudo().minimum_quantity = 2
        cart = self._create_cart(self._ticket_line(self.event), self.t_shirt)
        t_shirt_line = cart.order_line.filtered(lambda line: line.product_id == self.t_shirt)
        self.assertFalse(cart._has_deliverable_products())

        with self.mock_request(user=self.customer_user, sale_order_id=cart.id):
            self.assertFalse(cart._is_cart_ready_for_checkout())
            self.assertIn('minimum quantity', cart._join_alert_messages())

            t_shirt_line.product_uom_qty = 2
            self.assertTrue(cart._is_cart_ready_for_checkout())

    def test_adding_ticket_removes_delivery_method(self):
        cart = self._create_cart(self.t_shirt)
        cart._set_delivery_method(self.carrier)
        self.assertTrue(cart.order_line.filtered('is_delivery'))

        with self.mock_request(user=self.customer_user, sale_order_id=cart.id) as request:
            request.cart._cart_add(
                self.ticket_product.id,
                quantity=1,
                event_ticket_id=self.event.event_ticket_ids.id,
            )

        self.assertFalse(cart.carrier_id)
        self.assertFalse(cart.order_line.filtered('is_delivery'))

    def test_removing_ticket_restores_customer_address(self):
        cart = self._create_cart(self._ticket_line(self.event), self.t_shirt)
        ticket_line = cart.order_line.filtered('event_id')
        self.assertOnsiteAddress(cart.partner_shipping_id, self.venue)

        with self.mock_request(user=self.customer_user, sale_order_id=cart.id) as request:
            request.cart._cart_update_line_quantity(line_id=ticket_line.id, quantity=0)

            self.assertEqual(cart.partner_shipping_id, self.customer)
            self.assertEqual(cart.order_line.tax_ids, self.export_tax)
            self.assertEqual(request.fiscal_position, self.foreign_fiscal_position)

    def test_customer_cannot_change_delivery_address(self):
        cart = self._create_cart(self._ticket_line(self.event), self.t_shirt)
        onsite_address = cart.partner_shipping_id
        self.assertOnsiteAddress(onsite_address, self.venue)

        with self.mock_request(user=self.customer_user, sale_order_id=cart.id):
            self.WebsiteSaleController.shop_update_address(
                partner_id=self.customer.id,
                address_type='delivery',
            )

        self.assertEqual(cart.partner_shipping_id, onsite_address)

    def test_guest_gets_onsite_address_at_address_step(self):
        cart = self._create_cart(self._ticket_line(self.event), customer=self.public_partner)
        self.assertEqual(cart.partner_shipping_id, self.venue)

        with self.mock_request(sale_order_id=cart.id) as request:
            request.httprequest.method = 'POST'
            self.WebsiteSaleController.shop_address_submit(
                name='Belgian Guest',
                email='guest@example.com',
                phone='+32 470 65 43 21',
                street='1 Guest Street',
                city='Brussels',
                zip='1000',
                country_id=self.belgium.id,
                address_type='billing',
            )

        guest = cart.partner_id
        self.assertNotEqual(guest, self.public_partner)
        self.assertOnsiteAddress(cart.partner_shipping_id, self.venue, customer=guest)
        self.assertEqual(cart.order_line.tax_ids, self.local_tax)

    def test_login_keeps_onsite_address_and_its_taxes(self):
        """Logging in clears the session's fiscal position, which the shop uses to show the taxes.
        It must then be the fiscal position of the cart that the customer gets back, delivered at
        the venue, not theirs, even though logging in doesn't change the cart's."""
        cart = self._create_cart(self._ticket_line(self.event), self.t_shirt)

        with self.mock_request(user=self.customer_user) as request:
            self.assertEqual(request.cart, cart)
            self.assertEqual(request.fiscal_position, cart.fiscal_position_id)
            self.assertNotEqual(request.fiscal_position, self.foreign_fiscal_position)

        self.assertOnsiteAddress(cart.partner_shipping_id, self.venue)
        self.assertEqual(cart.order_line.tax_ids, self.local_tax)

    def test_ticket_cart_is_taxed_at_venue_without_delivery(self):
        cart = self._create_cart(self.t_shirt)
        self.assertTrue(cart._has_deliverable_products())

        with self.mock_request(user=self.customer_user, sale_order_id=cart.id) as request:
            request.cart._cart_add(
                self.ticket_product.id,
                quantity=1,
                event_ticket_id=self.event.event_ticket_ids.id,
            )

            self.assertOnsiteAddress(cart.partner_shipping_id, self.venue)
            self.assertFalse(cart._has_deliverable_products())
            self.assertEqual(cart.order_line.tax_ids, self.local_tax)
            self.assertEqual(request.fiscal_position, cart.fiscal_position_id)

    def test_ticket_prices_show_venue_taxes_on_websites(self):
        """The event pages show the tickets with the taxes of their venue, where they are taxed."""
        local_ticket = self.event.event_ticket_ids
        abroad_ticket = self.abroad_event.event_ticket_ids

        with self.mock_request(user=self.customer_user) as request:
            self.assertEqual(request.fiscal_position, self.foreign_fiscal_position)
            tickets = request.env['event.event.ticket'].sudo().browse(
                (local_ticket + abroad_ticket).ids
            )
            local_price, abroad_price = tickets.mapped('total_price_reduce_taxinc')

        self.assertAlmostEqual(local_price, local_ticket.price_reduce * 1.15)
        self.assertAlmostEqual(abroad_price, abroad_ticket.price_reduce)
        self.assertAlmostEqual(
            abroad_ticket.sudo().total_price_reduce_taxinc,
            abroad_ticket.price_reduce * 1.15,
            msg='Out of websites, the tickets keep the taxes of their product.',
        )

    def test_ticket_page_and_cart_share_the_fiscal_position(self):
        """The event page prices the tickets with the fiscal position of the customer's copy of the
        venue, like the cart, not with the venue's own, e.g. from its tax ID."""
        self._set_business_venue_abroad()

        with self.mock_request(user=self.customer_user) as request:
            page_fiscal_position = request.env.website._get_onsite_fiscal_position(
                self.abroad_venue
            )
        cart = self._create_cart(self._ticket_line(self.abroad_event))

        self.assertEqual(cart.fiscal_position_id, self.foreign_fiscal_position)
        self.assertEqual(page_fiscal_position, cart.fiscal_position_id)

    def test_crossed_out_ticket_price_has_the_venue_taxes(self):
        """The undiscounted price, struck through next to a discounted one, has the taxes of the
        venue as well."""
        abroad_ticket = self.abroad_event.event_ticket_ids

        with self.mock_request(user=self.customer_user) as request:
            ticket = request.env['event.event.ticket'].sudo().browse(abroad_ticket.id)
            website_price = ticket.total_price_incl

        self.assertAlmostEqual(website_price, abroad_ticket.price)
        self.assertAlmostEqual(
            abroad_ticket.sudo().total_price_incl,
            abroad_ticket.price * 1.15,
            msg='Out of websites, the tickets keep the taxes of their product.',
        )
