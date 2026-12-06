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

    def test_back_in_stock_notification_product(self):
        self.start_tour("/", 'back_in_stock_notification_product')

        partner_ids = self.env['res.partner']._mail_find_partner_from_emails(['test@test.test'])
        partner = partner_ids[0]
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

    def test_back_in_stock_notification_unsubscribed_before_sending(self):
        """ The subscriber must be removed before the email leaves, so the
        unsubscription is committed with it: a run interrupted afterwards
        (e.g. cron time limit) must not send the email again. """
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

        MailMail = self.env.registry['mail.mail']
        origin_send = MailMail.send
        subscribed_at_send = {}

        def send(mail, *args, **kwargs):
            subscribed_at_send[mail.email_to] = self.product._has_stock_notification(
                partners.filtered(lambda p: p.email_formatted == mail.email_to)
            )
            return origin_send(mail, *args, **kwargs)

        self.patch(MailMail, 'send', send)
        self.env['product.product']._send_availability_email()

        self.assertEqual(
            subscribed_at_send,
            {partner.email_formatted: False for partner in partners},
            "Each subscriber should be removed before their email is sent",
        )
        self.assertFalse(self.product.stock_notification_partner_ids & partners)
