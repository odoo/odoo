# Part of Odoo. See LICENSE file for full copyright and licensing details.

from contextlib import contextmanager

from lxml import html

from odoo.tests import tagged
from odoo.tests.common import HttpCase

from odoo.addons.website_sale_stock.tests.common import WebsiteSaleStockCommon


@tagged('post_install', '-at_install')
class TestStockNotificationProduct(WebsiteSaleStockCommon, HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
<<<<<<< 5911645bb5e390968371839c89534c36f375266c
        cls.macbook = cls._create_product(name="Macbook Pro")
||||||| 9d47843071e8bae050fd78c82e2a34c4ed1a2781
        warehouse = cls.env['stock.warehouse'].create({
            'name': 'Wishlist Warehouse',
            'code': 'W_WH'
        })
        current_website = cls.env['website'].get_current_website()
        current_website.warehouse_id = warehouse

        cls.warehouse = warehouse
        cls.current_website = current_website

        cls.product = cls.env['product.product'].create({
            'name': 'Macbook Pro',
            'website_published': True,
            'is_storable': True,
            'allow_out_of_stock_order': False,

        })
        cls.pricelist = cls.env['product.pricelist'].create({
            'name': 'Public Pricelist',
        })
        cls.currency = cls.env.ref("base.USD")
=======
        warehouse = cls.env['stock.warehouse'].create({
            'name': 'Wishlist Warehouse',
            'code': 'W_WH'
        })
        current_website = cls.env['website'].get_current_website()
        current_website.warehouse_id = warehouse

        cls.warehouse = warehouse
        cls.current_website = current_website

        cls.product = cls.env['product.product'].create({
            'name': 'Macbook Pro',
            'website_published': True,
            'is_storable': True,
            'allow_out_of_stock_order': False,

        })
        cls.pricelist = cls.env['product.pricelist'].create({
            'name': 'Public Pricelist',
        })
        cls.currency = cls.env.ref("base.USD")
        # Outside a cron, _commit_progress commits, which the test cursor forbids
        cls.classPatch(
            cls.registry['ir.cron'],
            '_commit_progress',
            lambda cron, processed=0, *, remaining=None, deactivate=False: float('inf'),
        )
>>>>>>> 092ff6c7e64e8fdf5540f13d74fa8bf2c1d4d812

    def test_back_in_stock_notification_product(self):
        self.start_tour(self.macbook.website_url, 'website_sale_stock.subscribe_to_stock_notification')

        partner = self.env['mail.thread']._partner_find_from_emails_single(['test@test.test'], no_create=True)
        self.assertTrue(self.macbook._has_stock_notification(partner))

        with self.setup_cron_env() as env:
            env['product.product']._send_availability_email()

        emails = self.env['mail.mail'].search([('email_to', '=', partner.email_formatted)])
        self.assertEqual(len(emails), 0)

        self._add_product_qty_to_wh(self.macbook.id, 10.0, self.warehouse.lot_stock_id.id)

        website = self.env['website'].get_current_website()
        website.company_id.partner_id.email = "test@test.com"
        with self.setup_cron_env() as env:
            env['product.product']._send_availability_email()

        emails = self.env['mail.mail'].search([('email_to', '=', partner.email_formatted)])
<<<<<<< 5911645bb5e390968371839c89534c36f375266c
        self.assertEqual(emails[0].subject, "Macbook Pro is back in stock")
        self.assertFalse(self.macbook._has_stock_notification(partner))

    def test_back_in_stock_notification_price_tax_included(self):
        self.macbook.stock_notification_partner_ids += self.partner
        self._add_product_qty_to_wh(self.macbook.id, 10.0, self.warehouse.lot_stock_id.id)
        website = self.env['website'].get_current_website()
        website.company_id.partner_id.email = "test@test.com"
        website.show_line_subtotals_tax_selection = "tax_included"
        with self.setup_cron_env() as env:
            env['product.product']._send_availability_email()
        emails = self.env['mail.mail'].search([('email_to', '=', self.partner.email_formatted)])
        email_tree = html.fromstring(emails[0].body_html)
        price_span = email_tree.find('.//span[@class="oe_currency_value"]')
        self.assertEqual(price_span.text.strip(), "115.00")

    @contextmanager
    def setup_cron_env(self):
        """Setup the `TestCursor` required to execute a cron job and ensures proper handling of the
        environment before and after the operation.

        Note: In `HttpCase`, `TransactionCase.enter_registry_test_mode` is enabled by default.
        """
        env = self.env
        env.flush_all()
        try:
            with self.registry.cursor() as cr:  # Creates a temporary `TestCursor`
                yield env(cr=cr)
        finally:
            env.invalidate_all()

    def test_partner_email_confirmation(self):
        """Partner receives email confirmation for a delivery if the setting is enabled."""
        self.company.stock_move_email_validation = True
        self.partner.email = 'test@example.com'
        new_so = self._create_so()
        new_so._validate_order()
        new_so.picking_ids.button_validate()
        self.assertTrue(
            any(partner.email == self.partner.email
            for partner in new_so.picking_ids.message_ids.notified_partner_ids
        ))
||||||| 9d47843071e8bae050fd78c82e2a34c4ed1a2781
        self.assertEqual(emails[0].subject, "The product 'Macbook Pro' is now available")
        self.assertEqual(emails[0].email_from, website.company_id.partner_id.email_formatted)
        self.assertFalse(product._has_stock_notification(partner))
=======
        self.assertEqual(emails[0].subject, "The product 'Macbook Pro' is now available")
        self.assertEqual(emails[0].email_from, website.company_id.partner_id.email_formatted)
        self.assertFalse(product._has_stock_notification(partner))

    def test_back_in_stock_notification_commit_each_email(self):
        """ Each email must be committed with its unsubscription, so that a run
        interrupted afterwards (e.g. cron time limit) does not send it again. """
        partners = self.env['res.partner'].create([
            {'name': f'Subscriber {i}', 'email': f'subscriber{i}@example.com'} for i in range(3)
        ])
        self.product.stock_notification_partner_ids = partners
        self.env['stock.quant'].with_context(inventory_mode=True).create({
            'product_id': self.product.id,
            'inventory_quantity': 10.0,
            'location_id': self.warehouse.lot_stock_id.id,
        }).action_apply_inventory()
        self.current_website.company_id.partner_id.email = "test@test.com"

        subscribed_at_commit = []

        def _commit_progress(cron, processed=0, *, remaining=None, deactivate=False):
            subscribed_at_commit.append(len(self.product.stock_notification_partner_ids))
            return float('inf')

        self.patch(self.registry['ir.cron'], '_commit_progress', _commit_progress)
        self.env['product.product']._send_availability_email()

        self.assertEqual(
            subscribed_at_commit, [3, 2, 1, 0],
            "Each email should be committed right after its subscriber is removed",
        )
>>>>>>> 092ff6c7e64e8fdf5540f13d74fa8bf2c1d4d812
