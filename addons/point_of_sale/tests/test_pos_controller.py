# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.tests import tagged

from odoo.addons.mail.tests.common import mail_new_test_user
from odoo.addons.point_of_sale.tests.common import PosHttpCommon


@tagged('post_install', '-at_install')
class TestPoSController(PosHttpCommon):
    _test_user_groups = None  # FIXME list needed groups

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.wall_shelf.list_price = 10
        cls.portal_user = cls._create_new_portal_user()

    def test_qr_code_receipt(self):
        """This test make sure that no user is created when a partner is set on the PoS order.
            It also makes sure that the invoice is correctly created.
        """
        self.authenticate(None, None)
        self.new_partner = self.partner_full
        self.open_new_session()
        self.pos_order = self.create_pos_order([[self.wall_shelf.product_variant_id]], customer=self.new_partner)
        self.close_pos_session()
        get_invoice_data = {
            'access_token': self.pos_order.access_token,
            'name': self.new_partner.name,
            'email': "test@test.com",
            'vat': self.new_partner.vat,
            'street': "Test street",
            'city': "Test City",
            'zipcode': self.new_partner.zip,
            'country_id': self.new_partner.country_id.id,
            'state_id': self.new_partner.state_id.id,
            'phone': "123456789",
            'csrf_token': self.csrf_token()
        }
        self.url_open(f'/pos/ticket/validate?access_token={self.pos_order.access_token}', data=get_invoice_data)
        self.assertEqual(self.env['res.partner'].sudo().search_count([('name', '=', self.new_partner.name)]), 1)
        self.assertTrue(self.pos_order.is_singly_invoiced, "The pos order should have an invoice")
        self.assertTrue(len(self.pos_order.pos_reference) >= 12, "The pos reference should not be less than 12 characters")

    def test_qr_code_receipt_user_not_connected(self):
        """This test make sure that when the user is not connected (public user). Order should invoiced with public user data."""

        self.open_new_session()
        self.pos_order = self.create_pos_order(
            [[self.wall_shelf.product_variant_id]],
            pos_reference='2500-002-00002',
            ticket_code='inPoS',
        )
        self.close_pos_session()
        self.start_tour('/pos/ticket', 'invoicePoSOrderWithSelfInvocing', login=None)
        self.assertTrue(self.pos_order.account_move, "The pos order should have an invoice after self invoicing")
        self.assertNotEqual(self.pos_order.account_move, self.pos_order.session_id.move_ids)

    def test_qr_code_receipt_anonymous_cannot_modify_partner_with_user(self):
        """An anonymous user must not be able to modify a partner that is linked to a user, but still gets the invoice."""
        self.authenticate(None, None)
        self.new_partner_user = mail_new_test_user(
            self.env,
            name=self.partner_full.name,
            login='my_partner',
            partner_id=self.partner_full.id,
            email=self.partner_full.email,
            groups='base.group_portal',
        )
        self.new_partner = self.partner_full
        self.new_partner.write({
            'street': 'Original street',
            'city': 'Original City',
            'zip': '12345',
            'phone': '000000000',
            'state_id': self.env.ref('base.state_us_1').id,
            'country_id': self.env.ref('base.us').id,
        })
        original_name = self.new_partner.name
        original_email = self.new_partner.email
        self.open_new_session()
        self.pos_order = self.create_pos_order([[self.wall_shelf.product_variant_id]], customer=self.new_partner)
        self.close_pos_session()
        form_data = {
            'access_token': self.pos_order.access_token,
            'name': 'new name',
            'email': 'newemail@test.com',
            'street': 'new street',
            'city': 'new City',
            'zipcode': '99999',
            'country_id': self.env.ref('base.us').id,
            'state_id': self.env.ref('base.state_us_1').id,
            'phone': '999999999',
            'csrf_token': self.csrf_token(),
        }
        res = self.url_open(f'/pos/ticket/validate?access_token={self.pos_order.access_token}', data=form_data)
        self.assertEqual(self.new_partner.name, original_name)
        self.assertEqual(self.new_partner.email, original_email)
        self.assertEqual(self.new_partner.street, 'Original street')
        self.assertEqual(self.new_partner.city, 'Original City')
        self.assertEqual(self.new_partner.zip, '12345')
        self.assertEqual(self.new_partner.phone, '000000000')
        self.assertTrue(self.pos_order.account_move, "The pos order should have an invoice")
        self.assertTrue("my/invoices" in res.url)

    def test_qr_code_receipt_create_customer(self):
        """Submitting invoice details creates a customer for an anonymous order."""
        self.authenticate(None, None)
        self.open_new_session()
        self.pos_order_2 = self.create_pos_order([[self.wall_shelf.product_variant_id]])
        self.close_pos_session()
        get_invoice_data = {
            'access_token': self.pos_order_2.access_token,
            'name': 'New Customer',
            'email': 'test@test.com',
            'vat': 'VAT_TEST_NUMBER_124',
            'street': 'Test street',
            'city': 'Test City',
            'zipcode': '12345',
            'country_id': self.partner_full.country_id.id,
            'phone': '123456789',
            'state_id': self.partner_full.state_id.id,
            'csrf_token': self.csrf_token()
        }
        self.url_open(f'/pos/ticket/validate?access_token={self.pos_order_2.access_token}', data=get_invoice_data, timeout=30000)
        partner_2 = self.pos_order_2.partner_id
        self.assertEqual(partner_2.name, 'New Customer')
        self.assertEqual(partner_2.email, 'test@test.com')
        self.assertEqual(partner_2.phone, '123456789')
        self.assertEqual(partner_2.vat, 'VAT_TEST_NUMBER_124')
        self.assertEqual(partner_2.zip, '12345')

    def test_self_invoicing_refused_on_unpaid_order(self):
        """An order that has not been paid yet must not be invoiceable from the customer portal"""
        self.authenticate(None, None)
        self.open_new_session()
        self.pos_order = self.create_pos_order(
            [[self.wall_shelf.product_variant_id]],
            state='draft',
            pos_reference='2500-002-00004',
            ticket_code='unpad',
        )
        self.assertEqual(self.pos_order.state, 'draft', "The order should not be paid yet")

        res = self.url_open(f'/pos/ticket/validate?access_token={self.pos_order.access_token}')
        self.assertEqual(res.status_code, 404, "The validation screen should not be reachable")

        res = self.url_open(f'/pos/ticket?order_uuid={self.pos_order.uuid}', allow_redirects=False)
        self.assertEqual(res.status_code, 200)
        self.assertNotIn('Location', res.headers, "The order_uuid shortcut should not redirect")

        res = self.url_open('/pos/ticket', data={
            'pos_reference': self.pos_order.pos_reference,
            'date_order': self.pos_order.date_order.strftime('%Y-%m-%d'),
            'ticket_code': self.pos_order.ticket_code,
            'csrf_token': self.csrf_token(),
        })
        self.assertEqual(res.status_code, 200)
        self.assertIn('No sale order found.', res.text)

        res = self.url_open(f'/pos/ticket/validate?access_token={self.pos_order.access_token}', data={
            'access_token': self.pos_order.access_token,
            'name': 'Hungry Customer',
            'email': 'hungry@customer.com',
            'street': "Test street",
            'city': "Test City",
            'zipcode': '12345',
            'country_id': self.env.ref('base.us').id,
            'state_id': self.env.ref('base.state_us_1').id,
            'phone': "123456789",
            'csrf_token': self.csrf_token(),
        })
        self.assertEqual(res.status_code, 404)

        self.assertFalse(self.pos_order.account_move, "No invoice should have been created for an unpaid order")
        self.assertEqual(self.pos_order.state, 'draft', "The order should still be waiting for its payment")

    def test_pos_ticket_whitespace_pos_reference(self):
        """Test that a whitespace-only pos_reference is rejected, while an unstripped real reference is successfully found."""
        self.authenticate(None, None)
        self.open_new_session()
        order = self.create_pos_order(
            [[self.wall_shelf.product_variant_id]],
            pos_reference='261-1-000001',
            ticket_code='12345',
        )

        form_data = {
            'date_order': order.date_order.strftime('%Y-%m-%d'),
            'ticket_code': order.ticket_code,
            'csrf_token': self.csrf_token(),
        }

        res = self.url_open('/pos/ticket', data={**form_data, 'pos_reference': ' ' * 12})
        self.assertIn("Please fill all the required fields.", res.content.decode('utf-8'))

        res = self.url_open('/pos/ticket', data={**form_data, 'pos_reference': f'  {order.pos_reference}  '}, allow_redirects=False)
        self.assertEqual(res.status_code, 303)
        self.assertIn(f'/pos/ticket/validate?access_token={order.access_token}', res.headers['Location'])

    def test_portal_my_store_orders(self):
        """The portal lists the current partner's paid orders only."""
        product = self.wall_shelf.product_variant_id
        self.open_new_session()
        customer = self.portal_user.partner_id
        own_order = self.create_pos_order([[product]], customer=customer, pos_reference='1000-001-00001')
        own_draft_order = self.create_pos_order([[product]], customer=customer, pos_reference='1000-001-00002', state='draft')
        other_order = self.create_pos_order([[product]], customer=self.partner_test_1, pos_reference='1000-001-00003')

        self.authenticate(self.portal_user.login, self.portal_user.login)
        response = self.url_open('/my/pos-orders')

        self.assertEqual(response.status_code, 200)
        self.assertIn(own_order.pos_reference, response.text)
        self.assertNotIn(own_draft_order.pos_reference, response.text, "an unpaid order is not settled yet")
        self.assertNotIn(other_order.pos_reference, response.text, "orders of another partner stay private")

    def test_portal_store_orders_list_tour(self):
        """Sorting, filtering and the receipt links of the portal order list."""
        product = self.wall_shelf.product_variant_id
        customer = self.portal_user.partner_id
        self.open_new_session()
        self.create_pos_order(
            [[product, 1, 0, {'price_unit': 20}]],
            customer=customer,
            pos_reference='1000-002-00001',
            date_order='2026-01-01 10:00:00',
        )
        self.create_pos_order([[product]], customer=customer, pos_reference='1000-002-00002', date_order='2026-02-01 10:00:00')
        self.create_pos_order(
            [[product, 1, 0, {'price_unit': 15}]],
            customer=customer,
            pos_reference='1000-002-00003',
            date_order='2025-12-01 10:00:00',
            to_invoice=True,
        )
        self.close_pos_session()

        self.start_tour('/my/home', 'test_portal_store_orders_list_tour', login=self.portal_user.login)
