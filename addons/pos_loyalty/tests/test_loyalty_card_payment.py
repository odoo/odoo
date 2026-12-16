# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import date, timedelta

from freezegun import freeze_time

from odoo import Command
from odoo.exceptions import UserError
from odoo.tests import tagged

from odoo.addons.pos_loyalty.tests.common import CommonPosLoyaltyTest


@tagged('post_install', '-at_install')
class TestLoyaltyCardPayment(CommonPosLoyaltyTest):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.gift_card_program = cls.env['loyalty.program'].create({
            'name': "Gift Cards",
            'program_type': 'gift_card',
        })
        cls.ewallet_program = cls.env['loyalty.program'].create({
            'name': "eWallets",
            'program_type': 'ewallet',
        })
        cls.gift_card_method = cls.env['pos.payment.method'].search([
            ('type', '=', 'gift_card'), ('company_id', '=', cls.company.id),
        ])
        cls.ewallet_method = cls.env['pos.payment.method'].search([
            ('type', '=', 'ewallet'), ('company_id', '=', cls.company.id),
        ])
        cls.gift_card = cls._create_card(cls.gift_card_program, 50, code='GC-0001')
        cls.ewallet = cls._create_card(
            cls.ewallet_program, 50, partner_id=cls.partner_mobt.id, code='EW-0001'
        )

    @classmethod
    def _create_card(cls, program, points, **vals):
        card = cls.env['loyalty.card'].create({'program_id': program.id, **vals})
        card._adjust_points({card: points}, "Initial balance")
        return card

    def _create_order_paid_by_card(self, card, amount, payment_method=None):
        order, _refund = self.create_backend_pos_order({
            'line_data': [{
                'product_id': self.ten_dollars_no_tax.product_variant_id.id,
                'price_unit': amount,
            }],
        })
        order.add_payment({
            'pos_order_id': order.id,
            'payment_method_id': (payment_method or self.gift_card_method).id,
            'amount': amount,
            'loyalty_card_id': card.id,
        })
        order._process_saved_order(False)
        return order

    def _create_order(self, line_data, payments):
        """Create and pay a POS order.

        :param list line_data: The values of the order lines.
        :param list payments: The payments, as `(payment method, amount, card)` tuples.
        :return: The paid order.
        :rtype: pos.order
        """
        order, _refund = self.create_backend_pos_order({'line_data': line_data})
        for payment_method, amount, card in payments:
            order.add_payment({
                'pos_order_id': order.id,
                'payment_method_id': payment_method.id,
                'amount': amount,
                'loyalty_card_id': card.id,
            })
        order._process_saved_order(False)
        return order

    def _create_order_of_two_lines_paid_by_card_and_cash(self):
        """Create an order of 30, paid 20 by the gift card and 10 in cash."""
        product_id = self.ten_dollars_no_tax.product_variant_id.id
        return self._create_order(
            [
                {'product_id': product_id, 'price_unit': 15},
                {'product_id': product_id, 'price_unit': 15},
            ],
            [
                (self.gift_card_method, 20, self.gift_card),
                (self.cash_payment_method, 10, self.env['loyalty.card']),
            ],
        )

    def _get_refund_line_data(self, line):
        return {
            'product_id': line.product_id.id,
            'price_unit': line.price_unit,
            'qty': -line.qty,
            'refunded_orderline_id': line.id,
        }

    def _refund_line_with_card(self, line, amount, card=None):
        """Refund the order line, credited back to the card (the gift card by default)."""
        return self._create_order(
            [self._get_refund_line_data(line)],
            [(self.gift_card_method, -amount, card or self.gift_card)],
        )

    def _create_program_card(self, code, **program_vals):
        program = self.env['loyalty.program'].create({
            'name': f"Gift Cards {code}",
            'program_type': 'gift_card',
            **program_vals,
        })
        return self._create_card(program, 50, code=code)

    def _get_pos_payment_card_ids(self, program_type, **kwargs):
        cards_data = self.env['loyalty.card'].get_pos_payment_cards(
            self.pos_config_usd.id, program_type, **kwargs
        )
        return [card_data['id'] for card_data in cards_data['cards']]

    # === PAYMENT METHOD CREATION === #

    def test_gift_card_program_creates_gift_card_payment_method(self):
        self.assertEqual(len(self.gift_card_method), 1)

    def test_ewallet_program_creates_ewallet_payment_method(self):
        self.assertEqual(len(self.ewallet_method), 1)

    def test_second_gift_card_program_reuses_payment_method(self):
        self.env['loyalty.program'].create({'name': "More Gift Cards", 'program_type': 'gift_card'})

        payment_method_count = self.env['pos.payment.method'].search_count([
            ('type', '=', 'gift_card'), ('company_id', '=', self.company.id),
        ])
        self.assertEqual(payment_method_count, 1)

    def test_new_payment_method_is_added_to_points_of_sale(self):
        self.assertIn(self.pos_config_usd, self.gift_card_method.config_ids)

    def test_payment_method_shows_gift_card_image(self):
        self.assertTrue(self.gift_card_method.image)

    def test_program_of_company_without_bank_journal_creates_no_payment_method(self):
        company = self.env['res.company'].create({'name': "Company Without Bank Journal"})

        self.env['loyalty.program'].create({
            'name': "Gift Cards Without Journal",
            'program_type': 'gift_card',
            'company_id': company.id,
        })

        payment_method_count = self.env['pos.payment.method'].search_count([
            ('company_id', '=', company.id),
        ])
        self.assertEqual(payment_method_count, 0)

    def test_new_payment_method_is_not_added_to_foreign_currency_point_of_sale(self):
        self.assertNotIn(self.pos_config_eur, self.gift_card_method.config_ids)

    def test_new_point_of_sale_gets_gift_card_payment_method(self):
        config = self.env['pos.config'].create({'name': "New PoS"})

        self.assertIn(self.gift_card_method, config.payment_method_ids)

    def test_uninstalling_converts_used_gift_card_payment_method_to_bank(self):
        self._create_order_paid_by_card(self.gift_card, 30)
        selection = self.env['ir.model.fields.selection'].search([
            ('field_id', '=', self.env['ir.model.fields']._get('pos.payment.method', 'type').id),
            ('value', '=', 'gift_card'),
        ])

        selection._process_ondelete()

        self.assertEqual(self.gift_card_method.type, 'bank')

    # === CARD DEBIT === #

    def test_order_paid_by_gift_card_debits_card(self):
        self._create_order_paid_by_card(self.gift_card, 30)

        self.assertEqual(self.gift_card.points, 20)

    def test_order_paid_by_gift_card_creates_one_history_line(self):
        order = self._create_order_paid_by_card(self.gift_card, 30)

        history_count = self.env['loyalty.history'].search_count([
            ('order_model', '=', 'pos.order'), ('order_id', '=', order.id),
        ])
        self.assertEqual(history_count, 1)

    def test_reprocessed_order_does_not_debit_card_twice(self):
        order = self._create_order_paid_by_card(self.gift_card, 30)

        order._process_loyalty()

        self.assertEqual(self.gift_card.points, 20)

    def test_paying_more_than_card_balance_is_refused(self):
        with self.assertRaises(UserError):
            self._create_order_paid_by_card(self.gift_card, 60)

    def test_paying_with_expired_card_is_refused(self):
        with freeze_time(date.today() - timedelta(days=2)):
            expired_card = self._create_card(
                self.gift_card_program, 50, expiration_date=date.today()
            )

        with self.assertRaises(UserError):
            self._create_order_paid_by_card(expired_card, 10)

    def test_paying_with_card_of_other_program_type_is_refused(self):
        with self.assertRaises(UserError):
            self._create_order_paid_by_card(self.ewallet, 10, payment_method=self.gift_card_method)

    def test_refunding_order_paid_by_gift_card_credits_card_back(self):
        order = self._create_order_paid_by_card(self.gift_card, 30)
        refund = self.env['pos.order'].browse(order.refund()['res_id'])
        payment_context = {'active_ids': refund.ids, 'active_id': refund.id}

        # The refund payment has no card: it credits the card that paid the refunded order
        self.env['pos.make.payment'].with_context(**payment_context).create({
            'payment_method_id': self.gift_card_method.id,
        }).with_context(**payment_context).check()

        self.assertEqual(self.gift_card.points, 50)

    def test_refund_cannot_credit_card_more_than_it_paid(self):
        order = self._create_order_of_two_lines_paid_by_card_and_cash()

        # The refund total covers 30, but the card only paid 20
        with self.assertRaises(UserError):
            self._create_order(
                [self._get_refund_line_data(line) for line in order.lines],
                [(self.gift_card_method, -30, self.gift_card)],
            )

    def test_partial_refunds_credit_card_up_to_what_it_paid(self):
        order = self._create_order_of_two_lines_paid_by_card_and_cash()
        self._refund_line_with_card(order.lines[0], 15)

        self._create_order(
            [self._get_refund_line_data(order.lines[1])],
            [
                (self.gift_card_method, -5, self.gift_card),
                (self.cash_payment_method, -10, self.env['loyalty.card']),
            ],
        )

        self.assertEqual(self.gift_card.points, 50)

    def test_partial_refunds_cannot_credit_card_more_than_it_paid(self):
        order = self._create_order_of_two_lines_paid_by_card_and_cash()
        self._refund_line_with_card(order.lines[0], 15)

        with self.assertRaises(UserError):
            self._refund_line_with_card(order.lines[1], 15)

    def test_refund_cannot_credit_card_that_did_not_pay_refunded_order(self):
        other_card = self._create_card(self.gift_card_program, 50, code='GC-OTHER-REFUND')
        order = self._create_order_paid_by_card(self.gift_card, 30)

        with self.assertRaises(UserError):
            self._refund_line_with_card(order.lines, 30, card=other_card)

    def test_negative_card_payment_on_sale_is_refused(self):
        with self.assertRaises(UserError):
            self._create_order(
                [{'product_id': self.ten_dollars_no_tax.product_variant_id.id, 'price_unit': 30}],
                [
                    (self.gift_card_method, -10, self.gift_card),
                    (self.cash_payment_method, 40, self.env['loyalty.card']),
                ],
            )

    def test_card_payments_above_order_total_are_refused(self):
        # The cash payment of -10 is the change, which a card can't pay out
        with self.assertRaises(UserError):
            self._create_order(
                [{'product_id': self.ten_dollars_no_tax.product_variant_id.id, 'price_unit': 30}],
                [
                    (self.gift_card_method, 40, self.gift_card),
                    (self.cash_payment_method, -10, self.env['loyalty.card']),
                ],
            )

    def test_closing_session_with_gift_card_payment_posts_session_move(self):
        order = self._create_order_paid_by_card(self.gift_card, 30)

        order.session_id.close_session_from_ui()

        self.assertEqual(order.session_id.sale_move_ids.mapped('state'), ['posted'])

    # === CARD LOOKUP === #

    def test_lookup_finds_gift_card_by_code(self):
        card_ids = self._get_pos_payment_card_ids('gift_card', code='GC-0001')

        self.assertEqual(card_ids, self.gift_card.ids)

    def test_lookup_returns_ewallets_of_partner(self):
        card_ids = self._get_pos_payment_card_ids('ewallet', partner_id=self.partner_mobt.id)

        self.assertEqual(card_ids, self.ewallet.ids)

    def test_lookup_flags_gift_card_without_source_order(self):
        cards_data = self.env['loyalty.card'].get_pos_payment_cards(
            self.pos_config_usd.id, 'gift_card', code='GC-0001'
        )

        self.assertEqual(cards_data['unsold_card_ids'], self.gift_card.ids)

    def test_lookup_does_not_flag_gift_card_sold_by_an_order(self):
        order, _refund = self.create_backend_pos_order({
            'line_data': [{'product_id': self.ten_dollars_no_tax.product_variant_id.id}],
        })
        self.gift_card.source_pos_order_id = order

        cards_data = self.env['loyalty.card'].get_pos_payment_cards(
            self.pos_config_usd.id, 'gift_card', code='GC-0001'
        )

        self.assertEqual(cards_data['unsold_card_ids'], [])

    def test_lookup_excludes_expired_card(self):
        with freeze_time(date.today() - timedelta(days=2)):
            self._create_card(
                self.gift_card_program, 50, code='GC-EXPIRED', expiration_date=date.today()
            )

        card_ids = self._get_pos_payment_card_ids('gift_card', code='GC-EXPIRED')

        self.assertEqual(card_ids, [])

    def test_lookup_excludes_card_without_balance(self):
        self._create_card(self.gift_card_program, 0, code='GC-EMPTY')

        card_ids = self._get_pos_payment_card_ids('gift_card', code='GC-EMPTY')

        self.assertEqual(card_ids, [])

    def test_lookup_excludes_card_of_other_company(self):
        other_company = self.setup_other_company()['company']
        other_program = self.env['loyalty.program'].with_company(other_company).create({
            'name': "Other Gift Cards",
            'program_type': 'gift_card',
            'company_id': other_company.id,
        })
        self._create_card(other_program, 50, code='GC-OTHER')

        card_ids = self._get_pos_payment_card_ids('gift_card', code='GC-OTHER')

        self.assertEqual(card_ids, [])

    def test_lookup_excludes_card_of_archived_program(self):
        card = self._create_program_card('GC-ARCHIVED')
        card.program_id.active = False

        card_ids = self._get_pos_payment_card_ids('gift_card', code='GC-ARCHIVED')

        self.assertEqual(card_ids, [])

    def test_lookup_excludes_card_of_program_not_available_in_pos(self):
        self._create_program_card('GC-NOT-POS', pos_ok=False)

        card_ids = self._get_pos_payment_card_ids('gift_card', code='GC-NOT-POS')

        self.assertEqual(card_ids, [])

    def test_lookup_excludes_card_of_program_restricted_to_other_point_of_sale(self):
        self._create_program_card(
            'GC-OTHER-POS', pos_config_ids=[Command.set(self.pos_config_eur.ids)]
        )

        card_ids = self._get_pos_payment_card_ids('gift_card', code='GC-OTHER-POS')

        self.assertEqual(card_ids, [])

    def test_paying_with_card_of_program_restricted_to_other_point_of_sale_is_refused(self):
        card = self._create_program_card(
            'GC-OTHER-POS', pos_config_ids=[Command.set(self.pos_config_eur.ids)]
        )

        with self.assertRaises(UserError):
            self._create_order_paid_by_card(card, 10)
