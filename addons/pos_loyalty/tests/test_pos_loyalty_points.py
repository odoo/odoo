# Part of Odoo. See LICENSE file for full copyright and licensing details

from datetime import timedelta
from math import floor

from odoo import Command, fields
from odoo.exceptions import UserError
from odoo.tests import tagged

from odoo.addons.point_of_sale.tests.common_setup_methods import setup_product_combo_items
from odoo.addons.point_of_sale.tests.test_frontend import TestPointOfSaleHttpCommon


@tagged('post_install', '-at_install')
class TestPOSLoyaltyPoints(TestPointOfSaleHttpCommon):
    """
    Server-side points computation: the backend recomputes points from the order lines
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.partner = cls.env['res.partner'].create({'name': 'Loyalty Partner'})
        cls.whiteboard_pen_product = cls.whiteboard_pen.product_variant_id
        cls.main_pos_config.open_ui()
        cls.session = cls.main_pos_config.current_session_id

    def _create_order(self, lines, **kwargs):
        order = self.env['pos.order'].create({
            'config_id': self.main_pos_config.id,
            'session_id': self.session.id,
            'partner_id': self.partner.id,
            'lines': [Command.create(line) for line in lines],
            'amount_paid': 0,
            'amount_return': 0,
            'amount_tax': 0,
            'amount_total': 0,
            **kwargs,
        })
        order._process_loyalty()
        return order

    def _create_loyalty_program(self, rule_vals=None, reward_vals=None, **kwargs):
        return self.env['loyalty.program'].create({
            'name': 'Test Loyalty',
            'program_type': 'loyalty',
            'trigger': 'auto',
            'applies_on': 'both',
            'rule_ids': [Command.create(rule_vals or {
                'reward_point_amount': 1,
                'reward_point_mode': 'money',
                'minimum_qty': 1,
            })],
            'reward_ids': [Command.create(reward_vals or {
                'reward_type': 'discount',
                'discount_mode': 'percent',
                'discount': 10,
                'discount_applicability': 'order',
                'required_points': 5,
            })],
            **kwargs,
        })

    def _line(self, product, qty, price, **kwargs):
        return {
            'product_id': product.id,
            'qty': qty,
            'price_unit': price,
            'price_subtotal': qty * price,
            'price_subtotal_incl': qty * price,
            **kwargs,
        }

    def test_with_code_rule_earns_only_when_code_applied(self):
        """
        A with_code rule generates points only when its code was activated on the order.
        """
        program = self._create_loyalty_program(
            rule_vals={
                'mode': 'with_code',
                'code': 'PROMO10',
                'reward_point_amount': 10,
                'reward_point_mode': 'order',
                'minimum_qty': 1,
            },
            trigger='with_code',
        )
        card = self.env['loyalty.card'].create({
            'program_id': program.id,
            'partner_id': self.partner.id,
        })

        order_no_code = self._create_order([self._line(self.whiteboard_pen_product, 1, 100)])
        self.assertFalse(
            card.history_ids.filtered(lambda h: h.order_id == order_no_code.id),
            "No points should be issued without the promo code",
        )
        self.assertEqual(card.points, 0.0)

        order_with_code = self._create_order(
            [self._line(self.whiteboard_pen_product, 1, 100)], applied_codes=['PROMO10'],
        )
        card.invalidate_recordset()
        history = card.history_ids.filtered(lambda h: h.order_id == order_with_code.id)
        self.assertEqual(sum(history.mapped('issued')), 10.0, "The with_code rule should earn its points once the code is applied")
        self.assertEqual(card.points, 10.0)

    def test_pricelist_restricted_program_earns_only_with_its_pricelist(self):
        """
        A program restricted to some pricelists generates points only for the orders
        using one of them.
        """
        program_pricelist = self.main_pos_config.pricelist_id
        other_pricelist = self.env['product.pricelist'].create({'name': 'Other Pricelist'})
        program = self._create_loyalty_program(pricelist_ids=[Command.set(program_pricelist.ids)])
        card = self.env['loyalty.card'].create({
            'program_id': program.id,
            'partner_id': self.partner.id,
        })

        self._create_order([self._line(self.whiteboard_pen_product, 1, 100)], pricelist_id=other_pricelist.id)
        card.invalidate_recordset()
        self.assertEqual(card.points, 0.0, "No points should be issued with a pricelist the program doesn't allow")

        self._create_order([self._line(self.whiteboard_pen_product, 1, 100)], pricelist_id=program_pricelist.id)
        card.invalidate_recordset()
        self.assertEqual(card.points, 100.0)

    def test_points_cost_recomputed_not_trusted(self):
        """
        The client-sent points_cost is only a hint: the backend recomputes the cost
        of a claimed discount reward from the reward data.
        """
        program = self._create_loyalty_program()  # percent discount, required_points 5
        card = self.env['loyalty.card'].create({
            'program_id': program.id,
            'partner_id': self.partner.id,
        })
        card._adjust_points({card: 50}, "Initial balance")
        reward = program.reward_ids[:1]
        reward_line = self._line(
            reward.discount_line_product_id, 1, -10,
            is_reward_line=True, reward_id=reward.id, card_id=card.id,
            points_cost=1,
        )
        order = self._create_order([self._line(self.whiteboard_pen_product, 1, 100), reward_line])

        card.invalidate_recordset()
        history = card.history_ids.filtered(lambda h: h.order_id == order.id)
        self.assertEqual(sum(history.mapped('used')), 5.0, "The cost must be recomputed from the reward, not the client-sent points_cost")
        self.assertEqual(order.lines.filtered('is_reward_line').points_cost, 5.0)
        # 50 preloaded + 100 earned on the $100 line - 5 spent
        self.assertEqual(card.points, 145.0)

    def test_free_product_cost_depends_on_qty(self):
        """Free product rewards cost ceil(qty / reward_product_qty) * required_points."""
        program = self._create_loyalty_program(reward_vals={
            'reward_type': 'product',
            'reward_product_id': self.whiteboard_pen_product.id,
            'reward_product_qty': 2,
            'required_points': 3,
        })
        card = self.env['loyalty.card'].create({
            'program_id': program.id,
            'partner_id': self.partner.id,
        })
        card._adjust_points({card: 50}, "Initial balance")
        reward = program.reward_ids[:1]
        reward_line = self._line(
            self.whiteboard_pen_product, 5, 0,
            is_reward_line=True, reward_id=reward.id, card_id=card.id, points_cost=1,
        )
        order = self._create_order([reward_line])

        card.invalidate_recordset()
        history = card.history_ids.filtered(lambda h: h.order_id == order.id)
        # ceil(5 / 2) * 3 = 9 points
        self.assertEqual(sum(history.mapped('used')), 9.0)
        self.assertEqual(card.points, 41.0)

    def test_combo_minimum_amount_counts_combo_lines(self):
        """
        A combo line carries no price, its child lines do: a rule targeting the combo
        must check its minimum amount against them.
        """
        setup_product_combo_items(self)
        program = self._create_loyalty_program(
            rule_vals={
                'product_ids': [Command.set(self.office_combo.ids)],
                'reward_point_mode': 'order',
                'reward_point_amount': 1,
                'minimum_amount': 50,
                'minimum_qty': 0,
            },
            reward_vals={
                'reward_type': 'product',
                'reward_product_id': self.whiteboard_pen_product.id,
                'reward_product_qty': 1,
                'required_points': 1,
            },
            program_type='promotion',
            applies_on='current',
        )
        reward_line = self._line(
            self.whiteboard_pen_product, 1, 0,
            is_reward_line=True, reward_id=program.reward_ids.id, points_cost=1,
        )
        order = self.env['pos.order'].create({
            'config_id': self.main_pos_config.id,
            'session_id': self.session.id,
            'lines': [Command.create(line) for line in [
                self._line(self.office_combo, 1, 0),
                self._line(self.combo_product_1, 1, 30),
                self._line(self.combo_product_2, 1, 40),
                reward_line,
            ]],
            'amount_paid': 0,
            'amount_return': 0,
            'amount_tax': 0,
            'amount_total': 0,
        })
        combo_line = order.lines.filtered(lambda l: l.product_id == self.office_combo)
        (order.lines - combo_line).filtered(lambda l: not l.is_reward_line).combo_parent_id = combo_line
        order._process_loyalty()

        card = order.lines.filtered('is_reward_line').card_id
        self.assertEqual(sum(card.history_ids.mapped('issued')), 1.0, "The combo lines reach the rule's minimum amount")
        self.assertEqual(sum(card.history_ids.mapped('used')), 1.0)

    def test_insufficient_balance_raises(self):
        """Claiming a reward the card cannot cover must fail the order processing."""
        program = self._create_loyalty_program()  # required_points 5
        card = self.env['loyalty.card'].create({
            'program_id': program.id,
            'partner_id': self.partner.id,
        })
        card._adjust_points({card: 3}, "Initial balance")
        reward = program.reward_ids[:1]
        reward_line = self._line(
            reward.discount_line_product_id, 1, -10,
            is_reward_line=True, reward_id=reward.id, card_id=card.id, points_cost=5,
        )
        with self.assertRaises(UserError):
            # 3 preloaded + 1 earned on the $1 line = 4 < 5 required
            self._create_order([self._line(self.whiteboard_pen_product, 1, 1), reward_line])

    def test_refund_prorates_earned_points(self):
        """
        A refund reverses what the origin order earned, in proportion to the
        refunded amount.
        """
        program = self._create_loyalty_program()  # 1 pt per $ spent
        origin_order = self._create_order([self._line(self.whiteboard_pen_product, 2, 50)])
        card = self.env['loyalty.card'].search([
            ('program_id', '=', program.id), ('partner_id', '=', self.partner.id),
        ])
        self.assertEqual(card.points, 100.0)

        refund_order = self._create_order(
            [self._line(
                self.whiteboard_pen_product, -1, 50,
                refunded_orderline_id=origin_order.lines[:1].id,
            )],
            is_refund=True,
        )

        card.invalidate_recordset()
        history = card.history_ids.filtered(lambda h: h.order_id == refund_order.id)
        self.assertEqual(sum(history.mapped('used')), 50.0, "Refunding half the order should reverse half the points")
        self.assertEqual(card.points, 50.0)

    def test_gift_card_refund_reverses_balance(self):
        """
        Refunding a gift-card sale must debit the card by what the origin topup
        credited it. The refund line carries no card_id (POS refund lines don't copy
        it): the card is found through the origin line.
        """
        self.env.ref('loyalty.gift_card_product_50').write({'active': True})
        gift_card_program = self.env['loyalty.program'].browse(
            self.env['loyalty.program'].create_from_template('gift_card')['res_id']
        )
        gift_card_product = self.env.ref('loyalty.gift_card_product_50')
        card = self.env['loyalty.card'].create({
            'program_id': gift_card_program.id,
            'code': 'GC-REFUND-1',
        })

        origin_order = self._create_order([
            self._line(gift_card_product, 1, 50, card_id=card.id),
        ])
        card.invalidate_recordset()
        self.assertEqual(card.points, 50.0)

        refund_order = self._create_order(
            [self._line(
                gift_card_product, -1, 50,
                refunded_orderline_id=origin_order.lines[:1].id,
            )],
            is_refund=True,
        )

        card.invalidate_recordset()
        history = card.history_ids.filtered(lambda h: h.order_id == refund_order.id)
        self.assertEqual(sum(history.mapped('used')), 50.0, "Refunding the gift card sale should debit the card")
        self.assertEqual(card.points, 0.0)

    def _earn_and_spend_program(self, points_per_unit):
        """Loyalty program that earns ``points_per_unit`` per whiteboard pen and whose
        discount reward costs a flat 150 points."""
        return self._create_loyalty_program(
            rule_vals={
                'product_ids': [Command.set(self.whiteboard_pen_product.ids)],
                'reward_point_mode': 'unit',
                'reward_point_amount': points_per_unit,
                'minimum_qty': 1,
            },
            reward_vals={
                'reward_type': 'discount',
                'discount_mode': 'percent',
                'discount': 10,
                'discount_applicability': 'order',
                'required_points': 150,
            },
        )

    def test_refund_reverses_earned_and_returns_spent(self):
        """A full refund of an order that both earned and spent points removes the
        earned points and returns the spent points."""
        program = self._earn_and_spend_program(70)
        card = self.env['loyalty.card'].create({
            'program_id': program.id,
            'partner_id': self.partner.id,
        })
        card._adjust_points({card: 200}, "Initial balance")
        reward = program.reward_ids[:1]
        reward_line = self._line(
            reward.discount_line_product_id, 1, -10,
            is_reward_line=True, reward_id=reward.id, card_id=card.id, points_cost=150,
        )
        origin_order = self._create_order([self._line(self.whiteboard_pen_product, 1, 100), reward_line])

        card.invalidate_recordset()
        origin_history = card.history_ids.filtered(lambda h: h.order_id == origin_order.id)
        self.assertEqual(len(origin_history), 2, "One issuing and one consuming entry should be created")
        self.assertEqual(sum(origin_history.mapped('issued')), 70.0)
        self.assertEqual(sum(origin_history.mapped('used')), 150.0)
        # 200 preloaded + 70 earned - 150 spent
        self.assertEqual(card.points, 120.0)

        product_line = origin_order.lines.filtered(lambda l: not l.is_reward_line)
        refund_order = self._create_order(
            [self._line(
                self.whiteboard_pen_product, -1, 100,
                refunded_orderline_id=product_line.id,
            )],
            is_refund=True,
        )

        card.invalidate_recordset()
        refund_history = card.history_ids.filtered(lambda h: h.order_id == refund_order.id)
        self.assertEqual(sum(refund_history.mapped('used')), 70.0, "The earned points must be removed")
        self.assertEqual(sum(refund_history.mapped('issued')), 150.0, "The spent points must be returned")
        self.assertEqual(card.points, 200.0, "A full refund restores the pre-order balance")

    def test_refund_prorates_earned_and_spent(self):
        """A partial refund reverses earned and spent points in proportion to the
        refunded amount."""
        program = self._earn_and_spend_program(35)
        card = self.env['loyalty.card'].create({
            'program_id': program.id,
            'partner_id': self.partner.id,
        })
        card._adjust_points({card: 200}, "Initial balance")
        reward = program.reward_ids[:1]
        reward_line = self._line(
            reward.discount_line_product_id, 1, -10,
            is_reward_line=True, reward_id=reward.id, card_id=card.id, points_cost=150,
        )
        origin_order = self._create_order([self._line(self.whiteboard_pen_product, 2, 50), reward_line])

        card.invalidate_recordset()
        # 200 preloaded + 2 * 35 earned - 150 spent
        self.assertEqual(card.points, 120.0)

        product_line = origin_order.lines.filtered(lambda l: not l.is_reward_line)
        refund_order = self._create_order(
            [self._line(
                self.whiteboard_pen_product, -1, 50,
                refunded_orderline_id=product_line.id,
            )],
            is_refund=True,
        )

        card.invalidate_recordset()
        refund_history = card.history_ids.filtered(lambda h: h.order_id == refund_order.id)
        # Half the order refunded: reverse half of both earned (70) and spent (150).
        self.assertEqual(sum(refund_history.mapped('used')), 35.0)
        self.assertEqual(sum(refund_history.mapped('issued')), 75.0)
        self.assertEqual(card.points, 160.0)

    def test_duplicate_coupon_confirm(self):
        """ Test that duplicate coupon confirm calls do not affect the coupon."""
        test_partner = self.env['res.partner'].create({'name': 'Test Partner'})
        ewallet_program = self.env['loyalty.program'].create({
            'name': 'eWallet Program',
            'program_type': 'ewallet',
            'trigger': 'auto',
            'applies_on': 'future',
            'reward_ids': [Command.create({
                'reward_type': 'discount',
                'discount_mode': 'per_point',
                'discount': 1,
            })],
            'rule_ids': [Command.create({
                'reward_point_amount': '1',
                'reward_point_mode': 'money',
                'product_ids': self.env.ref('loyalty.ewallet_product_50'),
            })],
            'trigger_product_ids': self.env.ref('loyalty.ewallet_product_50'),
        })

        self.main_pos_config.open_ui()
        ewallet_product = self.env.ref('loyalty.ewallet_product_50')

        def check_coupon(points, history_count):
            created_card = self.env['loyalty.card'].search([('program_id', '=', ewallet_program.id), ('partner_id', '=', test_partner.id)])
            self.assertEqual(created_card.points, points, "The coupon should have %s points, got %s." % (points, created_card.points))
            self.assertEqual(len(created_card.history_ids), history_count, "The history should have %s entrie(s), got %s." % (history_count, len(created_card.history_ids)))

        card_id = self.env['loyalty.card']._get_or_create_pos_card(
            ewallet_program, test_partner.id,
        ).id
        pos_order = self.env['pos.order'].create({
            'config_id': self.main_pos_config.id,
            'session_id': self.main_pos_config.current_session_id.id,
            'partner_id': test_partner.id,
            'lines': [Command.create({
                'product_id': ewallet_product.id,
                'price_unit': 50,
                'qty': 1,
                'price_subtotal': 50.0,
                'price_subtotal_incl': 50.0,
                'card_id': card_id,
            })],
            'amount_paid': 50,
            'amount_return': 0,
            'amount_tax': 0,
            'amount_total': 50,
        })
        pos_order._process_loyalty()

        check_coupon(50, 1)
        # Re-processing the same order must not credit the card again.
        pos_order._process_loyalty()
        check_coupon(50, 1)

        # Spend 10 points: a reward line references the eWallet card and _process_loyalty
        # debits its points_cost.
        reward = ewallet_program.reward_ids[:1]
        new_pos_order = self.env['pos.order'].create({
            'config_id': self.main_pos_config.id,
            'session_id': self.main_pos_config.current_session_id.id,
            'partner_id': test_partner.id,
            'lines': [Command.create({
                'product_id': reward.discount_line_product_id.id,
                'price_unit': -10,
                'qty': 1,
                'price_subtotal': -10.0,
                'price_subtotal_incl': -10.0,
                'is_reward_line': True,
                'reward_id': reward.id,
                'card_id': card_id,
                'points_cost': 10,
            })],
            'amount_paid': 0,
            'amount_return': 0,
            'amount_tax': 0,
            'amount_total': 0,
        })
        new_pos_order._process_loyalty()
        # Check that the coupon points are reduced correctly
        check_coupon(40, 2)
        # Re-processing the same order must not debit the card again.
        new_pos_order._process_loyalty()
        check_coupon(40, 2)

    def test_programs_loaded(self):
        eur_currency = self.setup_other_currency('EUR')
        usd_loyalty = self.env['loyalty.program'].create({'name': "USD program"})
        eur_loyalty = self.env['loyalty.program'].create({'name': "EUR program", 'currency_id': eur_currency.id})
        loaded_programs = self.main_pos_config._get_program_ids()
        self.assertIn(usd_loyalty, loaded_programs)
        self.assertNotIn(eur_loyalty, loaded_programs)

    def test_gift_card_partner(self):
        """ Test that the gift card's partner is correctly set as the customer who bought it."""
        test_partner = self.env['res.partner'].create({'name': 'Test Partner'})
        LoyaltyProgram = self.env['loyalty.program']
        self.env.ref('loyalty.gift_card_product_50').write({'active': True})
        gift_card_program = LoyaltyProgram.browse(
            LoyaltyProgram.create_from_template('gift_card')['res_id']
        )
        gift_card_program.pos_report_print_id = self.env.ref('loyalty.report_gift_card')
        self.main_pos_config.open_ui()
        self.env['loyalty.card']._get_or_create_pos_card(
            gift_card_program, test_partner.id, 'test-code',
        )
        loyalty_card = self.env['loyalty.card'].search([('code', '=', 'test-code')])
        self.assertEqual(loyalty_card.partner_id, test_partner)

    def test_loyalty_product_loading(self):
        """ Test that loyalty products are loaded correctly in the PoS session. """
        new_product = self.env['product.product'].create({
            'name': 'New Product',
            'is_storable': True,
            'list_price': 1,
            'available_in_pos': True,
            'taxes_id': False,
        })

        self.env['loyalty.program'].search([]).write({
            'active': False,
        })

        self.env['loyalty.program'].create({
            'name': 'Program',
            'program_type': 'promotion',
            'trigger': 'auto',
            'applies_on': 'current',
            'reward_ids': [(0, 0, {
                'reward_type': 'product',
                'reward_product_id': new_product.id,
                'reward_product_qty': 1,
                'required_points': 2,
            })],
        })

        self.env['ir.config_parameter'].sudo().set_int('point_of_sale.limited_product_count', 1)

        self.main_pos_config.open_ui()
        current_session = self.main_pos_config.current_session_id

        data = current_session.load_data({
            'models': ['pos.config', 'product.template', 'product.product'],
            'only_records': True,
        })

        product = next((n for n in data['product.product'] if n['id'] == new_product.id and n['_is_pos_special_product']), None)
        self.assertIsNone(product,
                        "Loyalty product should not be _is_pos_special_product when program is inactive.")

        data = current_session.load_data({
            'models': ['pos.config', 'product.template', 'product.product'],
            'only_records': True,
        })

        product = next((n for n in data['product.template'] if n['id'] == new_product.product_tmpl_id.id), None)
        self.assertIsNotNone(product,
                        "Loyalty product should be loaded in the PoS session when program is active.")

        self.assertIsNone(next((n for n in data['product.product'] if n['id'] == new_product.id and n['_is_pos_special_product']), None),
                        "Loyalty product should not be _is_pos_special_product since it is loaded.")

        # Make the product not available in the PoS
        new_product.write({'available_in_pos': False})

        data = current_session.load_data({
            'models': ['pos.config', 'product.template', 'product.product'],
            'only_records': True,
        })

        self.assertIn(new_product.product_tmpl_id.id, [product['id'] for product in data['product.template']],
                        "Loyalty product should be loaded in the PoS session when it is used in a program, even if not available in the PoS.")

        self.assertIsNotNone(next((n for n in data['product.product'] if n['id'] == new_product.id and n['_is_pos_special_product']), None),
                        "Loyalty product should be in _pos_special_products_ids since it is loaded but not available in the PoS.")

    def test_product_loading_without_gift_card(self):
        """
        Test that products are loaded correctly in the PoS session of company
        if special loyalty products are not visible to them
        """
        gift_card = self.env.ref('loyalty.gift_card_product_50').sudo()
        gift_card.company_id = self.env.company

        self.env.user.company_ids = self.env.company  # else programs from other companies leak in

        company_b_data = self.setup_other_company(name='Company B')
        company_b = company_b_data['company']
        payment_method = self.env['pos.payment.method'].create({
            'name': 'Cash',
            'type': 'cash',
            'receivable_account_id': company_b_data['default_account_receivable'].id,
            'journal_id': company_b_data['default_journal_cash'].id,
            'company_id': company_b.id,
        })
        pos_config = self.env['pos.config'].create({
            'name': 'new pos',
            'company_id': company_b.id,
            'journal_id': company_b_data['default_journal_sale'].id,
            'payment_method_ids': [Command.set([payment_method.id])],
        })
        pos_config.open_ui()
        current_session = pos_config.current_session_id
        data = current_session.with_company(company_b).load_data({'models': ['pos.config', 'product.template'], 'only_records': True})
        self.assertTrue(len(data['product.template']) > 0)
        self.assertNotIn(gift_card.product_tmpl_id.id, [product['id'] for product in data['product.template']],
                        "Product should be loaded in the PoS session, even if Gift card is not available in the PoS.")

    def test_incremental_load_rule_valid_products_of_changed_products(self):
        """Products entering or leaving an unchanged rule after the last sync:
        the rule has to be resent with its up-to-date valid_product_ids."""
        self.env['loyalty.program'].search([]).write({'active': False})
        program = self.env['loyalty.program'].create({
            'name': 'Loyalty',
            'program_type': 'loyalty',
            'trigger': 'auto',
            'applies_on': 'both',
            'rule_ids': [Command.create({
                'reward_point_mode': 'money',
                'reward_point_amount': 1,
                'product_domain': '[("available_in_pos", "=", True)]',
            })],
        })
        rule = program.rule_ids
        old_product = self.env['product.product'].create({
            'name': 'Old Socks',
            'list_price': 20,
            'available_in_pos': True,
        })
        self.main_pos_config.open_ui()
        session = self.main_pos_config.current_session_id

        # The client cached the rule and the products a while ago
        self.env.flush_all()
        old_date = fields.Datetime.now() - timedelta(days=30)
        self.env.cr.execute("UPDATE loyalty_rule SET write_date = %s", (old_date,))
        self.env.cr.execute("UPDATE product_product SET write_date = %s", (old_date,))
        self.env.cr.execute("UPDATE product_template SET write_date = %s", (old_date,))
        self.env.invalidate_all()
        cache = {
            model: {str(record.id): floor(record.write_date.timestamp()) for record in self.env[model].search([])}
            for model in ('loyalty.rule', 'product.product', 'product.template')
        }

        def load_rules_from_cache():
            # non-stored compute: a new request would not have it cached
            rule.invalidate_recordset(['valid_product_ids'])
            data = session.load_data({'models': ['loyalty.rule'], 'records': cache, 'only_records': True})
            return {r['id']: r for r in data['loyalty.rule']}

        self.assertNotIn(rule.id, load_rules_from_cache(), "unchanged rule is not resent when no product changed")

        old_product.available_in_pos = False
        rules = load_rules_from_cache()
        self.assertIn(rule.id, rules, "rule must be resent when a product left it since the last sync")
        self.assertNotIn(old_product.id, rules[rule.id]['valid_product_ids'])

        new_product = self.env['product.product'].create({
            'name': 'New Socks',
            'list_price': 20,
            'available_in_pos': True,
        })
        rules = load_rules_from_cache()
        self.assertIn(new_product.id, rules[rule.id]['valid_product_ids'])

    def test_loyalty_rule_matches_variant_tag_hidden_from_cashier(self):
        """A product still qualifies for a PoS loyalty rule when its variant tag is hidden from the cashier."""
        tag = self.env['product.tag'].create({'name': 'Loyalty Tag'})
        product = self.env['product.product'].create({
            'name': 'Tagged Product',
            'available_in_pos': True,
            'additional_product_tag_ids': [Command.link(tag.id)],
        })
        program = self.env['loyalty.program'].create({
            'name': 'Tagged Promotion',
            'program_type': 'promotion',
            'rule_ids': [Command.create({'product_tag_id': tag.id})],
        })
        self.main_pos_config.open_ui()
        self.env['ir.access'].create({
            'name': 'Hide Loyalty Tag',
            'model_id': self.env['ir.model']._get_id('product.tag'),
            'operation': 'r',
            'domain': repr([('id', '!=', tag.id)]),
        })
        self.env.invalidate_all()

        # Prime the cashier's tag cache with the restricted relation.
        self.assertFalse(product.with_user(self.pos_user).additional_product_tag_ids)
        session = self.main_pos_config.current_session_id.with_user(self.pos_user)
        rules = session.load_data({'models': ['loyalty.rule'], 'only_records': True})['loyalty.rule']
        loaded_rules = {rule['id']: rule for rule in rules}
        self.assertEqual(loaded_rules[program.rule_ids.id]['valid_product_ids'], product.ids)

    def _setup_gift_card_communication(self):
        self.mail_template = self.env['mail.template'].create({
            'name': 'Test Gift Card Email',
            'model_id': self.env.ref('loyalty.model_loyalty_card').id,
            'subject': 'Your Gift Card',
            'body_html': '<p>Here is your gift card: {{ object.code }}</p>',
        })

        self.gift_card_report = self.env['ir.actions.report'].create({
                'name': 'Test Gift Card Report',
                'model': 'loyalty.card',
                'report_type': 'qweb-pdf',
                'report_name': 'loyalty.report_gift_card_document',
            })

        # Create a gift card program
        self.gift_card_program = self.env['loyalty.program'].create({
            'name': 'Test Gift Card Program',
            'program_type': 'gift_card',
            'applies_on': 'future',
            'trigger': 'auto',
            'rule_ids': [Command.create({
                'reward_point_mode': 'money',
                'reward_point_amount': 1,
                'product_ids': self.env.ref('loyalty.gift_card_product_50'),
            })],
            'reward_ids': [Command.create({
                'reward_type': 'discount',
                'discount_mode': 'per_point',
                'discount': 1,
                'discount_applicability': 'order',
                'required_points': 1,
            })],
            'trigger_product_ids': self.env.ref('loyalty.gift_card_product_50'),
            'mail_template_id': self.mail_template.id,
            'pos_report_print_id': self.gift_card_report.id
        })

        self.test_partner = self.env['res.partner'].create({
            'name': 'Test Customer',
            'email': 'test.customer@example.com',
        })

    def test_gift_card_email_logged_to_pos_order_chatter(self):
        """
        Test that when a gift card is created and an email is sent,
        the email content is logged to the pos.order's chatter.
        """
        self._setup_gift_card_communication()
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
        self._setup_gift_card_communication()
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
        self._setup_gift_card_communication()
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

    def test_updated_gift_card_is_sent_and_printed(self):
        """Test that an updated gift card with remaining balance is sent and printed."""
        self._setup_gift_card_communication()
        self.main_pos_config.open_ui()
        example_order_1 = self.env['pos.order'].create({
            'name': 'Gift Card Sold',
            'amount_paid': 50.0,
            'amount_total': 50.0,
            'amount_tax': 0.0,
            'amount_return': 0.0,
            'session_id': self.main_pos_config.current_session_id.id,
            'state': 'paid',
        })
        gift_card = self.env['loyalty.card'].create({
            'program_id': self.gift_card_program.id,
            'partner_id': self.test_partner.id,
            'code': 'TEST-GIFT-CARD-002',
            'history_ids': [(0, 0, {
                'order_model': 'pos.order',
                'order_id': example_order_1.id,
                'description': 'sold',
                'used': 0,
                'issued': 50.0,
            })],
        })
        reward = self.gift_card_program.reward_ids[0]
        pos_order = self.env['pos.order'].create({
            'config_id': self.main_pos_config.id,
            'session_id': self.main_pos_config.current_session_id.id,
            'partner_id': self.test_partner.id,
            'lines': [Command.create({
                'product_id': self.env.ref('loyalty.gift_card_product_50').id,
                'price_unit': -20,
                'qty': 1,
                'price_subtotal': -20.0,
                'price_subtotal_incl': -20.0,
                'reward_id': reward.id,
                'card_id': gift_card.id,
                'is_reward_line': True,
            })],
            'amount_paid': 20.0,
            'amount_total': 20.0,
            'amount_tax': 0.0,
            'amount_return': 0.0,
        })

        pos_order._process_loyalty()

        self.assertEqual(gift_card.points, 30)
        mail = self.env['mail.mail'].search([
            ('model', '=', 'loyalty.card'),
            ('res_id', '=', gift_card.id),
        ], order='id desc', limit=1)

        self.assertTrue(mail, "An email should be created for the updated gift card")
        result = pos_order.read_pos_data([], self.main_pos_config)
        gift_card_data = next(
            card for card in result['loyalty.card']
            if card['id'] == gift_card.id
        )
        self.assertEqual(gift_card_data['_pos_report_print_id'], self.gift_card_program.pos_report_print_id.id)

    def test_pos_unlink_reward(self):
        program = self._create_loyalty_program()
        reward = program.reward_ids
        self._create_order([self._line(self.whiteboard_pen_product, 5, 0, reward_id=reward.id)])
        # A reward used by a saved order cannot be deleted (the UI offers no archive
        # action), so unlink archives it instead of removing it.
        reward.unlink()
        self.assertTrue(reward.exists())
        self.assertFalse(reward.active)

    def test_receipt_loyalty_points_summary(self):
        program = self._create_loyalty_program(
            rule_vals={'product_ids': self.whiteboard_pen_product.ids, 'reward_point_mode': 'unit'},
            reward_vals={
                'reward_type': 'product',
                'reward_product_id': self.whiteboard_pen_product.id,
                'required_points': 4,
            },
        )
        order = self._create_order([
            self._line(self.whiteboard_pen_product, 4, 5),
            self._line(
                self.whiteboard_pen_product, 1, 0,
                is_reward_line=True, reward_id=program.reward_ids.id,
            ),
        ])

        extra_data = order.order_receipt_generate_data()['extra_data']
        self.assertEqual(extra_data['loyalties'], [
            {'name': program.portal_point_name, 'type': 'Won:', 'points': 4},
            {'name': program.portal_point_name, 'type': 'Spent:', 'points': 4},
            {'name': program.portal_point_name, 'type': 'Balance:', 'points': 0},
        ])
        self.assertEqual(extra_data['total_item_count'], 4)
