# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import timedelta

from odoo import Command
from odoo.exceptions import ValidationError
from odoo.fields import Datetime
from odoo.tests import HttpCase, tagged
from odoo.tools import mute_logger

from odoo.addons.base.tests.common import HttpCaseWithUserDemo
from odoo.addons.payment.tests.http_common import PaymentHttpCommon
from .common import TestWebsiteEventSaleCommon


@tagged('post_install', '-at_install')
class TestUi(HttpCaseWithUserDemo, TestWebsiteEventSaleCommon):
    _test_user_groups = (
        'base.group_user',
        'product.group_product_manager',
        'sales_team.group_sale_manager',  # FIXME: use sales_team.group_sale_salesman
    )

    _test_user_name = 'Test Sales & Product Manager'

    def setUp(self):
        super().setUp()

        if self.env['ir.module.module']._get('payment_custom').state != 'installed':
            self.skipTest("Transfer provider is not installed")

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        cls.env.ref('payment.payment_provider_transfer').sudo().write({
            'is_live': True,
            'is_published': True,
        })

        cls.env['event.event.ticket'].sudo().create({
            'name': 'VIP',
            'event_id': cls.event_2.id,
            'product_id': cls.env.ref('event_product.product_product_event').id,
            'end_sale_datetime': (Datetime.today() + timedelta(90)).strftime('%Y-%m-%d'),
            'price': 1500.0,
            'seats_max': 12,
            'limit_max_per_order': 11,
        })

        cls.event_3 = cls.env['event.event'].create({
            'name': 'Last ticket test',
            'user_id': cls.env.ref('base.user_admin').id,
            'date_begin': (Datetime.today() + timedelta(days=5)).strftime('%Y-%m-%d 07:00:00'),
            'date_end': (Datetime.today() + timedelta(days=5)).strftime('%Y-%m-%d 16:30:00'),
            'website_published': True,
        })

        cls.env['event.event.ticket'].sudo().create([{
            'name': 'VIP',
            'event_id': cls.event_3.id,
            'product_id': cls.env.ref('event_product.product_product_event').id,
            'end_sale_datetime': (Datetime.today() + timedelta(90)).strftime('%Y-%m-%d'),
            'price': 1500.0,
            'seats_max': 2,
        }])

        # flush event to ensure having tickets available in the tests
        cls.env.flush_all()

        (cls.env.ref('base.partner_admin') + cls.partner_demo).write({
            'street': '215 Vine St',
            'city': 'Scranton',
            'zip': '18503',
            'country_id': cls.env.ref('base.us').id,
            'state_id': cls.env.ref('base.state_us_39').id,
            'phone': '+1 555-555-5555',
            'email': 'admin@yourcompany.example.com',
        })

        cls.env['account.journal'].create({'name': 'Cash - Test', 'type': 'cash', 'code': 'CASH-T'})

    def test_admin(self):
        self.env['product.pricelist'].sudo().with_context(active_test=False).search([]).unlink()
        # Seen that:
        # - this test relies on demo data that are entirely in USD (pricelists)
        # - that main demo company is gelocated in US
        # - that this test awaits for hardcoded USDs amount
        # we have to force company currency as USDs only for this test
        self.cr.execute("UPDATE res_company SET currency_id = %s WHERE id = %s", [self.env.ref('base.USD').id, self.env.ref('base.main_company').id])
        self.env['product.pricelist'].sudo().create({'name': "Public Pricelist"})

        transfer_provider = self.env.ref('payment.payment_provider_transfer').sudo()
        transfer_provider.write({
            'is_live': True,
            'is_published': True,
        })

        self.start_tour("/event", 'event_buy_tickets', login="admin")

    def test_demo(self):
        self.env['product.pricelist'].sudo().with_context(active_test=False).search([]).unlink()
        transfer_provider = self.env.ref('payment.payment_provider_transfer').sudo()
        transfer_provider.write({
            'is_live': True,
            'is_published': True,
        })

        #  Ensure the use of USD (company currency)
        self.env['product.pricelist'].create({'name': "Public Pricelist"})

        self.start_tour("/event", 'event_buy_tickets', login="demo")

    def test_buy_last_ticket(self):
        transfer_provider = self.env.ref('payment.payment_provider_transfer').sudo()
        transfer_provider.write({
            'is_live': True,
            'is_published': True,
        })

        self.start_tour("/event", 'event_buy_last_ticket')

    def test_pricelists_different_currencies(self):
        self.env.user.group_ids += self.env.ref('product.group_product_pricelist')
        self.start_tour("/event", 'event_sale_pricelists_different_currencies', login='admin')
    # TO DO - add public test with new address when convert to web.tour format.


@tagged('post_install', '-at_install')
class TestRoutes(HttpCaseWithUserDemo, TestWebsiteEventSaleCommon, PaymentHttpCommon):

    _test_user_groups = (
        'base.group_user',
        'product.group_product_manager',
        'sales_team.group_sale_manager',  # FIXME: use sales_team.group_sale_salesman
    )

    _test_user_name = 'Test Sales & Product Manager'

    @mute_logger('odoo.http')
    def test_check_seats_avail_before_purchase(self):
        """Check that payments fails when there aren't enough seats available.
        - First check payment fails due to exceeding the ticket's limit
        - Then change to 2 unlimited tickets, which fails due to exceeding event limit
        - Finally do a successful purchase of a single ticket without limit
        """
        self.authenticate(None, None)

        self.ticket_2.sudo().write({
            'name': "VIP",
            'event_id': self.event.id,
            'seats_max': 1,
            'seats_limited': True,
        })
        self.event.sudo().write({
            'seats_max': 3,
            'seats_limited': True,
        })
        self.assertFalse(self.ticket.seats_limited)
        self.assertEqual(self.ticket_2.seats_available, 1)
        self.assertEqual(self.event.seats_available, 3)

        # Add VIP ticket to cart & create draft registration
        sale_order = self._create_so(
            order_line=[
                Command.create({
                    'product_id': self.ticket.product_id.id,
                    'event_id': self.event.id,
                    'event_ticket_id': self.ticket_2.id,
                })
            ]
        )
        registration = self.env['event.registration'].sudo().create({
            'state': 'draft',
            'partner_id': sale_order.partner_id.id,
            'event_id': self.event.id,
            'event_ticket_id': self.ticket_2.id,
            'sale_order_id': sale_order.id,
        })
        self.assertEqual(self.event.seats_taken, 0)
        self.assertEqual(self.event.event_ticket_ids.mapped('seats_taken'), [0, 0])

        # Sneaky Mitchell beats us to the punch
        self.event.sudo().registration_ids = [Command.create({
            'partner_id': self.partner_admin.id,
            'event_ticket_id': self.ticket_2.id,
            'state': 'done',
        })]
        self.assertEqual(self.event.seats_taken, 1)
        self.assertEqual(self.event.seats_available, 2)

        # Set up transaction values
        url = self._build_url(f'/shop/payment/transaction/{sale_order.id}')
        route_kwargs = {
            'provider_id': self.provider.id,
            'payment_method_id': self.payment_method.id,
            'token_id': None,
            'flow': 'direct',
            'tokenization_requested': False,
            'landing_route': '/shop/payment/validate',
            'access_token': sale_order._portal_ensure_token(),
        }

        # Payment should fail due to exceeding the VIP ticket limit
        result = self.make_jsonrpc_request(url, route_kwargs)
        self.assertEqual(result['state'], 'error')
        self.assertIn("There are not enough seats available", result['state_message'])

        # Double check that we hit the correct limit for ticket
        with self.assertRaises(ValidationError):
            self.event._verify_seats_availability([
                (slot, ticket, 1)
                for slot, ticket in self.env['event.registration'].sudo()._read_group(
                    [('id', 'in', self.event.registration_ids.ids)],
                    ['event_slot_id', 'event_ticket_id']
                )
            ])

        # Replace VIP ticket with 2 regular tickets
        sale_order.order_line.write({
            'product_id': self.ticket.product_id.id,
            'product_uom_qty': 2,
            'event_id': self.event.id,
            'event_ticket_id': self.ticket.id,
        })
        registration.event_ticket_id = self.ticket.id
        registration += registration.copy({'state': 'draft', 'sale_order_id': sale_order.id})

        # Sneaky Mitchell beats us to the punch again
        self.event.sudo().registration_ids = [Command.create({
            'partner_id': self.partner_admin.id,
            'event_ticket_id': self.ticket.id,
            'state': 'done',
        })]
        self.assertEqual(self.event.seats_taken, 2)
        self.assertEqual(self.event.seats_available, 1)

        # Payment should fail due to exceeding the event seat limit
        result = self.make_jsonrpc_request(url, route_kwargs)
        self.assertEqual(result['state'], 'error')
        self.assertIn("There are not enough seats available", result['state_message'])

        # Double check that we hit the correct limit for event
        with self.assertRaises(ValidationError):
            self.event._verify_seats_availability([
                (slot, ticket, 2)
                for slot, ticket in self.env['event.registration'].sudo()._read_group(
                    [('id', 'in', self.event.registration_ids.ids)],
                    ['event_slot_id', 'event_ticket_id']
                )
            ])

        # Payment should succeed when buying only one ticket
        sale_order.order_line.product_uom_qty = 1
        registration[1].unlink()
        self.make_jsonrpc_request(url, route_kwargs)
        registration.exists().write({'state': 'open'})
        self.assertEqual(self.ticket.seats_taken, 2)
        self.assertEqual(self.event.seats_taken, 3)


@tagged('post_install', '-at_install')
class TestCheckoutRoutesAlwaysOn(HttpCase):

    def test_checkout_routes_survive_disabled_ecommerce(self):
        """required checkout routes stay reachable to the public when eCommerce is disabled (event-ticket purchase relies on them)."""
        website = self.env.ref('base.default_website')
        website.sudo().disabled_module_ids = [
            Command.link(self.env['ir.module.module']._get('website_sale').id),
        ]
        # The feature-owned shop landing is 404'd by the disable gate...
        self.assertEqual(self.url_open('/shop', allow_redirects=False).status_code, 404)
        # ...but the checkout-flow routes stay reachable (they are `always_on`,
        # event-ticket purchase relies on them). They must not be 404'd by the
        # disable gate, nor bounced to /web/login by has_ecommerce_access() when
        # the website_sale module is disabled. They legitimately 3xx to the cart
        # on an empty cart, so we assert "reachable and not login-walled" rather
        # than a 200 for all of them.
        dependant_routes = (
            '/shop/cart',
            '/shop/checkout',
            '/shop/address',
            '/shop/payment',
            '/shop/confirmation',
            '/shop/pricelist?promo=',  # discount-code form on the cart page
            '/shop/print',  # print buttons on the confirmation page
            '/shop/print/invoice',
        )
        for route in dependant_routes:
            res = self.url_open(route, allow_redirects=False)
            self.assertNotEqual(res.status_code, 404, f"404 on required {route}")
            self.assertNotIn(
                '/web/login', res.headers.get('Location', ''),
                f"{route} should stay available to the public, not redirect to login",
            )
        # The cart page itself must fully render (checkout starts here).
        self.assertEqual(
            self.url_open('/shop/cart', allow_redirects=False).status_code, 200,
            "/shop/cart should render for the public when eCommerce is disabled",
        )
