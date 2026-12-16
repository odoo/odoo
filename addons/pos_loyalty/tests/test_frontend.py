# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import date, timedelta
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

    def test_pos_loyalty_tour_basic(self):
        """PoS Loyalty Basic Tour"""
        ##
        # Tour Part 1
        # This part will generate coupons for `auto_promo_program_next`
        # that will be used in the second part of the tour.
        #
        self.start_pos_tour("PosLoyaltyTour1")

        # check coupon usage
        self.assertEqual(self.coupon1.points, 0, 'The coupon should have consumed its points.')
        self.assertEqual(self.coupon2.points, 4.5, 'The coupon was used but never validated.')
        # check pos_order_count in each program
        self.assertEqual(self.auto_promo_program_current.pos_order_count, 3)
        self.assertEqual(self.auto_promo_program_next.pos_order_count, 0)
        self.assertEqual(self.code_promo_program.pos_order_count, 1)
        self.assertEqual(self.coupon_program.pos_order_count, 1)
        # check number of generated coupons
        self.assertEqual(len(self.auto_promo_program_next.coupon_ids), 5)
        # check number of orders in the session
        pos_session = self.main_pos_config.current_session_id
        self.assertEqual(
            len(pos_session.order_ids), 5, msg="5 orders were made in tour part1."
        )

        ##
        # Tour Part 2
        # The coupons generated in the first part will be used in this tour.
        #

        # Manually set the code for some `auto_promo_program_next` coupons
        # to be able to use them in defining the part2 tour.
        (
            promo_coupon1,
            promo_coupon2,
            promo_coupon3,
            promo_coupon4,
            *_,
        ) = self.auto_promo_program_next.coupon_ids
        promo_coupon1.write({"code": "123456"})
        promo_coupon2.write({"code": "345678"})
        promo_coupon3.write({"code": "567890"})
        promo_coupon4.write({"code": "098765"})

        self.coupon2._adjust_points({self.coupon2: 6 - self.coupon2.points}, description="test setup")
        self.coupon3._adjust_points({self.coupon3: 3 - self.coupon3.points}, description="test setup")

        # use here the generated coupon
        self.start_pos_tour("PosLoyaltyTour2")
        # check pos_order_count in each program
        self.assertEqual(self.auto_promo_program_current.pos_order_count, 6)
        self.assertEqual(self.auto_promo_program_next.pos_order_count, 2)
        self.assertEqual(self.code_promo_program.pos_order_count, 2)
        self.assertEqual(self.coupon_program.pos_order_count, 3)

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

    def test_loyalty_free_product_loyalty_program(self):
        # In this program, each whiteboard pen gives 1 point.
        # 4 points can be used to get a free whiteboard pen.
        loyalty_program = self.env['loyalty.program'].create({
            'name': 'Buy 4 whiteboard_pen, Take 1 whiteboard_pen',
            'program_type': 'loyalty',
            'trigger': 'auto',
            'applies_on': 'both',
            'rule_ids': [(0, 0, {
                'product_ids': self.whiteboard_pen.product_variant_id.ids,
                'reward_point_mode': 'unit',
                'minimum_qty': 1,
            })],
            'reward_ids': [(0, 0, {
                'reward_type': 'product',
                'reward_product_id': self.whiteboard_pen.product_variant_id.id,
                'reward_product_qty': 1,
                'required_points': 4,
            })],
        })

        (self.promo_programs | self.coupon_program).write({'active': False})

        partner_aaa = self.env['res.partner'].create({'name': 'AAA Test Partner'})
        partner_bbb = self.env['res.partner'].create({'name': 'BBB Test Partner'})
        partner_ccc = self.env['res.partner'].create({'name': 'CCC Test Partner'})

        # Part 1
        self.start_pos_tour("PosLoyaltyLoyaltyProgram1")

        aaa_loyalty_card = loyalty_program.coupon_ids.filtered(lambda coupon: coupon.partner_id.id == partner_aaa.id)

        self.assertEqual(loyalty_program.pos_order_count, 1)
        self.assertAlmostEqual(aaa_loyalty_card.points, 4)
        # An order that both earns and redeems points may now split its redemption
        # across multiple linked rows (one per funding source), so compare sums per
        # order rather than assuming exactly one row per order.
        histories = aaa_loyalty_card.history_ids
        order_ids = sorted(set(histories.mapped("order_id")))
        issued_per_order = [
            sum(histories.filtered(lambda h: h.order_id == oid).mapped("issued"))
            for oid in order_ids
        ]
        used_per_order = [
            sum(histories.filtered(lambda h: h.order_id == oid).mapped("used"))
            for oid in order_ids
        ]
        self.assertEqual(issued_per_order, [2.0, 2.0, 4.0])
        self.assertEqual(used_per_order, [0.0, 4.0, 0.0])

        # Part 2
        self.start_pos_tour("PosLoyaltyLoyaltyProgram2")

        self.assertEqual(loyalty_program.pos_order_count, 2, msg='Only 2 orders should have reward lines.')
        self.assertAlmostEqual(aaa_loyalty_card.points, 1)

        bbb_loyalty_card = loyalty_program.coupon_ids.filtered(lambda coupon: coupon.partner_id.id == partner_bbb.id)
        ccc_loyalty_card = loyalty_program.coupon_ids.filtered(lambda coupon: coupon.partner_id.id == partner_ccc.id)

        self.assertAlmostEqual(bbb_loyalty_card.points, 3, msg='Reference: Order3_BBB')
        self.assertAlmostEqual(ccc_loyalty_card.points, 4, msg='Reference: Order2_CCC')

        reward_orderline = self.main_pos_config.current_session_id.order_ids[-1].lines.filtered(lambda line: line.is_reward_line)
        self.assertEqual(len(reward_orderline.ids), 0, msg='Reference: Order4_no_reward. Last order should have no reward line.')

    def test_loyalty_free_product_zero_sale_price_loyalty_program(self):
        # In this program, each $ spent gives 1 point.
        # 5 points can be used to get a free whiteboard pen.
        # and the whiteboard pen sale price is zero
        self.whiteboard_pen.product_variant_id.write({'lst_price': 1})

        loyalty_program = self.env['loyalty.program'].create({
            'name': 'Loyalty Program',
            'program_type': 'loyalty',
            'trigger': 'auto',
            'applies_on': 'both',
            'rule_ids': [(0, 0, {
                'reward_point_amount': 1,
                'reward_point_mode': 'money',
                'minimum_qty': 1,
            })],
            'reward_ids': [(0, 0, {
                'reward_type': 'product',
                'reward_product_id': self.whiteboard_pen.product_variant_id.id,
                'reward_product_qty': 1,
                'required_points': 5,
            })],
        })

        (self.promo_programs | self.coupon_program).write({'active': False})

        partner_aaa = self.env['res.partner'].create({'name': 'AAA Test Partner'})

        self.start_pos_tour("PosLoyaltyLoyaltyProgram3")

        aaa_loyalty_card = loyalty_program.coupon_ids.filtered(lambda coupon: coupon.partner_id.id == partner_aaa.id)

        self.assertEqual(loyalty_program.pos_order_count, 1)
        self.assertAlmostEqual(aaa_loyalty_card.points, 5.2)

    def test_gift_card_program(self):
        """
        Test for gift card program.
        """
        # Ensure Gift Card product is displayed in the PoS session when the selected category is enabled in the configuration.
        self.main_pos_config.current_session_id.close_session_from_ui()
        pos_category = self.env['pos.category'].search([], limit=1)
        self.main_pos_config.write({
            'limit_categories': True,
            'iface_available_categ_ids': [(6, 0, [pos_category.id])],
        })
        self.whiteboard_pen.write({'pos_categ_ids': [(6, 0, [pos_category.id])]})
        self.main_pos_config.open_ui()
        LoyaltyProgram = self.env['loyalty.program']
        # Deactivate all other programs to avoid interference
        (LoyaltyProgram.search([])).write({'pos_ok': False})
        # But activate the gift_card_product_50 because it's shared among new gift card programs.
        self.env.ref('loyalty.gift_card_product_50').product_tmpl_id.write({'active': True})
        # Create gift card program
        gift_card_program = self.create_programs([('arbitrary_name', 'gift_card')])['arbitrary_name']
        # Run the tour to create a gift card
        self.start_pos_tour("GiftCardProgramTour1")
        # Check that gift cards are created
        self.assertEqual(len(gift_card_program.coupon_ids), 1)
        gift_card_creation_history = self.env['loyalty.history'].search([('card_id', '=', gift_card_program.coupon_ids.id)])
        self.assertEqual(gift_card_creation_history.issued, 50.0, "The gift card should have 50 points issued.")
        # Change the code to 044123456 so that we can use it in the next tour.
        # Make sure it starts with 044 because it's the prefix of the loyalty cards.
        gift_card_program.coupon_ids.code = '044123456'
        # Run the tour to use the gift card
        self.start_pos_tour("GiftCardProgramTour2")
        # Check that gift cards are used (Whiteboard Pen price is 1.20)
        self.assertEqual(gift_card_program.coupon_ids.points, 46.8)
        loyalty_history = self.env['loyalty.history'].search([('card_id', '=', gift_card_program.coupon_ids.id), ('id', '!=', gift_card_creation_history.id)])
        self.assertEqual(loyalty_history.used, 3.2)

    def test_gift_card_two_cards_same_program(self):
        """Paying one order with two gift cards of the same program must keep both
        payment lines and debit each card its own amount."""
        LoyaltyProgram = self.env['loyalty.program']
        (LoyaltyProgram.search([])).write({'pos_ok': False})
        self.env.ref('loyalty.gift_card_product_50').product_tmpl_id.write({'active': True})
        gift_card_program = self.create_programs([('arbitrary_name', 'gift_card')])['arbitrary_name']
        card_1, card_2 = self.env['loyalty.card'].create([
            {'program_id': gift_card_program.id, 'code': '044111111'},
            {'program_id': gift_card_program.id, 'code': '044222222'},
        ])
        card_1._adjust_points({card_1: 20}, "Initial balance")
        card_2._adjust_points({card_2: 15}, "Initial balance")
        self.main_pos_config.open_ui()
        self.start_pos_tour("GiftCardProgramTwoCardsTour")

        card_1.invalidate_recordset()
        card_2.invalidate_recordset()
        self.assertEqual(card_1.points, 0, "The first card should be fully spent")
        self.assertEqual(card_2.points, 0, "The second card should be fully spent")
        self.assertEqual(sum(card_1.history_ids.mapped('used')), 20)
        self.assertEqual(sum(card_2.history_ids.mapped('used')), 15)

    def test_ewallet_program(self):
        """
        Test for ewallet program.
        - Collect points in EWalletProgramTour1.
        - Use points in EWalletProgramTour2.
        """
        # Ensure eWallet product is displayed in the PoS session when the selected category is enabled in the configuration.
        self.main_pos_config.current_session_id.close_session_from_ui()
        pos_category = self.env['pos.category'].search([], limit=1)
        self.main_pos_config.write({
            'limit_categories': True,
            'iface_available_categ_ids': [(6, 0, [pos_category.id])],
        })
        self.whiteboard_pen.write({'pos_categ_ids': [(6, 0, [pos_category.id])]})
        self.main_pos_config.open_ui()

        LoyaltyProgram = self.env['loyalty.program']
        # Deactivate all other programs to avoid interference
        (LoyaltyProgram.search([])).write({'pos_ok': False})
        # But activate the ewallet_product_50 because it's shared among new ewallet programs.
        self.env.ref('loyalty.ewallet_product_50').product_tmpl_id.write({'active': True})
        # Create ewallet program
        ewallet_program = self.create_programs([('arbitrary_name', 'ewallet')])['arbitrary_name']
        # Create test partners
        partner_aaa = self.env['res.partner'].create({'name': 'AAAAAAA'})
        partner_bbb = self.env['res.partner'].create({'name': 'BBBBBBB'})
        # Run the tour to topup ewallets.
        self.start_pos_tour("EWalletProgramTour1")
        # Check that ewallets are created for partner_aaa.
        ewallet_aaa = self.env['loyalty.card'].search([('partner_id', '=', partner_aaa.id), ('program_id', '=', ewallet_program.id)])
        self.assertEqual(len(ewallet_aaa), 1)
        self.assertAlmostEqual(ewallet_aaa.points, 50, places=2)
        # Check that ewallets are created for partner_bbb.
        ewallet_bbb = self.env['loyalty.card'].search([('partner_id', '=', partner_bbb.id), ('program_id', '=', ewallet_program.id)])
        self.assertEqual(len(ewallet_bbb), 1)
        self.assertAlmostEqual(ewallet_bbb.points, 10, places=2)
        self.desk_pad.write({'pos_categ_ids': [(6, 0, [pos_category.id])]})
        # Run the tour consume ewallets.
        self.start_pos_tour("EWalletProgramTour2")
        # Check that ewallets are consumed for partner_aaa.
        self.assertAlmostEqual(ewallet_aaa.points, 0, places=2)
        # Check final balance after consumption and refund eWallet for partner_bbb.
        self.assertAlmostEqual(ewallet_bbb.points, 20, places=2)

    def test_ewallet_refund_credit_note_line_quantity(self):
        """Reproduce: sell+invoice product, refund order, use eWallet refund payment.
        The generated credit note must keep refunded product quantity positive."""
        LoyaltyProgram = self.env['loyalty.program']
        (LoyaltyProgram.search([])).write({'pos_ok': False})
        self.env.ref('loyalty.ewallet_product_50').product_tmpl_id.write({'active': True})
        self.create_programs([('arbitrary_name', 'ewallet')])
        partner_aaa = self.env['res.partner'].create({'name': 'Ewal'})

        self.start_pos_tour("EWalletRefundCreditNoteQtyTour")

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

    def test_multiple_gift_wallet_programs(self):
        """
        Test for multiple gift_card and ewallet programs.
        """
        LoyaltyProgram = self.env['loyalty.program']
        # Deactivate all other programs to avoid interference
        (LoyaltyProgram.search([])).write({'pos_ok': False})
        # But activate the gift_card_product_50 and ewallet_product_50 because they're shared among new programs.
        self.env.ref('loyalty.gift_card_product_50').product_tmpl_id.write({'active': True})
        self.env.ref('loyalty.ewallet_product_50').product_tmpl_id.write({'active': True})
        # Create programs
        programs = self.create_programs([
            ('gift_card_1', 'gift_card'),
            ('gift_card_2', 'gift_card'),
            ('ewallet_1', 'ewallet'),
            ('ewallet_2', 'ewallet')
        ])
        # Create test partners
        partner_aaa = self.env['res.partner'].create({'name': 'AAAAAAA'})
        partner_bbb = self.env['res.partner'].create({'name': 'BBBBBBB'})
        # Run the tour to topup ewallets.
        self.start_pos_tour("MultipleGiftWalletProgramsTour")
        # Check the created gift cards.
        self.assertEqual(len(programs['gift_card_1'].coupon_ids), 1)
        self.assertAlmostEqual(programs['gift_card_1'].coupon_ids.points, 10)
        self.assertEqual(len(programs['gift_card_2'].coupon_ids), 1)
        self.assertAlmostEqual(programs['gift_card_2'].coupon_ids.points, 20)
        # Check the created ewallets.
        ewallet_1_aaa = self.env['loyalty.card'].search([('partner_id', '=', partner_aaa.id), ('program_id', '=', programs['ewallet_1'].id)])
        self.assertEqual(len(ewallet_1_aaa), 1)
        self.assertAlmostEqual(ewallet_1_aaa.points, 18, places=2)
        ewallet_2_aaa = self.env['loyalty.card'].search([('partner_id', '=', partner_aaa.id), ('program_id', '=', programs['ewallet_2'].id)])
        self.assertEqual(len(ewallet_2_aaa), 1)
        self.assertAlmostEqual(ewallet_2_aaa.points, 40, places=2)
        ewallet_1_bbb = self.env['loyalty.card'].search([('partner_id', '=', partner_bbb.id), ('program_id', '=', programs['ewallet_1'].id)])
        self.assertEqual(len(ewallet_1_bbb), 1)
        self.assertAlmostEqual(ewallet_1_bbb.points, 50, places=2)
        ewallet_2_bbb = self.env['loyalty.card'].search([('partner_id', '=', partner_bbb.id), ('program_id', '=', programs['ewallet_2'].id)])
        # Before the tour there's no card for partner B and ewallet 2
        # During the tour the ewallet 2 is not used for partner 2 and no "points" are granted
        # We don't create cards when there's no point and there's no history on it
        self.assertEqual(len(ewallet_2_bbb), 0)

    def test_physical_gift_card_sale(self):
        """
        Test that the manual gift card sold has been correctly generated.
        """
        LoyaltyProgram = self.env['loyalty.program']
        # Deactivate all other programs to avoid interference and activate the gift_card_product_50
        LoyaltyProgram.search([]).write({'pos_ok': False})
        self.env.ref('loyalty.gift_card_product_50').product_tmpl_id.write({'active': True})

        # Create gift card program
        gift_card_program = self.create_programs([('arbitrary_name', 'gift_card')])['arbitrary_name']

        # Run the tour
        self.start_tour(
            "/pos/ui/%d" % self.main_pos_config.id,
            "PhysicalGiftCardProgramSaleTour",
            login="pos_user"
        )

        expected_coupons = {
            "test-card-0000": 125,
            "new-card-0001": 250,
        }

        # Check if the expected coupon codes are present
        coupon_codes = {coupon.code for coupon in gift_card_program.coupon_ids}
        for expected_code in expected_coupons:
            self.assertIn(expected_code, coupon_codes, f"Expected coupon code '{expected_code}' not found")

        # Check if the expected number of coupons are generated
        self.assertEqual(len(gift_card_program.coupon_ids), 3, "Three coupons should be generated")

        # Check if the coupon codes and points match the expected values
        for coupon in gift_card_program.coupon_ids:
            if coupon.code in expected_coupons:
                self.assertEqual(coupon.points, expected_coupons[coupon.code], f"Coupon points for '{coupon.code}' should be {expected_coupons[coupon.code]}")
            else:
                # This is the auto-generated coupon with 50 points
                self.assertEqual(coupon.points, 100, "Auto-generated coupon should have 100 points")

        # Check if the total points of all coupons match the expected value
        total_points = sum(coupon.points for coupon in gift_card_program.coupon_ids)
        self.assertEqual(total_points, 475, "Total points should be 425")

    def test_gift_card_code_links_to_correct_program(self):
        """
        Test that the manual gift card sold has been correctly generated
        with the correct assigned code.
        """
        LoyaltyProgram = self.env['loyalty.program']
        # Deactivate all other programs to avoid interference and activate the gift_card_product_50
        LoyaltyProgram.search([]).write({'pos_ok': False})
        self.env.ref('loyalty.gift_card_product_50').product_tmpl_id.write({'active': True})

        # Create gift card programs
        program1 = self.create_programs([('Gift Cards1', 'gift_card')])['Gift Cards1']
        program2 = self.create_programs([('Gift Cards2', 'gift_card')])['Gift Cards2']
        program3 = self.create_programs([('Gift Cards3', 'gift_card')])['Gift Cards3']

        # Run the tour
        self.start_tour(
            "/pos/web?config_id=%d" % self.main_pos_config.id,
            "MultiplePhysicalGiftCardProgramSaleTour",
            login="pos_user"
        )

        self.assertTrue(len(program1.coupon_ids) == len(program2.coupon_ids) == len(program3.coupon_ids) == 1)
        self.assertEqual(program1.coupon_ids.code, 'test-card-0000')
        self.assertEqual(program2.coupon_ids.code, 'test-card-0001')
        self.assertEqual(program3.coupon_ids.code, 'test-card-0002')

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

    def test_customer_loyalty_points_displayed(self):
        """
        Verify that the loyalty points of a customer are well displayed.
        This test will only work on big screens because the balance column is not shown when 'ui.isSmall == True'.
        """
        self.env['loyalty.program'].search([]).write({'active': False})

        john_doe = self.env['res.partner'].create({'name': 'John Doe'})

        loyalty_program = self.create_programs([('Loyalty P', 'loyalty')])['Loyalty P']
        self.env['loyalty.card'].create({
            'partner_id': john_doe.id,
            'program_id': loyalty_program.id,
        })

        self.product_a.write({
            'list_price': 100,
            'available_in_pos': True,
            'taxes_id': False,
        })

        self.main_pos_config.open_ui()
        self.start_tour("/pos/ui/%d" % self.main_pos_config.id, "CustomerLoyaltyPointsDisplayed", login="pos_user")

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
        self.env.ref('loyalty.gift_card_product_50').product_tmpl_id.write({'active': True})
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

        self.start_pos_tour("test_physical_gift_card")
        self.assertEqual(gift_card_valid.points, 56.80)
        self.assertEqual(gift_card_sold.points, 53.60)
        self.assertEqual(gift_card_partner.points, 56.80)
        self.assertEqual(gift_card_generated_but_not_sold.points, 47.20)
        self.assertEqual(gift_card_expired.points, 60.0)

        created_gift_card = self.env['loyalty.card'].search([('points', '=', 999)], order='id desc', limit=1)
        last_order = self.env['pos.order'].search([], order='id desc', limit=1)
        self.assertEqual(created_gift_card.points, 999.00)
        self.assertEqual(created_gift_card.partner_id.name, 'A powerful PoS man!')
        self.assertEqual(created_gift_card.source_pos_order_id.id, last_order.id)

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
        self.loyalty_program = self.env['loyalty.program'].create({
            'name': 'Coupon Program - Pricelist',
            'program_type': 'promotion',
            'trigger': 'auto',
            'applies_on': 'current',
            'pos_ok': True,
            'pos_config_ids': [Command.link(self.main_pos_config.id)],
            'rule_ids': [Command.create({
                'reward_point_mode': 'order',
                'reward_point_amount': 1,
                'minimum_amount': 0,
            })],
            'reward_ids': [Command.create({
                'reward_type': 'discount',
                'required_points': 1,
                'discount': 10,
                'discount_mode': 'percent',
                'discount_applicability': 'order',
            })],
        })

        self.product = self.env["product.product"].create(
            {
                "name": "Test Product 1",
                "is_storable": True,
                "list_price": 76.01,
                "available_in_pos": True,
                "taxes_id": [Command.create({
                    "name": "Test Tax 1",
                    "amount_type": "percent",
                    "amount": 21.0})]
            }
        )

        self.main_pos_config.with_user(self.pos_user).open_ui()

        self.start_pos_tour("test_reward_line_tax_grouping_key", pos_config=self.main_pos_config)
        self.main_pos_config.current_session_id.close_session_from_ui()
