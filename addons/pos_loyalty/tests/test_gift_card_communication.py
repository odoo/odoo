# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.fields import Command
from odoo.tests import tagged

from odoo.addons.point_of_sale.tests.test_frontend import TestPointOfSaleHttpCommon


@tagged('post_install', '-at_install')
class TestGiftCardCommunication(TestPointOfSaleHttpCommon):

    _test_user_groups = None  # FIXME list needed groups

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        cls.mail_template = cls.env['mail.template'].create({
            'name': 'Test Gift Card Email',
            'model_id': cls.env.ref('loyalty.model_loyalty_card').id,
            'subject': 'Your Gift Card',
            'body_html': '<p>Here is your gift card: {{ object.code }}</p>',
        })

        cls.gift_card_report = cls.env['ir.actions.report'].create({
                'name': 'Test Gift Card Report',
                'model': 'loyalty.card',
                'report_type': 'qweb-pdf',
                'report_name': 'loyalty.report_gift_card_document',
            })

        # Create a gift card program
        cls.gift_card_program = cls.env['loyalty.program'].create({
            'name': 'Test Gift Card Program',
            'program_type': 'gift_card',
            'applies_on': 'future',
            'trigger': 'auto',
            'rule_ids': [Command.create({
                'reward_point_mode': 'money',
                'reward_point_amount': 1,
                'product_ids': cls.env.ref('loyalty.gift_card_product_50'),
            })],
            'reward_ids': [Command.create({
                'reward_type': 'discount',
                'discount_mode': 'per_point',
                'discount': 1,
                'discount_applicability': 'order',
                'required_points': 1,
            })],
            'trigger_product_ids': cls.env.ref('loyalty.gift_card_product_50'),
            'mail_template_id': cls.mail_template.id,
            'pos_report_print_id': cls.gift_card_report.id
        })

        cls.test_partner = cls.env['res.partner'].create({
            'name': 'Test Customer',
            'email': 'test.customer@example.com',
        })

    def test_gift_card_email_logged_to_pos_order_chatter(self):
        """
        Test that when a gift card is created and an email is sent,
        the email content is logged to the pos.order's chatter.
        """
        self.env.ref('loyalty.gift_card_product_50').write({'active': True})
        self.main_pos_config.open_ui()

        card_id = self.env['loyalty.card']._get_or_create_pos_card(
            self.gift_card_program, self.test_partner.id, 'TEST-GIFT-CARD-001',
        ).id

        pos_order = self.env['pos.order'].create({
            'config_id': self.main_pos_config.id,
            'session_id': self.main_pos_config.current_session_id.id,
            'partner_id': self.test_partner.id,
            'lines': [Command.create({
                'product_id': self.env.ref('loyalty.gift_card_product_50').id,
                'price_unit': 50,
                'discount': 0,
                'qty': 1,
                'price_subtotal': 50.00,
                'price_subtotal_incl': 50.00,
                'card_id': card_id,
            })],
            'amount_paid': 50.0,
            'amount_total': 50.0,
            'amount_tax': 0.0,
            'amount_return': 0.0,
        })

        messages_before = len(pos_order.message_ids)

        pos_order._process_loyalty()

        gift_card = self.env['loyalty.card'].search([
            ('code', '=', 'TEST-GIFT-CARD-001'),
        ], limit=1)

        self.assertTrue(gift_card.exists(), "Gift card should be created")
        self.assertEqual(
            gift_card.program_id.program_type, 'gift_card',
            "Card should be a gift card",
        )
        self.assertEqual(
            gift_card.source_pos_order_id.id, pos_order.id,
            "Gift card should reference the POS order",
        )

        mail = self.env['mail.mail'].search([
            ('model', '=', 'loyalty.card'),
            ('res_id', '=', gift_card.id),
        ], order='id desc', limit=1)

        self.assertTrue(mail.exists(), "An email should be created for the gift card")

        messages_after = len(pos_order.message_ids)
        self.assertGreater(messages_after, messages_before,
                          "A new message should be posted to the POS order")

        last_message = pos_order.message_ids.sorted('id', reverse=True)[0]

        self.assertIn(
            'gift card', last_message.body.lower(),
            "The message should contain gift card information",
        )

    def test_gift_card_email_logged_only_for_gift_cards(self):
        """
        Test that the email logging only happens for gift cards,
        not for other coupon types (loyalty, ewallet, etc.)
        """
        loyalty_program = self.env['loyalty.program'].create({
            'name': 'Test Loyalty Program',
            'program_type': 'loyalty',
            'trigger': 'auto',
            'applies_on': 'both',
            'rule_ids': [Command.create({
                'reward_point_mode': 'money',
                'reward_point_amount': 1,
            })],
            'reward_ids': [Command.create({
                'reward_type': 'discount',
                'discount_mode': 'percent',
                'discount': 10,
            })],
            'mail_template_id': self.mail_template.id,
        })
        product = self.env['product.product'].create({
            'name': 'Test Product',
            'available_in_pos': True,
            'list_price': 100,
            'taxes_id': [],
        })

        self.main_pos_config.open_ui()

        pos_order = self.env['pos.order'].create({
            'config_id': self.main_pos_config.id,
            'session_id': self.main_pos_config.current_session_id.id,
            'partner_id': self.test_partner.id,
            'lines': [Command.create({
                'product_id': product.id,
                'price_unit': 100,
                'qty': 1,
                'price_subtotal': 100.00,
                'price_subtotal_incl': 100.00,
            })],
            'amount_paid': 100.0,
            'amount_total': 100.0,
            'amount_tax': 0.0,
            'amount_return': 0.0,
        })

        messages_before = len(pos_order.message_ids)

        pos_order._process_loyalty()

        loyalty_card = self.env['loyalty.card'].search([
            ('program_id', '=', loyalty_program.id),
            ('partner_id', '=', self.test_partner.id),
        ], limit=1)

        self.assertTrue(loyalty_card.exists(), "Loyalty card should be created")
        self.assertEqual(
            loyalty_card.program_id.program_type, 'loyalty',
            "Card should be a loyalty card",
        )

        messages_after = len(pos_order.message_ids)
        self.assertEqual(
            messages_after, messages_before,
            "No message should be posted for non-gift-card coupons",
        )

    def test_gift_card_email_without_customer(self):
        """
        Test that no email is sent and logged when the gift card
        has no customer associated with it.
        """
        self.env.ref('loyalty.gift_card_product_50').write({'active': True})
        self.main_pos_config.open_ui()

        card_id = self.env['loyalty.card']._get_or_create_pos_card(
            self.gift_card_program, False, 'TEST-NO-CUSTOMER-001',
        ).id

        pos_order = self.env['pos.order'].create({
            'config_id': self.main_pos_config.id,
            'session_id': self.main_pos_config.current_session_id.id,
            'partner_id': False,  # No customer
            'lines': [Command.create({
                'product_id': self.env.ref('loyalty.gift_card_product_50').id,
                'price_unit': 50,
                'qty': 1,
                'price_subtotal': 50.00,
                'price_subtotal_incl': 50.00,
                'card_id': card_id,
            })],
            'amount_paid': 50.0,
            'amount_total': 50.0,
            'amount_tax': 0.0,
            'amount_return': 0.0,
        })

        messages_before = len(pos_order.message_ids)

        pos_order._process_loyalty()

        gift_card = self.env['loyalty.card'].search([
            ('code', '=', 'TEST-NO-CUSTOMER-001'),
        ])
        self.assertTrue(
            gift_card.exists(), "Gift card should be created even without customer",
        )

        messages_after = len(pos_order.message_ids)
        self.assertEqual(
            messages_after, messages_before,
            "No message should be posted when there's no customer",
        )

    def _create_order_paid_by_gift_card(self, amount):
        """Create an order paid by a gift card of 50, which keeps a balance of 50 - amount."""
        self.main_pos_config.open_ui()
        # Not sent at creation, to count only the mail of the order
        gift_card = self.env['loyalty.card'].with_context(loyalty_no_mail=True).create({
            'program_id': self.gift_card_program.id,
            'partner_id': self.test_partner.id,
            'code': 'TEST-GIFT-CARD-002',
        })
        gift_card._adjust_points({gift_card: 50}, "Initial balance")
        gift_card_method = self.main_pos_config.payment_method_ids.filtered(
            lambda method: method.type == 'gift_card'
        )
        order = self.env['pos.order'].create({
            'config_id': self.main_pos_config.id,
            'session_id': self.main_pos_config.current_session_id.id,
            'partner_id': self.test_partner.id,
            'lines': [Command.create({
                'product_id': self.desk_pad.product_variant_id.id,
                'price_unit': amount,
                'qty': 1,
                'price_subtotal': amount,
                'price_subtotal_incl': amount,
            })],
            'payment_ids': [Command.create({
                'payment_method_id': gift_card_method.id,
                'amount': amount,
                'loyalty_card_id': gift_card.id,
            })],
            'amount_paid': amount,
            'amount_total': amount,
            'amount_tax': 0.0,
            'amount_return': 0.0,
        })
        order._process_loyalty()
        return order, gift_card

    def test_gift_card_paying_order_is_sent_again_with_its_balance(self):
        _order, gift_card = self._create_order_paid_by_gift_card(20)

        mail_count = self.env['mail.mail'].search_count([
            ('model', '=', 'loyalty.card'), ('res_id', '=', gift_card.id),
        ])
        self.assertEqual(mail_count, 1)

    def test_gift_card_paying_order_is_printed_again_with_its_balance(self):
        order, gift_card = self._create_order_paid_by_gift_card(20)

        cards_data = order.read_pos_data([], self.main_pos_config)['loyalty.card']
        gift_card_data = next(data for data in cards_data if data['id'] == gift_card.id)
        self.assertEqual(gift_card_data['_pos_report_print_id'], self.gift_card_report.id)
