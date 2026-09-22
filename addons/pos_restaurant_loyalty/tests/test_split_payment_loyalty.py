from odoo.fields import Command
from odoo.tests import tagged

from odoo.addons.point_of_sale.tests.test_frontend import TestPointOfSaleHttpCommon


@tagged('post_install', '-at_install')
class TestSplitPaymentLoyalty(TestPointOfSaleHttpCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.split_payment_product = cls.main_pos_config.split_payment_product_id
        cls.burger, cls.wine = cls.env['product.product'].create([
            {'name': 'Burger', 'available_in_pos': True, 'list_price': 12},
            {'name': 'Wine', 'available_in_pos': True, 'list_price': 25},
        ])
        cls.carol = cls.env['res.partner'].create({'name': 'Carol'})
        cls.env['loyalty.program'].search([]).write({'active': False})
        cls.main_pos_config.open_ui()

    def _create_program(self, program_type, applies_on, **rule_vals):
        return self.env['loyalty.program'].create({
            'name': program_type,
            'program_type': program_type,
            'trigger': 'auto',
            'applies_on': applies_on,
            'rule_ids': [Command.create({'reward_point_amount': 1, 'minimum_qty': 1, **rule_vals})],
            'reward_ids': [Command.create({
                'reward_type': 'discount',
                'discount_mode': 'percent',
                'discount': 10,
                'discount_applicability': 'order',
            })],
        })

    def _create_order(self, lines, partner=None, **vals):
        order = self.env['pos.order'].create({
            'session_id': self.main_pos_config.current_session_id.id,
            'partner_id': partner and partner.id,
            'lines': [Command.create({
                'product_id': product.id,
                'qty': qty,
                'price_unit': price,
                'price_subtotal': qty * price,
                'price_subtotal_incl': qty * price,
            }) for product, qty, price in lines],
            'amount_paid': 0,
            'amount_return': 0,
            'amount_tax': 0,
            'amount_total': 0,
            **vals,
        })
        order._process_loyalty()
        return order

    def _split_bill(self):
        """ Carol's table (49.00) of which two guests paid 10.00 and 12.00 through split payments. """
        origin = self._create_order([
            (self.burger, 2, 12),
            (self.wine, 1, 25),
            (self.split_payment_product, -1, 22),
        ], self.carol)
        shares = self.env['pos.order'].concat(
            self._create_order([(self.split_payment_product, 1, amount)], split_origin_order_uuid=origin.uuid)
            for amount in (10, 12)
        )
        return origin, shares

    def test_split_payment_points_go_to_the_origin_order(self):
        for mode, points in (('money', 49), ('order', 1), ('unit', 3)):
            with self.subTest(mode=mode):
                program = self._create_program('loyalty', 'both', reward_point_mode=mode)
                _origin, shares = self._split_bill()
                self.assertEqual(program.coupon_ids.partner_id, self.carol)
                self.assertEqual(program.coupon_ids.points, points)
                self.assertFalse(program.coupon_ids.history_ids.filtered(
                    lambda h: h.order_model == 'pos.order' and h.order_id in shares.ids
                ))

    def test_split_payment_lines_do_not_break_promotion_minimums(self):
        promotion = self._create_program('promotion', 'current', reward_point_mode='order', minimum_amount=50)
        origin = self._create_order([(self.wine, 1, 100), (self.split_payment_product, -1, 60)], self.carol)
        share = self._create_order([(self.split_payment_product, 1, 60)], split_origin_order_uuid=origin.uuid)
        self.assertTrue(promotion.rule_ids._is_fulfilled(origin))
        self.assertFalse(promotion.rule_ids._is_fulfilled(share))

    def test_split_payment_next_order_coupons(self):
        """ Only the origin order earns a next order coupon, on the whole table (49.00). """
        program = self._create_program('next_order_coupons', 'future', reward_point_mode='order', minimum_amount=40)
        origin, _shares = self._split_bill()
        self.assertEqual(program.coupon_ids.source_pos_order_id, origin)

    def test_split_payment_refund_reverses_the_points_of_the_whole_table(self):
        """ Carol earned 49 points: a refund never takes back more than that. """
        def refund(lines):
            order = self.env['pos.order'].create({
                'session_id': self.main_pos_config.current_session_id.id,
                'partner_id': self.carol.id,
                'is_refund': True,
                'lines': [Command.create({
                    'product_id': line.product_id.id,
                    'qty': -line.qty,
                    'price_unit': line.price_unit,
                    'price_subtotal': line.price_subtotal,
                    'price_subtotal_incl': line.price_subtotal_incl,
                    'refunded_orderline_id': line.id,
                }) for line in lines],
                'amount_paid': 0,
                'amount_return': 0,
                'amount_tax': 0,
                'amount_total': 0,
            })
            return order._get_refund_reversal_points(program)['issued']

        program = self._create_program('loyalty', 'both', reward_point_mode='money')
        origin, shares = self._split_bill()
        burgers, wine, split_payment = origin.lines
        self.assertAlmostEqual(refund(burgers + wine), -49)
        self.assertAlmostEqual(refund(burgers + wine + split_payment), -49)
        self.assertAlmostEqual(refund(burgers), -24)
        self.assertAlmostEqual(refund(shares.lines), 0)
