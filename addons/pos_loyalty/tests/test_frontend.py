# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import date, timedelta
from unittest.mock import patch
from uuid import uuid4
from freezegun import freeze_time

from odoo import Command, fields
from odoo.tests import tagged

from odoo.addons.point_of_sale.tests.test_frontend import TestPointOfSaleHttpCommon


@tagged("post_install", "-at_install")
class TestUi(TestPointOfSaleHttpCommon):

    _test_user_groups = None  # FIXME list needed groups

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        # Disable any programs during the test
        cls.env['loyalty.program'].search([]).write({'active': False})
        cls.promo_programs = cls.env["loyalty.program"]

        # code promo program -> discount on specific products
        cls.code_promo_program = cls.env['loyalty.program'].create({
            'name': 'Promo Code Program - Discount on Specific Products',
            'program_type': 'promotion',
            'trigger': 'with_code',
            'applies_on': 'current',
            'rule_ids': [(0, 0, {
                'mode': 'with_code',
                'code': 'promocode',
            })],
            'reward_ids': [(0, 0, {
                'reward_type': 'discount',
                'discount': 50,
                'discount_mode': 'percent',
                'discount_applicability': 'specific',
                'discount_product_ids': cls.whiteboard_pen.product_variant_id | cls.magnetic_board.product_variant_id | cls.desk_organizer.product_variant_id,
            })],
        })
        cls.promo_programs |= cls.code_promo_program

        # auto promo program on current order
        #   -> discount on cheapest product
        cls.auto_promo_program_current = cls.env['loyalty.program'].create({
            'name': 'Auto Promo Program - Cheapest Product',
            'program_type': 'promotion',
            'trigger': 'auto',
            'rule_ids': [(0, 0, {})],
            'reward_ids': [(0, 0, {
                'reward_type': 'discount',
                'discount': 90,
                'discount_mode': 'percent',
                'discount_applicability': 'cheapest',
            })]
        })
        cls.promo_programs |= cls.auto_promo_program_current

        # auto promo program on next order
        #   -> discount on order (global discount)
        cls.auto_promo_program_next = cls.env['loyalty.program'].create({
            'name': 'Auto Promo Program - Global Discount',
            'program_type': 'promotion',
            'trigger': 'auto',
            'applies_on': 'future',
            'rule_ids': [(0, 0, {})],
            'reward_ids': [(0, 0, {
                'reward_type': 'discount',
                'discount': 10,
                'discount_mode': 'percent',
                'discount_applicability': 'order',
            })]
        })
        cls.promo_programs |= cls.auto_promo_program_next
        cls.promo_programs.write({
            'pos_config_ids': [Command.link(cls.main_pos_config.id)],
        })

        # coupon program -> free product
        cls.coupon_program = cls.env['loyalty.program'].create({
            'name': 'Coupon Program - Buy 3 Take 2 Free Product',
            'program_type': 'coupons',
            'trigger': 'with_code',
            'applies_on': 'current',
            'rule_ids': [(0, 0, {
                'product_ids': cls.desk_organizer.product_variant_ids.ids,
                'reward_point_mode': 'unit',
                'minimum_qty': 3,
            })],
            'reward_ids': [(0, 0, {
                'reward_type': 'product',
                'reward_product_id': cls.desk_organizer.product_variant_id.id,
                'reward_product_qty': 1,
                'required_points': 1.5,
            })],
            'pos_config_ids': [Command.link(cls.main_pos_config.id)],
        })

        # Create coupons for the coupon program and change the code
        # to be able to use them in the frontend tour.
        cls.env["loyalty.generate.wizard"].with_context(
            {"active_id": cls.coupon_program.id}
        ).create({"coupon_qty": 4, 'points_granted': 4.5}).generate_coupons()
        cls.coupon1, cls.coupon2, cls.coupon3, cls.coupon4 = cls.coupon_program.coupon_ids
        cls.coupon1.write({"code": "1234"})
        cls.coupon2.write({"code": "5678"})
        cls.coupon3.write({"code": "1357"})
        cls.coupon4.write({"code": "2468"})

        # Set the programs to the pos config.
        # Remove fiscal position and pricelist.
        cls.main_pos_config.write({
            'tax_regime_selection': False,
            'use_pricelist': False,
        })
        cls.main_pos_config.with_user(cls.pos_user).open_ui()
        cls.product_b.uom_id = cls.env.ref('uom.product_uom_unit').id

    def create_programs(self, details):
        """
        Create loyalty programs based on the details given.
        :param details: list of tuple ('name': str, 'program_type': 'gift_card' or 'ewallet')
        """
        LoyaltyProgram = self.env['loyalty.program']
        programs = {} # map: name -> program
        for (name, program_type) in details:
            program_id = LoyaltyProgram.create_from_template(program_type)['res_id']
            program = LoyaltyProgram.browse(program_id)
            program.write({'name': name})
            programs[name] = program
        return programs

    def _ui_line(self, product, qty, price_unit=None, **kwargs):
        """Return one order line in the shape the PoS sends it."""
        price_unit = product.lst_price if price_unit is None else price_unit
        taxes = product.taxes_id.filtered_domain(
            self.env['account.tax']._check_company_domain(self.env.company),
        )
        amounts = taxes.compute_all(price_unit, self.main_pos_config.currency_id, qty) if taxes else {
            'total_excluded': price_unit * qty,
            'total_included': price_unit * qty,
        }
        return Command.create({
            'product_id': product.id,
            'qty': qty,
            'price_unit': price_unit,
            'price_subtotal': amounts['total_excluded'],
            'price_subtotal_incl': amounts['total_included'],
            'tax_ids': [Command.set(taxes.ids)],
            **kwargs,
        })

    def _sync_paid_order(self, lines, partner=None, **order_vals):
        """Validate an order through `sync_from_ui`, the way the PoS does, and return it."""
        session = self.main_pos_config.current_session_id
        total = sum(line[2]['price_subtotal_incl'] for line in lines)
        untaxed = sum(line[2]['price_subtotal'] for line in lines)
        order_uuid = str(uuid4())
        self.env['pos.order'].sync_from_ui([{
            'uuid': order_uuid,
            'session_id': session.id,
            'company_id': self.main_pos_config.company_id.id,
            'partner_id': partner.id if partner else False,
            'date_order': fields.Datetime.to_string(fields.Datetime.now()),
            'user_id': self.env.uid,
            'to_invoice': False,
            'amount_tax': total - untaxed,
            'amount_total': total,
            'amount_paid': total,
            'amount_return': 0,
            'lines': lines,
            'payment_ids': [Command.create({
                'amount': total,
                'name': fields.Datetime.now(),
                'payment_method_id': session.payment_method_ids.filtered(
                    lambda pm: pm.type == 'cash',
                )[:1].id,
            })],
            **order_vals,
        }])
        return self.env['pos.order'].search([('uuid', '=', order_uuid)])

    def test_coupon_and_next_order_coupon_sync(self):
        """A coupon pays its free products with its points, every paid order earns a coupon
        of the next order program, and that coupon is spent when used."""
        organizer = self.desk_organizer.product_variant_id
        free_organizer = self.coupon_program.reward_ids
        self._sync_paid_order([
            self._ui_line(organizer, 9),
            self._ui_line(
                organizer, 3, 0,
                is_reward_line=True, reward_id=free_organizer.id, card_id=self.coupon1.id,
            ),
        ], applied_codes=['1234'])
        self.assertEqual(self.coupon1.points, 0)
        self.assertEqual(self.coupon2.points, 4.5)
        self.assertEqual(self.coupon_program.pos_order_count, 1)
        next_coupon = self.auto_promo_program_next.coupon_ids
        self.assertEqual(next_coupon.points, 1)

        discount = self.auto_promo_program_next.reward_ids
        self._sync_paid_order([
            self._ui_line(organizer, 1),
            self._ui_line(
                discount.discount_line_product_id, 1, -0.51,
                is_reward_line=True, reward_id=discount.id, card_id=next_coupon.id,
            ),
        ], applied_codes=[next_coupon.code])
        self.assertEqual(sum(next_coupon.history_ids.mapped('used')), 1)
        self.assertEqual(self.auto_promo_program_next.pos_order_count, 1)
        self.assertEqual(len(self.auto_promo_program_next.coupon_ids), 1)

    def test_promotion_program_with_global_discount(self):
        """
        - Create a promotion with a discount of 10%
        - Create a product with no taxes
        - Enable the global discount feature, and make sure the Discount product
            has a tax set on it.
        - Test that customer get correct loyalty points after discount
        """

        if not self.env["ir.module.module"].search([("name", "=", "pos_discount"), ("state", "=", "installed")]):
            self.skipTest("pos_discount module is required for this test")
        LoyaltyProgram = self.env['loyalty.program']
        (LoyaltyProgram.search([])).write({'pos_ok': False})

        tax = self.env["account.tax"].create({
            "name": "C01 Tax",
            "amount": "0.00",
        })

        self.discount_product = self.env["product.product"].create(
            {
                "name": "Discount Product",
                "type": "service",
                "list_price": 0,
                "available_in_pos": True,
                "taxes_id": [(6, 0, [tax.id])],
            }
        )

        self.cash_journal = self.env['account.journal'].create(
            {'name': 'CASH journal', 'type': 'cash', 'code': 'CSHDI'})
        self.cash_payment_method = self.env['pos.payment.method'].create({
            'name': 'Cash Test',
            'type': 'cash',
            'journal_id': self.cash_journal.id,
            'receivable_account_id': self.main_pos_config.payment_method_ids.filtered(
                lambda s: s.type == 'cash').receivable_account_id.id
        })

        self.main_pos_config2 = self.main_pos_config.copy({
            'payment_method_ids': self.cash_payment_method
        })
        self.main_pos_config2.write({
            'module_pos_discount': True,
            'discount_product_id': self.discount_product.id,
            'discount_pc': 20,
        })

        self.loyalty_program = self.env['loyalty.program'].create({
            'name': 'Coupon Program - Pricelist',
            'program_type': 'coupons',
            'trigger': 'with_code',
            'applies_on': 'current',
            'pos_ok': True,
            'pos_config_ids': [Command.link(self.main_pos_config.id)],
            'rule_ids': [(0, 0, {
                'reward_point_mode': 'order',
                'reward_point_amount': 1,
                'minimum_amount': 0,
            })],
            'reward_ids': [(0, 0, {
                'reward_type': 'discount',
                'required_points': 1,
                'discount': 10,
                'discount_mode': 'percent',
                'discount_applicability': 'order',
            })],
        })
        loyalty_program2 = self.create_programs([('Loyalty P', 'loyalty')])['Loyalty P']
        partner = self.env['res.partner'].create({'name': 'AAAA'})
        self.env['loyalty.card'].create({
            'program_id': loyalty_program2.id,
            'partner_id': partner.id,
        })

        self.product = self.env["product.product"].create(
            {
                "name": "Test Product 1",
                "is_storable": True,
                "list_price": 100,
                "available_in_pos": True,
            }
        )

        self.main_pos_config2.with_user(self.pos_user).open_ui()

        self.start_pos_tour("PosCouponTour5", pos_config=self.main_pos_config2)

    def test_specific_product_discount_with_global_discount(self):
        if self.env['ir.module.module']._get('pos_discount').state != 'installed':
            self.skipTest("pos_discount module is required for this test")

        self.env['loyalty.program'].search([]).write({'active': False})

        self.discount_product = self.env["product.product"].create({
            "name": "Discount Product",
            "type": "service",
            "list_price": 0,
            "available_in_pos": True,
        })

        self.main_pos_config2 = self.main_pos_config.copy({
            'module_pos_discount': True,
            'discount_product_id': self.discount_product.id,
            'discount_pc': 50,
        })

        self.product_a = self.env['product.product'].create({
            'name': "Product A",
            'is_storable': True,
            'list_price': 80,
            'available_in_pos': True,
            'taxes_id': False,
        })

        self.env['loyalty.program'].create({
            'name': 'Discount on Specific Products',
            'program_type': 'promotion',
            'trigger': 'auto',
            'applies_on': 'current',
            'rule_ids': [(0, 0, {
                'reward_point_mode': 'order',
                'minimum_qty': 0
            })],
            'reward_ids': [(0, 0, {
                'reward_type': 'discount',
                'required_points': 1,
                'discount': 40,
                'discount_mode': 'per_order',
                'discount_applicability': 'specific',
                'discount_product_ids': [Command.set(self.product_a.ids)],
            })],
            'pos_config_ids': [Command.link(self.main_pos_config2.id)],
        })

        self.main_pos_config2.with_user(self.pos_user).open_ui()
        self.start_pos_tour("PosLoyaltySpecificProductDiscountWithGlobalDiscount", pos_config=self.main_pos_config2)

    def test_loyalty_free_product_points_sync(self):
        """Free products paid with the points of the customer's card, per unit and per money spent."""
        pen = self.whiteboard_pen.product_variant_id
        unit_program, money_program = self.env['loyalty.program'].create([{
            'name': 'Buy 4 whiteboard_pen, Take 1 whiteboard_pen',
            'program_type': 'loyalty',
            'applies_on': 'both',
            'rule_ids': [Command.create({
                'product_ids': pen.ids,
                'reward_point_mode': 'unit',
                'minimum_qty': 1,
            })],
            'reward_ids': [Command.create({
                'reward_type': 'product',
                'reward_product_id': pen.id,
                'required_points': 4,
            })],
        }, {
            'name': 'Loyalty Program',
            'program_type': 'loyalty',
            'applies_on': 'both',
            'rule_ids': [Command.create({'reward_point_mode': 'money', 'minimum_qty': 1})],
            'reward_ids': [Command.create({
                'reward_type': 'product',
                'reward_product_id': pen.id,
                'required_points': 5,
            })],
        }])
        unit_reward, money_reward = unit_program.reward_ids, money_program.reward_ids
        aaa, bbb, ccc, ddd = self.env['res.partner'].create([
            {'name': name} for name in ('AAA', 'BBB', 'CCC', 'DDD')
        ])
        money_program.active = False

        def free_pen(reward, qty=1):
            return self._ui_line(pen, qty, 0, is_reward_line=True, reward_id=reward.id)

        self._sync_paid_order([self._ui_line(pen, 2)], partner=aaa)
        aaa_card = unit_program.coupon_ids
        self._sync_paid_order([self._ui_line(pen, 2), free_pen(unit_reward)], partner=aaa)
        self._sync_paid_order([self._ui_line(pen, 4)], partner=aaa)
        self.assertEqual(aaa_card.points, 4)
        self.assertEqual(unit_program.pos_order_count, 1)
        self.assertEqual(
            [(sum(lines.mapped('issued')), sum(lines.mapped('used')))
             for lines in aaa_card.history_ids.sorted('id').grouped('order_id').values()],
            [(2, 0), (2, 4), (4, 0)],
        )
        self._sync_paid_order([self._ui_line(pen, 1), free_pen(unit_reward)], partner=aaa)
        self._sync_paid_order([self._ui_line(pen, 4)], partner=ccc)
        self._sync_paid_order([self._ui_line(pen, 3)], partner=bbb)
        self._sync_paid_order([self._ui_line(pen, 1)])
        self.assertEqual(aaa_card.points, 1)
        self.assertEqual(
            [(card.partner_id, card.points) for card in unit_program.coupon_ids - aaa_card],
            [(ccc, 4), (bbb, 3)],
        )
        self.assertEqual(unit_program.pos_order_count, 2)

        money_program.active = True
        unit_program.active = False
        self._sync_paid_order([
            self._ui_line(self.desk_organizer.product_variant_id, 2),
            free_pen(money_reward),
        ], partner=ddd)
        self.assertAlmostEqual(money_program.coupon_ids.points, 5.2)

    def test_gift_card_and_ewallet_payments(self):
        """Paying one order with two gift cards of the same program keeps both payment lines
        and debits each card its own amount. Refunding an invoiced order to the customer's
        eWallet keeps a positive quantity on the credit note and credits the eWallet."""
        self.env['loyalty.program'].search([]).write({'pos_ok': False})
        self.env.ref('loyalty.ewallet_product_50').product_tmpl_id.active = True
        programs = self.create_programs([('gift_card', 'gift_card'), ('ewallet', 'ewallet')])
        card_1, card_2 = self.env['loyalty.card'].create([
            {'program_id': programs['gift_card'].id, 'code': '044111111'},
            {'program_id': programs['gift_card'].id, 'code': '044222222'},
        ])
        card_1._adjust_points({card_1: 20}, "Initial balance")
        card_2._adjust_points({card_2: 15}, "Initial balance")
        partner_aaa = self.env['res.partner'].create({'name': 'Ewal'})

        self.start_pos_tour("GiftCardAndEWalletPaymentsTour")

        self.assertEqual(card_1.points, 0, "The first card should be fully spent")
        self.assertEqual(card_2.points, 0, "The second card should be fully spent")
        self.assertEqual(sum(card_1.history_ids.mapped('used')), 20)
        self.assertEqual(sum(card_2.history_ids.mapped('used')), 15)

        refund_orders = self.main_pos_config.current_session_id.order_ids.filtered(
            lambda o: o.partner_id == partner_aaa and o.refunded_order_id and o.account_move and o.account_move.move_type == 'out_refund'
        )
        self.assertEqual(len(refund_orders), 1, "A single invoiced refund order should be created.")

        refund_order = refund_orders[0]
        refunded_product_line = refund_order.lines.filtered('refunded_orderline_id')[:1]
        self.assertTrue(refunded_product_line, "Refund order should contain a refunded product line.")

        invoice_product_line = refund_order.account_move.invoice_line_ids.filtered(
            lambda l: l.product_id == refunded_product_line.product_id,
        )
        self.assertTrue(invoice_product_line, "Credit note should contain the refunded product line.")
        self.assertEqual(invoice_product_line[:1].quantity, 1, "Refunded product quantity on credit note must be positive (1).")
        ewallet = self.env['loyalty.card'].search([('partner_id', '=', partner_aaa.id)])
        self.assertEqual(ewallet.points, 20)

    def test_gift_card_and_ewallet_programs_sales(self):
        """Each gift card / eWallet sale credits a card of the program chosen on its line:
        a card per gift card, with its code when given, and a card per eWallet and customer."""
        self.env['loyalty.program'].search([]).write({'pos_ok': False})
        programs = self.create_programs([
            ('gift_card_1', 'gift_card'),
            ('gift_card_2', 'gift_card'),
            ('ewallet_1', 'ewallet'),
            ('ewallet_2', 'ewallet'),
        ])
        gift_card_product = self.env.ref('loyalty.gift_card_product_50')
        top_up_product = self.env.ref('loyalty.ewallet_product_50')
        partner_aaa, partner_bbb = self.env['res.partner'].create([{'name': 'AAAAAAA'}, {'name': 'BBBBBBB'}])

        for product, program, price, partner, code in (
            (gift_card_product, 'gift_card_1', 10, None, None),
            (gift_card_product, 'gift_card_2', 20, None, None),
            (gift_card_product, 'gift_card_1', 125, None, 'test-card-0000'),
            (gift_card_product, 'gift_card_2', 125, None, 'test-card-0001'),
            (top_up_product, 'ewallet_1', 30, partner_aaa, None),
            (top_up_product, 'ewallet_2', 40, partner_aaa, None),
            (top_up_product, 'ewallet_1', 50, partner_bbb, None),
        ):
            gift_card_vals = {'program_id': programs[program].id, **({'code': code} if code else {})}
            self._sync_paid_order([self._ui_line(product, 1, price, gift_card_vals=gift_card_vals)], partner=partner)
        reward = programs['ewallet_1'].reward_ids
        self._sync_paid_order([
            self._ui_line(self.whiteboard_pen.product_variant_id, 2, 6),
            self._ui_line(
                reward.discount_line_product_id, 1, -12, is_reward_line=True, reward_id=reward.id,
                card_id=programs['ewallet_1'].coupon_ids.filtered(lambda card: card.partner_id == partner_aaa).id,
            ),
        ], partner=partner_aaa)

        def cards(program):
            return sorted(
                (card.partner_id.name or '', card.points, card.code if card.code.startswith('test-card') else '')
                for card in programs[program].coupon_ids
            )
        self.assertEqual(cards('gift_card_1'), [('', 10, ''), ('', 125, 'test-card-0000')])
        self.assertEqual(cards('gift_card_2'), [('', 20, ''), ('', 125, 'test-card-0001')])
        self.assertEqual(cards('ewallet_1'), [('AAAAAAA', 18, ''), ('BBBBBBB', 50, '')])
        self.assertEqual(cards('ewallet_2'), [('AAAAAAA', 40, '')])

    def test_dont_grant_points_reward_order_lines(self):
        """
        Make sure that points granted per unit are only given
        for the product -non reward- lines!
        """
        loyalty_program =self.env['loyalty.program'].create({
            'name': 'Loyalty Program',
            'program_type': 'loyalty',
            'applies_on': 'both',
            'trigger': 'auto',
            'rule_ids': [(0, 0, {
                'reward_point_amount': 1,
                'reward_point_mode': 'unit',
                'minimum_qty': 2,
            })],
            'reward_ids': [(0, 0, {
                'reward_type': 'discount',
                'discount': 100,
                'discount_mode': 'percent',
                'discount_applicability': 'cheapest',
                'required_points': 2,
            })],
        })

        partner = self.env['res.partner'].create({'name': 'A Test Partner'})
        reward = loyalty_program.reward_ids
        # 2 units earn 2 points, the 100% discount on the cheapest one costs them.
        self._sync_paid_order([
            self._ui_line(self.desk_organizer.product_variant_id, 1),
            self._ui_line(self.whiteboard_pen.product_variant_id, 1),
            self._ui_line(
                reward.discount_line_product_id, 1, -3.2,
                is_reward_line=True, reward_id=reward.id,
            ),
        ], partner=partner)

        loyalty_card = loyalty_program.coupon_ids.filtered(lambda coupon: coupon.partner_id.id == partner.id)

        self.assertTrue(loyalty_card)
        self.assertFalse(loyalty_card.points)

    def test_points_awarded(self):
        """
        Money points are earned on what is paid for the products of the rule: a discount of
        another program on them lowers the points, a gift card or eWallet payment doesn't.
        """
        food = self.env['product.category'].create({'name': 'Food'})
        self.product_a.write({'list_price': 100, 'taxes_id': False, 'categ_id': food.id, 'available_in_pos': True})
        self.product_b.write({'list_price': 50, 'taxes_id': False})
        programs = self.create_programs([
            ('Loyalty P', 'loyalty'),
            ('Loyalty Food', 'loyalty'),
            ('Gift Card', 'gift_card'),
            ('eWallet', 'ewallet'),
        ])
        code_discount = self.code_promo_program.reward_ids
        food_discount = self.env['loyalty.reward'].create({
            'program_id': self.code_promo_program.id,
            'discount': 10,
            'discount_applicability': 'specific',
            'discount_product_category_id': food.id,
        })
        food_discount.discount_line_product_id.write({'categ_id': food.id, 'available_in_pos': True})
        programs['Loyalty Food'].rule_ids.product_category_id = food

        partner = self.env['res.partner'].create({'name': 'AAAA'})
        loyalty_card, food_card, ewallet_card = self.env['loyalty.card'].create([
            {'program_id': programs[name].id, 'partner_id': partner.id}
            for name in ('Loyalty P', 'Loyalty Food', 'eWallet')
        ])
        ewallet_card._adjust_points({ewallet_card: 10}, description="Initial balance")
        gift_card = self.env['loyalty.card'].create({'program_id': programs['Gift Card'].id})
        gift_card._adjust_points({gift_card: 50}, description="Initial balance")

        def reward_line(reward, amount, **kwargs):
            return self._ui_line(
                reward.discount_line_product_id, 1, amount,
                is_reward_line=True, reward_id=reward.id, **kwargs,
            )

        for name, lines, points, food_points in [
            ("global discount", [
                self._ui_line(self.product_a, 1),
                reward_line(self.auto_promo_program_next.reward_ids, -10),
            ], 90, 100),
            ("code discount", [
                self._ui_line(self.product_a, 1),
                self._ui_line(self.product_b, 1),
                reward_line(code_discount, -15),
            ], 135, 100),
            ("code discount on food", [
                self._ui_line(self.product_a, 1),
                self._ui_line(self.product_b, 1),
                reward_line(food_discount, -10),
            ], 140, 90),
            ("gift card", [
                self._ui_line(self.product_a, 1),
                reward_line(programs['Gift Card'].reward_ids, -50, card_id=gift_card.id),
            ], 100, 100),
            ("eWallet", [
                self._ui_line(self.product_a, 1),
                reward_line(programs['eWallet'].reward_ids, -10, card_id=ewallet_card.id),
            ], 100, 100),
        ]:
            with self.subTest(name):
                points_before, food_points_before = loyalty_card.points, food_card.points
                self._sync_paid_order(lines, partner=partner, applied_codes=['promocode'])
                self.assertEqual(loyalty_card.points - points_before, points)
                self.assertEqual(food_card.points - food_points_before, food_points)

    def test_archived_reward_products(self):
        """
        Check that a loyalty_reward with no active reward product is not loaded.
        In the case where the reward is based on reward_product_tag_id we also check
        the case where at least one reward is  active.
        """
        free_product_tag = self.env['product.tag'].create({'name': 'Free Product'})
        self.product_b.write({'product_tag_ids': [(4, free_product_tag.id)]})
        product_c = self.env['product.product'].create(
            {
                'name': 'Free Product C',
                'list_price': 1,
                'available_in_pos': True,
                'taxes_id': False,
                'product_tag_ids': [(4, free_product_tag.id)],
            }
        )

        LoyaltyProgram = self.env['loyalty.program']
        loyalty_program = LoyaltyProgram.create(LoyaltyProgram._get_template_values()['loyalty'])
        loyalty_program_tag = LoyaltyProgram.create(LoyaltyProgram._get_template_values()['loyalty'])

        loyalty_program.reward_ids.write({
            'reward_type': 'product',
            'required_points': 1,
            'reward_product_id': self.product_b,
        })

        loyalty_program_tag.reward_ids.write({
            'reward_type': 'product',
            'required_points': 1,
            'reward_product_tag_id': free_product_tag.id,
        })

        self.product_b.product_tmpl_id.active = False
        product_c.product_tmpl_id.active = False

        session = self.main_pos_config.current_session_id
        rewards = loyalty_program.reward_ids | loyalty_program_tag.reward_ids

        def loaded_rewards():
            data = session.load_data({
                'models': ['pos.config', 'loyalty.program', 'loyalty.reward'],
                'only_records': True,
            })
            return {reward['id']: reward for reward in data['loyalty.reward'] if reward['id'] in rewards.ids}

        self.assertFalse(loaded_rewards())

        product_c.product_tmpl_id.active = True
        loaded = loaded_rewards()
        self.assertEqual(sorted(loaded), sorted(loyalty_program_tag.reward_ids.ids))
        for reward in loaded.values():
            self.assertEqual(reward['reward_product_ids'], product_c.ids)

    def test_change_reward_value_with_language(self):
        """
        Verify that the displayed language is not en_US.
        When a user has another language than en_US set,
        he shouldn't have the en_US message displayed but the message of the active language.
        For this test, we shouldn't have the description displayed for selecting the reward in en_US but in en_GB.
        Description in en_US (unexpected): 'A en_US name which should not be displayed'
        Description in en_GB (expected): '$ 2 on your order'
        """

        self.env['loyalty.program'].search([]).write({'active': False})
        self.env['res.lang']._activate_lang('en_GB')
        env_gb = self.env(context={'lang': 'en_GB'})
        self.pos_user.write({'lang': 'en_GB'})

        loyalty_program = env_gb['loyalty.program'].create({
            'name': 'Loyalty Program',
            'program_type': 'loyalty',
            'applies_on': 'both',
            'trigger': 'auto',
            'rule_ids': [(0, 0, {
                'reward_point_amount': 1,
                'reward_point_mode': 'money',
                'minimum_qty': 0,
            })],
            'reward_ids': [(0, 0, {
                'reward_type': 'discount',
                'discount': 2,
                'discount_mode': 'per_order',
                'discount_applicability': 'order',
                'required_points': 1,
            })],
        })

        loyalty_program.reward_ids.update_field_translations('description', {'en_US': 'A en_US name which should not be displayed'})

        self.main_pos_config.open_ui()
        self.start_tour(
            "/pos/ui/%d" % self.main_pos_config.id,
            "ChangeRewardValueWithLanguage",
            login="pos_user",
        )

    def test_customer_loyalty_points_sent_back(self):
        """The sync response carries the customer's card with the points the order earned,
        so the PoS shows the new balance."""
        loyalty_program = self.create_programs([('Loyalty P', 'loyalty')])['Loyalty P']
        john_doe = self.env['res.partner'].create({'name': 'John Doe'})
        card = self.env['loyalty.card'].create({
            'partner_id': john_doe.id,
            'program_id': loyalty_program.id,
        })
        self.product_a.taxes_id = False

        order = self._sync_paid_order([self._ui_line(self.product_a, 1, 100)], partner=john_doe)

        sent_cards = order.read_pos_data([], self.main_pos_config)['loyalty.card']
        self.assertIn({'id': card.id, 'points': 100}, [
            {'id': data['id'], 'points': data['points']} for data in sent_cards
        ])

    def test_gift_card_program_create_with_invoice(self):
        """An invoiced gift card sale creates its gift card."""
        gift_card_program = self.create_programs([('arbitrary_name', 'gift_card')])['arbitrary_name']
        partner = self.env['res.partner'].create({'name': 'A Test Partner'})

        order = self._sync_paid_order([
            self._ui_line(
                self.env.ref('loyalty.gift_card_product_50'), 1, 50,
                gift_card_vals={'program_id': gift_card_program.id},
            ),
        ], partner=partner, to_invoice=True)

        self.assertTrue(order.account_move)
        self.assertEqual(len(gift_card_program.coupon_ids), 1)

    def test_loyalty_program_with_next_order_coupon_free_product(self):
        """The earning order creates the coupon, the next one empties it."""
        self.env['loyalty.program'].search([]).write({'active': False})

        free_product = self.env['product.product'].create({
            'name': 'Free Product',
            'is_storable': True,
            'list_price': 1,
            'available_in_pos': True,
            'taxes_id': False,
        })
        product_test = self.env['product.product'].create({
            'name': 'Product Test',
            'is_storable': True,
            'list_price': 50,
            'available_in_pos': True,
            'taxes_id': False,
        })

        loyalty_program = self.env['loyalty.program'].create({
            'name': 'Next Order Coupon Program',
            'program_type': 'next_order_coupons',
            'applies_on': 'future',
            'trigger': 'auto',
            'portal_visible': True,
            'rule_ids': [Command.create({
                'reward_point_mode': 'unit',
                'minimum_amount': 100,
                'minimum_qty': 0,
            })],
            'reward_ids': [Command.create({
                'reward_type': 'product',
                'reward_product_id': free_product.id,
                'reward_product_qty': 1,
                'required_points': 1,
            })],
        })

        partner = self.env['res.partner'].create({'name': 'AAA Partner'})
        self.main_pos_config.open_ui()

        # 150 is over the 100 minimum, and one point is issued per unit.
        self._sync_paid_order([self._ui_line(product_test, 3)], partner=partner)

        coupon = loyalty_program.coupon_ids
        self.assertEqual(len(coupon), 1, "Coupon not generated")
        self.assertEqual(coupon.points, 3, "Coupon not generated with correct points")

        # The next order claims the three free products the coupon is worth.
        self._sync_paid_order([
            self._ui_line(product_test, 1),
            self._ui_line(
                free_product, 3, price_unit=0,
                is_reward_line=True, reward_id=loyalty_program.reward_ids.id, card_id=coupon.id,
            ),
        ], partner=partner)

        self.assertEqual(coupon.points, 0, "Coupon not used")

    def test_next_order_coupon_program_expiration_date(self):
        self.env['loyalty.program'].search([]).write({'active': False})

        loyalty_program = self.env['loyalty.program'].create({
            'name': 'Next Order Coupon Program',
            'program_type': 'next_order_coupons',
            'applies_on': 'future',
            'trigger': 'auto',
            'portal_visible': True,
            'date_to': date.today() + timedelta(days=2),
            'rule_ids': [(0, 0, {
                'minimum_amount': 10,
                'minimum_qty': 0
            })],
            'reward_ids': [(0, 0, {
                'reward_type': 'discount',
                'discount': 10,
                'discount_mode': 'percent',
                'discount_applicability': 'order',
            })],
        })

        self._sync_paid_order([self._ui_line(self.desk_organizer.product_variant_id, 3)])

        coupon = loyalty_program.coupon_ids
        self.assertEqual(len(coupon), 1, "Coupon not generated")
        self.assertEqual(coupon.expiration_date, date.today() + timedelta(days=2), "Coupon not generated with correct expiration date")

    def test_ewallet_loyalty_history(self):
        """
        This will test that all transactions made on an ewallet are registered in the loyalty history
        """
        ewallet_program = self.create_programs([('arbitrary_name', 'ewallet')])['arbitrary_name']
        partner_aaa = self.env['res.partner'].create({'name': 'AAAAAAA'})
        self._sync_paid_order([
            self._ui_line(
                self.env.ref('loyalty.ewallet_product_50'), 1, 50,
                gift_card_vals={'program_id': ewallet_program.id},
            ),
        ], partner=partner_aaa)
        ewallet_aaa = self.env['loyalty.card'].search([('partner_id', '=', partner_aaa.id), ('program_id', '=', ewallet_program.id)])
        reward = ewallet_program.reward_ids
        self._sync_paid_order([
            self._ui_line(self.whiteboard_pen.product_variant_id, 2, 6),
            self._ui_line(
                reward.discount_line_product_id, 1, -12,
                is_reward_line=True, reward_id=reward.id, card_id=ewallet_aaa.id,
            ),
        ], partner=partner_aaa)

        loyalty_history = self.env['loyalty.history'].search([('card_id','=',ewallet_aaa.id)])
        self.assertEqual(loyalty_history.mapped("issued"), [0.0, 50.0])
        self.assertEqual(loyalty_history.mapped("used"), [12.0, 0.0])

        config_data = self.env['pos.config']._load_pos_data_read(
            self.main_pos_config, self.main_pos_config,
        )[0]
        special_products = (self.env.ref('loyalty.ewallet_product_50') | self.env.ref('loyalty.gift_card_product_50')).product_tmpl_id
        self.assertLessEqual(set(special_products.ids), set(config_data['_pos_special_display_products_ids']))

    def test_not_create_loyalty_card_expired_program(self):
        partner = self.env['res.partner'].create({'name': 'Test Partner'})

        LoyaltyProgram = self.env['loyalty.program']
        loyalty_program = LoyaltyProgram.create(LoyaltyProgram._get_template_values()['loyalty'])
        loyalty_program.write({
            'date_from': date.today() - timedelta(days=10),
            'date_to': date.today() - timedelta(days=5),
        })

        self.assertNotIn(loyalty_program, self.main_pos_config._get_program_ids())
        self._sync_paid_order([self._ui_line(self.desk_organizer.product_variant_id, 3)], partner=partner)
        self.assertEqual(loyalty_program.coupon_count, 0)

    def test_not_create_loyalty_card_max_usage_program(self):
        partner, partner_2 = self.env['res.partner'].create([{'name': 'Test Partner'}, {'name': 'Test Partner 2'}])

        loyalty_program = self.env['loyalty.program'].create({
            'name': 'Loyalty Program',
            'program_type': 'loyalty',
            'trigger': 'auto',
            'applies_on': 'both',
            'rule_ids': [(0, 0, {
                'reward_point_amount': 1,
                'reward_point_mode': 'money',
                'minimum_qty': 1,
                'mode': 'auto',
            })],
            'reward_ids': [(0, 0, {
                'reward_type': 'product',
                'reward_product_id': self.whiteboard_pen.product_variant_id.id,
                'reward_product_qty': 1,
                'required_points': 5,
            })],
            'limit_usage': True,
            'max_usage': 1,
        })
        desk_organizer = self.desk_organizer.product_variant_id

        self._sync_paid_order([
            self._ui_line(desk_organizer, 3),
            self._ui_line(
                self.whiteboard_pen.product_variant_id, 1, price_unit=0,
                is_reward_line=True, reward_id=loyalty_program.reward_ids.id,
            ),
        ], partner=partner)

        self.assertEqual(loyalty_program.coupon_count, 1)
        self.assertEqual(loyalty_program.total_order_count, 1)
        self.assertNotIn(loyalty_program, self.main_pos_config._get_program_ids())

        self._sync_paid_order([self._ui_line(desk_organizer, 3)], partner=partner_2)

        self.assertEqual(loyalty_program.coupon_count, 1)
        self.assertEqual(loyalty_program.total_order_count, 1)

    def test_physical_gift_card_invoiced(self):
        """
        Test that the manual gift card sold has been generated with correct code and partner id"""
        partner = self.env['res.partner'].create({'name': 'AABBCC Test Partner'})
        gift_card_program = self.create_programs([('arbitrary_name', 'gift_card')])['arbitrary_name']

        self._sync_paid_order([
            self._ui_line(
                self.env.ref('loyalty.gift_card_product_50'), 1, 125,
                gift_card_vals={'program_id': gift_card_program.id, 'code': 'test-card-1234'},
            ),
        ], partner=partner, to_invoice=True)

        self.assertEqual(len(gift_card_program.coupon_ids), 1, "Gift card not generated")
        self.assertEqual(gift_card_program.coupon_ids[0].code, "test-card-1234", "Gift card code not correct")
        self.assertEqual(gift_card_program.coupon_ids[0].partner_id, partner, "Gift card partner id not correct")

    def test_refund_does_not_decrease_points(self):
        """
        Refunding a product bought while spending points fully undoes the sale on the card:
        Here the card starts at 100, the sale earns 30 and spends 100 (-> 30), and the full
        refund restores it to 100.
        """
        loyalty_program = self.env['loyalty.program'].create({
            'name': 'Loyalty Program Test',
            'program_type': 'loyalty',
            'trigger': 'auto',
            'applies_on': 'both',
            'rule_ids': [Command.create({
                'reward_point_mode': 'money',
                'reward_point_amount': 0.1,
                'minimum_amount': 1,
            })],
            'reward_ids': [Command.create({
                'reward_type': 'discount',
                'required_points': 100,
                'discount': 1,
                'discount_mode': 'per_point',
            })],
        })
        product_refund = self.env["product.product"].create({
            "name": "Refund Product",
            "list_price": 300,
            "taxes_id": False,
        })
        partner_refunding = self.env['res.partner'].create({'name': 'Refunding Guy'})
        card = self.env['loyalty.card'].create({
            'partner_id': partner_refunding.id,
            'program_id': loyalty_program.id,
        })
        card._adjust_points({card: 100}, description="Initial balance")
        discount_product = loyalty_program.reward_ids.discount_line_product_id

        order = self._sync_paid_order([
            self._ui_line(product_refund, 1),
            self._ui_line(
                discount_product, 1, -100,
                is_reward_line=True, reward_id=loyalty_program.reward_ids.id,
            ),
        ], partner=partner_refunding)
        self.assertEqual(card.points, 30)

        # The PoS refunds the reward line as a plain line.
        product_line, reward_line = order.lines.sorted('is_reward_line')
        self._sync_paid_order([
            self._ui_line(product_refund, -1, refunded_orderline_id=product_line.id),
            self._ui_line(discount_product, -1, -100, refunded_orderline_id=reward_line.id),
        ], partner=partner_refunding, is_refund=True)
        self.assertEqual(card.points, 100)

    def test_max_usage_partner_with_point(self):
        """This test make sure that when the max usage limit is reached,
        partners that already have points in the loyalty program cannot claim rewards anymore."""

        self.env['loyalty.program'].search([]).write({'active': False})
        test_partner = self.env['res.partner'].create({'name': 'AAA Partner'})
        self.env['res.partner'].create({'name': 'AAA Partner 2'})

        loyalty_program = self.env['loyalty.program'].create({
            'name': 'Loyalty Program',
            'program_type': 'loyalty',
            'trigger': 'auto',
            'applies_on': 'both',
            'rule_ids': [(0, 0, {
                'reward_point_amount': 1,
                'reward_point_mode': 'money',
                'minimum_amount': 1,
            })],
            'reward_ids': [(0, 0, {
                'reward_type': 'discount',
                'discount': 100,
                'discount_mode': 'percent',
                'discount_applicability': 'order',
                'required_points': 1,
            })],
            'limit_usage': True,
            'max_usage': 1,
        })

        loyalty_card = self.env['loyalty.card'].create({
            'program_id': loyalty_program.id,
            'partner_id': test_partner.id,
        })
        loyalty_card._adjust_points({loyalty_card: 100}, description="Initial balance")

        self.main_pos_config.with_user(self.pos_user).open_ui()
        self.start_tour(
            "/pos/web?config_id=%d" % self.main_pos_config.id,
            "test_max_usage_partner_with_point",
            login="pos_user",
        )

    def test_physical_gift_card(self):
        self.env['loyalty.program'].search([]).write({'active': False})
        gift_card_program = self.create_programs([('arbitrary_name', 'gift_card')])['arbitrary_name']
        example_order_1, example_order_2, example_order_3 = self.env['pos.order'].create([{
            'name': 'Gift Card Sold',
            'amount_paid': 60.0,
            'amount_total': 60.0,
            'amount_tax': 0.0,
            'amount_return': 0.0,
            'session_id': self.main_pos_config.current_session_id.id,
            'state': 'paid',
        } for _ in range(3)])
        gift_card_valid = self.env['loyalty.card'].create({
            'program_id': gift_card_program.id,
            'source_pos_order_id': example_order_1.id,
            'code': 'gift_card_valid',
            'history_ids': [(0, 0, {
                'order_model': 'pos.order',
                'order_id': example_order_1.id,
                'description': 'sold',
                'used': 0,
                'issued': 60.0,
            })]
        })
        gift_card_partner = self.env['loyalty.card'].create({
            'program_id': gift_card_program.id,
            'source_pos_order_id': example_order_2.id,
            'code': 'gift_card_partner',
            'partner_id': self.env['res.partner'].create({'name': 'Test Partner'}).id,
            'history_ids': [(0, 0, {
                'order_model': 'pos.order',
                'order_id': example_order_2.id,
                'description': 'sold',
                'used': 0,
                'issued': 60.0,
            })]
        })
        with freeze_time(date.today() - timedelta(days=2)):
            gift_card_expired = self.env['loyalty.card'].create({
                'program_id': gift_card_program.id,
                'code': 'gift_card_expired',
                'expiration_date': date.today(),
            })
            gift_card_expired._adjust_points({gift_card_expired: 60.0}, description="Initial balance")
        gift_card_sold = self.env['loyalty.card'].create({
            'program_id': gift_card_program.id,
            'source_pos_order_id': example_order_3.id,
            'code': 'gift_card_sold',
            'history_ids': [(0, 0, {
                'order_model': 'pos.order',
                'order_id': example_order_3.id,
                'description': 'sold',
                'used': 0,
                'issued': 60.0,
            })]
        })
        gift_card_generated_but_not_sold = self.env['loyalty.card'].create({
            'program_id': gift_card_program.id,
            'code': 'gift_card_generated_but_not_sold',
        })
        gift_card_generated_but_not_sold._adjust_points({gift_card_generated_but_not_sold: 60.0}, description="Initial balance")

        def status(code):
            return self.env['loyalty.card'].get_card_status(code, self.main_pos_config.id)['status']

        self.assertEqual(
            [status(code) for code in (
                'gift_card_partner', 'gift_card_expired', 'gift_card_sold',
                'gift_card_generated_but_not_sold', 'unknown_code',
            )],
            [False, False, False, True, True],
        )
        self.assertEqual(
            [
                self.env['loyalty.card'].get_card_data(code, self.main_pos_config.id)['loyalty.card'][0]['_has_source_order']
                for code in ('gift_card_valid', 'gift_card_generated_but_not_sold')
            ],
            [True, False],
        )

        gift_card_product = self.env.ref('loyalty.gift_card_product_50')
        self._sync_paid_order([self._ui_line(gift_card_product, 1, 60, gift_card_vals={
            'program_id': gift_card_program.id,
            'code': 'gift_card_generated_but_not_sold',
        })])
        self.assertEqual(gift_card_generated_but_not_sold.points, 60)
        pen = self.whiteboard_pen.product_variant_id
        reward = gift_card_program.reward_ids
        for card, pens in (
            (gift_card_valid, 1),
            (gift_card_partner, 1),
            (gift_card_sold, 2),
            (gift_card_generated_but_not_sold, 4),
        ):
            self._sync_paid_order([
                self._ui_line(pen, pens, 3.2),
                self._ui_line(
                    reward.discount_line_product_id, 1, round(-3.2 * pens, 2),
                    is_reward_line=True, reward_id=reward.id, card_id=card.id,
                ),
            ])
        self.assertEqual(gift_card_valid.points, 56.80)
        self.assertEqual(gift_card_sold.points, 53.60)
        self.assertEqual(gift_card_partner.points, 56.80)
        self.assertEqual(gift_card_generated_but_not_sold.points, 47.20)
        self.assertEqual(gift_card_expired.points, 60.0)

        pos_man = self.env['res.partner'].search([('name', '=', 'A powerful PoS man!')])
        order = self._sync_paid_order([self._ui_line(gift_card_product, 1, 999, gift_card_vals={
            'program_id': gift_card_program.id,
        })], partner=pos_man)
        created_gift_card = gift_card_program.coupon_ids.filtered(lambda card: card.source_pos_order_id == order)
        self.assertEqual(created_gift_card.points, 999.00)
        self.assertEqual(created_gift_card.partner_id, pos_man)

    def test_min_qty_points_awarded(self):
        aa_partner = self.env['res.partner'].create({'name': 'AA Partner'})
        program = self.env['loyalty.program'].create({
            'name': 'Loyalty Program',
            'program_type': 'loyalty',
            'trigger': 'auto',
            'applies_on': 'both',
            'rule_ids': [(0, 0, {
                'reward_point_amount': 10,
                'reward_point_mode': 'money',
                'minimum_qty': 5,
            })],
            'reward_ids': [(0, 0, {
                'reward_type': 'product',
                'reward_product_id': self.whiteboard_pen.product_variant_id.id,
                'reward_product_qty': 1,
                'required_points': 5,
            })],
        })

        loyalty_card = self.env['loyalty.card'].create({
            'program_id': program.id,
            'partner_id': aa_partner.id,
        })
        loyalty_card._adjust_points({loyalty_card: 100}, description="Initial balance")
        pen = self.whiteboard_pen.product_variant_id

        # 1 pen is below the minimum of 5: nothing earned, the 2 free pens cost 10 points.
        self._sync_paid_order([
            self._ui_line(pen, 1),
            self._ui_line(pen, 2, price_unit=0, is_reward_line=True, reward_id=program.reward_ids.id),
        ], partner=aa_partner)
        self.assertEqual(loyalty_card.points, 90)

    def test_loyalty_is_not_processed_for_draft_order(self):
        """Test that loyalty is not processed for draft orders"""
        loyalty_program = self.create_programs([('Loyalty P', 'loyalty')])['Loyalty P']
        partner = self.env['res.partner'].create({'name': 'AAAA'})
        loyalty_card = self.env['loyalty.card'].create({
            'program_id': loyalty_program.id,
            'partner_id': partner.id,
        })
        loyalty_card._adjust_points({loyalty_card: 50}, description="Initial balance")
        pen = self.whiteboard_pen.product_variant_id
        PosOrder = self.registry['pos.order']

        with patch.object(PosOrder, '_process_loyalty', autospec=True, side_effect=PosOrder._process_loyalty) as process_loyalty:
            self._sync_paid_order([self._ui_line(pen, 1, 100)], partner=partner, state='draft')
            self.assertEqual(loyalty_card.points, 50)
            self.assertEqual(process_loyalty.call_count, 0)

            paid_order = self._sync_paid_order([self._ui_line(pen, 1, 100)], partner=partner)
            self.assertEqual(loyalty_card.points, 150)
            self.assertEqual(process_loyalty.call_count, 1)
        self.assertEqual(loyalty_card.history_ids.filtered('order_id').mapped('order_id'), paid_order.ids)

    def test_multiple_physical_gift_card_sale(self):
        """
        Test that the manual gift card sold has been correctly generated.
        """
        gift_card_program = self.create_programs([('arbitrary_name', 'gift_card')])['arbitrary_name']
        gift_card_product = self.env.ref('loyalty.gift_card_product_50')

        self._sync_paid_order([
            self._ui_line(
                gift_card_product, 1, 125,
                gift_card_vals={'program_id': gift_card_program.id, 'code': 'test-card-0000'},
            ),
            self._ui_line(
                gift_card_product, 1, 100,
                gift_card_vals={'program_id': gift_card_program.id, 'code': 'test-card-0001'},
            ),
        ])
        self.assertEqual(
            {card.code: card.points for card in gift_card_program.coupon_ids},
            {'test-card-0000': 125, 'test-card-0001': 100},
        )

    def test_discount_count_sale_report(self):
        """ This test make sure that discount from loyalty rewards are correctly counted in the sales report """
        program = self.env['loyalty.program'].create({
            'name': 'Auto Promo Program - Cheapest Product',
            'program_type': 'promotion',
            'trigger': 'auto',
            'rule_ids': [(0, 0, {})],
            'reward_ids': [(0, 0, {
                'reward_type': 'discount',
                'discount': 50,
                'discount_mode': 'percent',
                'discount_applicability': 'order',
            })]
        })
        reward = program.reward_ids
        product = self.env["product.product"].create({
            "name": "Test Product 1",
            "list_price": 100,
            "taxes_id": [Command.create({'name': 'Tax 15%', 'amount_type': 'percent', 'amount': 15.0})],
        })

        # A 10% line discount, then the 50% reward on the remaining 90, tax included 103.5.
        self._sync_paid_order([
            self._ui_line(product, 1, discount=10, price_subtotal=90, price_subtotal_incl=103.5),
            self._ui_line(
                reward.discount_line_product_id, 1, -45,
                price_subtotal_incl=-51.75, tax_ids=[Command.set(product.taxes_id.ids)],
                is_reward_line=True, reward_id=reward.id,
            ),
        ])
        session = self.main_pos_config.current_session_id
        session.close_session_from_ui()
        report = self.env['report.point_of_sale.report_saledetails'].get_sale_details(session_ids=[session.id])
        self.assertEqual(report['discount_number'], 2)
        self.assertEqual(report['discount_amount'], 63.25)

    def test_reward_line_tax_grouping_key(self):
        """
        This test make sure that taxes are correctly computed when using the "round_globally" rounding method and some specific prices that
        can result in rounding issues.
        """
        self.company.tax_calculation_rounding_method = 'round_globally'
        self.env['loyalty.program'].search([]).write({'pos_ok': False})
        program = self.create_programs([('Promo', 'promotion')])['Promo']
        product = self.env['product.product'].create({
            'name': 'Test Product 1',
            'is_storable': True,
            'list_price': 76.01,
            'available_in_pos': True,
            'taxes_id': [Command.create({'name': 'Test Tax 1', 'amount_type': 'percent', 'amount': 21.0})],
        })
        session = self.main_pos_config.current_session_id
        self._sync_paid_order(
            [
                self._ui_line(product, 1),
                self._ui_line(
                    program.reward_ids.discount_line_product_id, 1, -7.601,
                    price_subtotal=-7.6, price_subtotal_incl=-9.2, tax_ids=[Command.set(product.taxes_id.ids)],
                    is_reward_line=True, reward_id=program.reward_ids.id,
                ),
            ],
            amount_tax=14.37,
            amount_total=82.78,
            amount_paid=82.78,
            payment_ids=[Command.create({
                'amount': 82.78,
                'payment_method_id': session.payment_method_ids.filtered(lambda pm: pm.type == 'cash')[:1].id,
            })],
        )

        self.assertEqual(session.close_session_from_ui(), {'status': True})
        self.assertEqual(session.state, 'closed')

    def test_loyalty_mirror(self):
        """Golden comparison of the mirrored loyalty computations, on orders of one session:
        - the rule computations (loyalty_rule.js / loyalty_rule.py) on a plain sale order.
          Refund and topup orders are out of scope on purpose: the two sides diverge by
          design there (the frontend never scores them);
        - the points_cost of a claimed reward (loyalty_reward.js getRewardLines /
          loyalty_reward.py _get_pos_points_cost);
        - the points a refund reverses for each program (loyalty_program.js
          _getRefundReversalPoints / pos_order.py _get_refund_reversal_points)."""
        self.env['loyalty.program'].search([]).write({'active': False})

        mirror_tax = self.env['account.tax'].create({
            'name': 'Mirror Tax 15%',
            'amount': 15,
            'amount_type': 'percent',
            'type_tax_use': 'sale',
        })
        mirror_product_a, mirror_product_b, cost_product, overspend_product, refund_product = self.env['product.template'].create([
            {'name': 'Mirror Product A', 'available_in_pos': True, 'list_price': 100.0},
            {'name': 'Mirror Product B', 'available_in_pos': True, 'list_price': 50.0, 'taxes_id': [Command.set(mirror_tax.ids)]},
            {'name': 'Mirror Cost Product', 'available_in_pos': True, 'list_price': 50.0},
            {'name': 'Mirror Overspend Product', 'available_in_pos': True, 'list_price': 10.0, 'taxes_id': [Command.set([])]},
            {'name': 'Mirror Refund Product', 'available_in_pos': True, 'list_price': 100.0},
        ])

        self.env['loyalty.program'].create([{
            # Auto loyalty: money rule over any product (counts other programs'
            # reward lines) + unit rule restricted to a product domain.
            'name': 'Mirror Auto Program',
            'program_type': 'loyalty',
            'trigger': 'auto',
            'applies_on': 'both',
            'rule_ids': [
                Command.create({
                    'reward_point_mode': 'money',
                    'reward_point_amount': 1,
                    'minimum_amount': 200,
                }),
                Command.create({
                    'product_ids': mirror_product_a.product_variant_id.ids,
                    'reward_point_mode': 'unit',
                    'reward_point_amount': 5,
                    'minimum_qty': 2,
                }),
            ],
            'reward_ids': [Command.create({
                'reward_type': 'product',
                'reward_product_id': mirror_product_a.product_variant_id.id,
                'reward_product_qty': 1,
                'required_points': 1000,  # never claimed in the tour
            })],
        }, {
            # Code-activated promotion: order-mode points, min amount tax included.
            'name': 'Mirror Code Program',
            'program_type': 'promotion',
            'trigger': 'with_code',
            'applies_on': 'current',
            'rule_ids': [Command.create({
                'mode': 'with_code',
                'code': 'MIRROR10',
                'reward_point_mode': 'order',
                'reward_point_amount': 7,
                'minimum_amount': 60,
                'minimum_amount_tax_mode': 'incl',
            })],
            'reward_ids': [Command.create({
                'reward_type': 'discount',
                'discount': 10,
                'discount_mode': 'percent',
                'discount_applicability': 'order',
                'required_points': 1000,  # never claimed in the tour
            })],
        }, {
            # Code-activated promotion whose code is never entered: never fulfilled.
            'name': 'Mirror Unused Code Program',
            'program_type': 'promotion',
            'trigger': 'with_code',
            'applies_on': 'current',
            'rule_ids': [Command.create({
                'mode': 'with_code',
                'code': 'NEVERUSED',
            })],
            'reward_ids': [Command.create({
                'reward_type': 'discount',
                'discount': 10,
                'discount_mode': 'percent',
                'discount_applicability': 'order',
            })],
        }, {
            # Auto promotion whose reward is actually applied: its discount line must
            # be counted in the money rule of the auto loyalty program. Its rule is kept
            # to the products of that order, so it stays out of the other orders.
            'name': 'Mirror Discount Program',
            'program_type': 'promotion',
            'trigger': 'auto',
            'applies_on': 'current',
            'rule_ids': [Command.create({
                'reward_point_mode': 'money',
                'reward_point_amount': 1,
                'product_ids': (mirror_product_a | mirror_product_b).product_variant_id.ids,
            })],
            'reward_ids': [Command.create({
                'reward_type': 'discount',
                'discount': 10,
                'discount_mode': 'percent',
                'discount_applicability': 'order',
                'required_points': 1,
            })],
        }, {
            # A promotion (applies_on 'current') is non-nominative, so its single discount
            # reward auto-applies without a customer (nominative programs are excluded from
            # the auto-applied set, see pos_order.js appliedPrograms). unit-mode earning keeps
            # the point total independent of the discount, so the per-point cost is
            # deterministic (no earn/discount feedback loop).
            'name': 'Mirror Cost Program',
            'program_type': 'promotion',
            'trigger': 'auto',
            'applies_on': 'current',
            'rule_ids': [Command.create({
                'reward_point_mode': 'unit',
                'reward_point_amount': 10,
                'minimum_qty': 1,
                'product_ids': cost_product.product_variant_id.ids,
            })],
            'reward_ids': [Command.create({
                'reward_type': 'discount',
                'discount': 1,
                'discount_mode': 'per_point',
                'discount_applicability': 'order',
                'required_points': 10,
            })],
        }, {
            'name': 'Mirror Overspend Program',
            'program_type': 'promotion',
            'trigger': 'auto',
            'applies_on': 'current',
            'rule_ids': [Command.create({
                'reward_point_mode': 'unit',
                'reward_point_amount': 100,
                'minimum_qty': 1,
                'product_ids': overspend_product.product_variant_id.ids,
            })],
            'reward_ids': [Command.create({
                'reward_type': 'discount',
                'discount': 1,
                'discount_mode': 'per_point',
                'discount_applicability': 'order',
                'required_points': 10,
            })],
        }, {
            # Earns points on the sale; its reward is never claimed (required_points too high),
            # so the sale is a plain earning order and the refund reverses the earned points.
            'name': 'Mirror Refund Program',
            'program_type': 'loyalty',
            'trigger': 'auto',
            'applies_on': 'both',
            'rule_ids': [Command.create({
                'reward_point_mode': 'money',
                'reward_point_amount': 1,
            })],
            'reward_ids': [Command.create({
                'reward_type': 'discount',
                'discount': 10,
                'discount_mode': 'percent',
                'discount_applicability': 'order',
                'required_points': 1000,  # never claimed in the tour
            })],
        }]).write({'pos_config_ids': [Command.link(self.main_pos_config.id)]})

        rules, costs, refunds = {}, [], {}

        def get_frontend_loyalty_mirror_data(order, frontend_data):
            for rule_id, frontend in frontend_data.items():
                rule = order.env['loyalty.rule'].browse(int(rule_id))
                rules[rule.id] = (frontend, {
                    'qualifying': sorted(rule._qualifying_lines(order).mapped('uuid')),
                    'fulfilled': rule._is_fulfilled(order),
                    'points': rule._get_pos_order_points(order),
                    'lines': {
                        line.uuid: [rule._in_domain(line), rule._counts_for_points(line)]
                        for line in order.lines
                    },
                })

        def get_frontend_loyalty_cost_mirror_data(order, frontend_costs):
            # `order` is the synced order; _process_loyalty has recomputed points_cost.
            costs.append((frontend_costs, {
                line.uuid: line.points_cost
                for line in order.lines if line.is_reward_line
            }))

        def get_frontend_loyalty_refund_mirror_data(refund, frontend_data):
            # _get_refund_reversal_points reads the origin order's loyalty.history, so it
            # is independent of the refund's own processing and safe to call again here.
            for program_id, frontend in frontend_data.items():
                program = refund.env['loyalty.program'].browse(int(program_id))
                refunds[program.id] = (frontend, refund._get_refund_reversal_points(program))

        PosOrder = self.env.registry['pos.order']
        with (
            patch.object(PosOrder, 'get_frontend_loyalty_mirror_data', get_frontend_loyalty_mirror_data, create=True),
            patch.object(PosOrder, 'get_frontend_loyalty_cost_mirror_data', get_frontend_loyalty_cost_mirror_data, create=True),
            patch.object(PosOrder, 'get_frontend_loyalty_refund_mirror_data', get_frontend_loyalty_refund_mirror_data, create=True),
        ):
            self.start_pos_tour("test_loyalty_mirror")

        self.assertTrue(rules, "The tour did not send the frontend loyalty data")
        for rule_id, (frontend, backend) in rules.items():
            rule_name = self.env['loyalty.rule'].browse(rule_id).program_id.name
            self.assertEqual(frontend['qualifying'], backend['qualifying'],
                             f"Qualifying lines mismatch for rule of '{rule_name}'")
            self.assertEqual(frontend['fulfilled'], backend['fulfilled'],
                             f"Fulfilled mismatch for rule of '{rule_name}'")
            self.assertEqual(frontend['points'], backend['points'],
                             f"Points mismatch for rule of '{rule_name}'")
            self.assertEqual(frontend['lines'], backend['lines'],
                             f"Per-line domain/counts mismatch for rule of '{rule_name}'")

        self.assertEqual(len(costs), 2, "The tour did not send the claimed reward costs of both orders")
        for frontend, backend in costs:
            self.assertTrue(frontend, "The tour did not send any claimed reward cost")
            self.assertEqual(
                {uuid: round(cost, 2) for uuid, cost in frontend.items()},
                {uuid: round(cost, 2) for uuid, cost in backend.items()},
                "Reward points_cost mismatch between frontend and backend",
            )
        # 100 points are earned but only a 10-point ($10) discount fits the order, so the
        # reward must cost the applied reduction, not every affordable point.
        self.assertEqual(
            [round(cost, 2) for cost in costs[1][1].values()],
            [10.0],
            "Capped per-point reward should cost the applied reduction, not the available points",
        )

        self.assertTrue(refunds, "The tour did not send the refund reversal data")
        for program_id, (frontend, backend) in refunds.items():
            program_name = self.env['loyalty.program'].browse(program_id).name
            for key in ('issued', 'used'):
                self.assertAlmostEqual(
                    frontend[key], backend[key], places=2,
                    msg=f"Refund reversal '{key}' mismatch for program '{program_name}'",
                )
