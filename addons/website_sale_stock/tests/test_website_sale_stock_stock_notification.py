# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.tests import tagged
from odoo.tests.common import HttpCase


@tagged('post_install', '-at_install')
class TestStockNotificationProduct(HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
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

    def test_back_in_stock_notification_product(self):
        self.start_tour("/", 'back_in_stock_notification_product')

        partner = self.env['mail.thread']._partner_find_from_emails_single(['test@test.test'], no_create=True)
        ProductProduct = self.env['product.product']
        product = ProductProduct.browse(self.product.id)
        self.assertTrue(product._has_stock_notification(partner))

        # No email should be sent
        ProductProduct._send_availability_email()
        emails = self.env['mail.mail'].search([('email_to', '=', partner.email_formatted)])
        self.assertEqual(len(emails), 0)

        # Replenish Product
        quants = self.env['stock.quant'].with_context(inventory_mode=True).create({
            'product_id': self.product.id,
            'inventory_quantity': 10.0,
            'location_id': self.warehouse.lot_stock_id.id,
        })
        quants.action_apply_inventory()

        website = self.env['website'].get_current_website()
        website.company_id.partner_id.email = "test@test.com"

        ProductProduct._send_availability_email()
        emails = self.env['mail.mail'].search([('email_to', '=', partner.email_formatted)])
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
