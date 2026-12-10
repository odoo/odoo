from odoo.exceptions import UserError
from odoo.fields import Command, Date, Datetime
from odoo.tools import float_is_zero, mute_logger
from odoo.tests import Form, tagged
from odoo.addons.stock_account.tests.common import TestStockValuationCommon


@tagged('post_install', '-at_install')
class TestAngloSaxonValuationPurchaseMRP(TestStockValuationCommon):

    def test_kit_anglo_saxo_price_diff(self):
        """
        Suppose an automated-AVCO configuration and a Price Difference Account defined on
        the product category. When buying a kit of that category at a higher price than its
        cost, the components are revalued to the purchase price, so no difference is routed
        to the Price Difference Account: the whole value lands on the stock valuation account.
        """
        price_diff_account = self._use_price_diff()
        self.category_avco_auto.property_price_difference_account_id = price_diff_account.id
        kit, compo01, compo02 = self.env['product.product'].create([{
            'name': name,
            'standard_price': price,
            'is_storable': True,
            'categ_id': self.category_avco_auto.id,
        } for name, price in [('Kit', 0), ('Compo 01', 10), ('Compo 02', 20)]])

        self.env['mrp.bom'].create({
            'product_tmpl_id': kit.product_tmpl_id.id,
            'type': 'phantom',
            'bom_line_ids': [(0, 0, {
                'product_id': p.id,
                'product_qty': 1,
            }) for p in [compo01, compo02]]
        })
        kit.button_bom_cost()

        po_form = Form(self.env['purchase.order'])
        po_form.partner_id = self.vendor
        with po_form.order_line.new() as pol_form:
            pol_form.product_id = kit
            pol_form.price_unit = 100
        po = po_form.save()
        po.button_confirm()

        po.picking_ids.button_validate()

        action = po.action_create_invoice()
        invoice = self.env['account.move'].browse(action['res_id'])
        invoice.invoice_date = Date.today()
        invoice.action_post()

        # The kit's components are valued at the purchase price (split evenly).
        self.assertEqual(sum(po.order_line.move_ids.mapped('value')), 100)
        # An average-cost product is revalued to the purchase price, so nothing
        # is routed to the Price Difference Account.
        price_diff_amls = self.env['account.move.line'].search([('account_id', '=', price_diff_account.id)])
        self.assertFalse(price_diff_amls)
        # The whole value is posted on the stock valuation account.
        valuation_amls = self.env['account.move.line'].search([('account_id', '=', self.account_stock_valuation.id)])
        self.assertEqual(sum(valuation_amls.mapped('balance')), 100)

    def test_buy_deliver_and_return_kit_with_auto_avco_components(self):
        """
        A kit K with two AVCO components
        - C01, cost share 25%
        - C02, cost share 75%
        K in Units
        C01, C02 in Litres
        Buy and receive 1 kit @ 100
        Deliver the kit
        Update the cost shares
        Return the delivery
        """
        stock_location = self.env['stock.location'].search([
            ('company_id', '=', self.env.company.id),
            ('name', '=', 'Stock'),
        ])
        customer_location = self.env.ref('stock.stock_location_customers')
        type_out = self.env['stock.picking.type'].search([
            ('company_id', '=', self.env.company.id),
            ('name', '=', 'Delivery Orders')])
        uom_unit = self.env.ref('uom.product_uom_unit')
        uom_litre = self.env.ref('uom.product_uom_litre')

        component01, component02 = self.env['product.product'].create([{
            'name': 'Component %s' % name,
            'is_storable': True,
            'categ_id': self.category_avco_auto.id,
            'uom_id': uom_litre.id,
        } for name in ['01', '02']])

        kit = self.env['product.product'].create({
            'name': 'Super Kit',
            'type': 'consu',
            'uom_id': uom_unit.id,
        })

        bom_kit = self.env['mrp.bom'].create({
            'product_tmpl_id': kit.product_tmpl_id.id,
            'type': 'phantom',
            'bom_line_ids': [(0, 0, {
                'product_id': component01.id,
                'product_qty': 1,
                'cost_share': 25,
            }), (0, 0, {
                'product_id': component02.id,
                'product_qty': 1,
                'cost_share': 75,
            })],
        })

        po_form = Form(self.env['purchase.order'])
        po_form.partner_id = self.vendor
        with po_form.order_line.new() as pol_form:
            pol_form.product_id = kit
            pol_form.price_unit = 100
            pol_form.tax_ids.clear()
        po = po_form.save()
        po.button_confirm()

        receipt = po.picking_ids
        receipt.move_line_ids.quantity = 1
        receipt.button_validate()

        self.assertEqual(receipt.state, 'done')
        self.assertEqual(receipt.move_line_ids.product_id, component01 | component02)
        self.assertEqual(po.order_line.qty_received, 1)
        self.assertEqual(receipt.move_ids.filtered(lambda m: m.product_id == component01).value, 25)
        self.assertEqual(receipt.move_ids.filtered(lambda m: m.product_id == component02).value, 75)

        delivery = self.env['stock.picking'].create({
            'picking_type_id': type_out.id,
            'location_id': stock_location.id,
            'location_dest_id': customer_location.id,
            'move_ids': [(0, 0, {
                'product_id': kit.id,
                'product_uom': kit.uom_id.id,
                'product_uom_qty': 1.0,
                'location_id': stock_location.id,
                'location_dest_id': customer_location.id,
            })],
        })
        delivery.action_confirm()
        delivery.move_ids.move_line_ids.quantity = 1
        delivery.button_validate()

        self.assertEqual(delivery.move_ids.filtered(lambda m: m.product_id == component01).value, 25)
        self.assertEqual(delivery.move_ids.filtered(lambda m: m.product_id == component02).value, 75)

        with mute_logger('odoo.tests.form.onchange'):
            with Form(bom_kit) as kit_form:
                with kit_form.bom_line_ids.edit(0) as line:
                    line.cost_share = 30
                with kit_form.bom_line_ids.edit(1) as line:
                    line.cost_share = 70

        wizard_form = Form(self.env['stock.return.picking'].with_context(active_id=delivery.id, active_model='stock.picking'))
        wizard = wizard_form.save()
        wizard.product_return_moves.quantity = 1
        action = wizard.action_create_returns()
        return_picking = self.env["stock.picking"].browse(action["res_id"])
        return_picking.move_ids.move_line_ids.quantity = 1
        return_picking.button_validate()

        self.assertEqual(return_picking.move_ids.filtered(lambda m: m.product_id == component01).value, 25)
        self.assertEqual(return_picking.move_ids.filtered(lambda m: m.product_id == component02).value, 75)

    def test_valuation_multicurrency_with_kits(self):
        """ Purchase a Kit in multi-currency and verify that the amount_currency is correctly computed.
        """

        # Setup Kit
        kit, cmp = self.env['product.product'].create([{
            'name': name,
            'standard_price': 0,
            'is_storable': True,
            'categ_id': self.category_avco_auto.id,
        } for name in ['Kit', 'Cmp']])

        self.env['mrp.bom'].create({
            'product_tmpl_id': kit.product_tmpl_id.id,
            'type': 'phantom',
            'bom_line_ids': [(0, 0, {'product_id': cmp.id, 'product_qty': 5})]
        })

        # Setup Currency
        usd = self.env.ref('base.USD')
        eur = self.env.ref('base.EUR')
        eur.active = True
        self.env['res.currency.rate'].create({
            'name': Datetime.today(),
            'currency_id': usd.id,
            'rate': 1})
        self.env['res.currency.rate'].create({
            'name': Datetime.today(),
            'currency_id': eur.id,
            'rate': 2})

        # Create Purchase
        po = self.env['purchase.order'].create({
            'partner_id': self.vendor.id,
            'currency_id': eur.id,
            'order_line': [Command.create({
                'product_id': kit.id,
                'product_qty': 1,
                'price_unit': 100,  # $50
            })],
        })
        po.button_confirm()

        po.picking_ids.button_validate()

        action = po.action_create_invoice()
        invoice = self.env['account.move'].browse(action['res_id'])
        invoice.invoice_date = Date.today()
        invoice.action_post()

        move = po.order_line.move_ids.ensure_one()
        valuation_aml = invoice.line_ids.filtered(lambda l: l.account_id == self.account_stock_valuation)

        self.assertEqual(move.value, 50)  # USD
        self.assertEqual(valuation_aml.amount_currency, 100)  # EUR
        self.assertEqual(valuation_aml.balance, 50)  # USD

    def test_multicurrency_kit_different_uom_categories(self):
        """
            Create a kit with an UoM belonging to a different category than its component UoM.
            Purchase that kit in a different currency than the company currency and validate the receipt.
            Check the generated account entries.
        """
        eur = self.env.ref('base.EUR')

        uom_unit = self.env.ref('uom.product_uom_unit')
        uom_meter = self.env.ref('uom.product_uom_meter')

        kit, component = self.env['product.product'].create([
            {
                'name': 'Kit multi UoM',
                'is_storable': True,
                'uom_id': uom_unit.id,
                'categ_id': self.category_avco_auto.id,
            },
            {
                'name': 'Component meter',
                'is_storable': True,
                'uom_id': uom_meter.id,
                'categ_id': self.category_avco_auto.id,
            },
        ])

        self.env['mrp.bom'].create({
            'product_tmpl_id': kit.product_tmpl_id.id,
            'product_uom_id': uom_unit.id,
            'product_qty': 1.0,
            'type': 'phantom',
            'bom_line_ids': [Command.create({
                'product_id': component.id,
                'product_qty': 1.0,
                'product_uom_id': uom_meter.id,
            })],
        })

        po = self.env['purchase.order'].create({
            'partner_id': self.vendor.id,
            'currency_id': eur.id,
            'order_line': [Command.create({
                'product_id': kit.id,
                'product_qty': 1.0,
                'product_uom_id': kit.uom_id.id,
                'price_unit': 100.0,
            })],
        })
        po.button_confirm()

        receipt = po.picking_ids
        receipt.button_validate()

        self.assertEqual(receipt.move_ids.state, 'done')

    def test_fifo_cost_adjust_mo_quantity(self):
        """ An MO using a FIFO cost method product as a component should not zero-out the std cost
        of the product if we unlock it once it is in a validated state and adjust the quantity of
        component used to be smaller than originally entered.
        """
        product_a, product_b = self.env['product.product'].create([{
            'name': 'Component A',
            'is_storable': True,
            'categ_id': self.category_fifo_auto.id,
        }, {
            'name': 'Finished B',
            'is_storable': True,
        }])

        purchase_order = self.env['purchase.order'].create({
            'partner_id': self.vendor.id,
            'order_line': [(0, 0, {
                'product_id': product_a.id,
                'product_qty': 10,
                'price_unit': 100,
            })],
        })
        purchase_order.button_confirm()
        purchase_order.picking_ids[0].button_validate()

        manufacturing_order = self.env['mrp.production'].create({
            'product_id': product_b.id,
            'product_qty': 1,
            'move_raw_ids': [(0, 0, {
                'product_id': product_a.id,
                'product_uom_qty': 100,
            })],
        })
        manufacturing_order.action_confirm()
        manufacturing_order.move_raw_ids.write({
            'quantity': 100,
            'picked': True,
        })
        manufacturing_order.button_mark_done()
        manufacturing_order.action_toggle_is_locked()
        manufacturing_order.move_raw_ids.quantity = 1

        self.assertEqual(product_a.standard_price, 100)

    def test_average_cost_unbuild_valuation(self):
        """ Ensure that an unbuild for some avg cost product won't leave the `Cost of Production`
        journal in an imbalanced state if the std price of that product has changed since the MO
        was completed (i.e., since build time).
        """
        def make_purchase_and_production(product_ids, price_units):
            purchase_orders = self.env['purchase.order'].create([{
                'partner_id': self.vendor.id,
                'order_line': [(0, 0, {
                    'product_id': prod_id,
                    'product_qty': 2,
                    'price_unit': price_unit
                })],
            } for prod_id, price_unit in zip(product_ids, price_units)])
            purchase_orders.button_confirm()
            purchase_orders.picking_ids.move_ids.quantity = 2
            purchase_orders.picking_ids.button_validate()
            production_form = Form(self.env['mrp.production'])
            production_form.product_id = final_product
            production_form.bom_id = final_product_bom
            production_form.product_qty = 1
            production = production_form.save()
            production.action_confirm()
            mo_form = Form(production)
            mo_form.qty_producing = 1
            production = mo_form.save()
            production._post_inventory()
            production.button_mark_done()
            return production

        cost_of_production_account = self.env['account.account'].search([
            ('name', '=', 'Cost of Production'),
            ('company_ids', 'in', self.env.company.id),
        ], limit=1)
        self.category_avco_auto.property_stock_account_production_cost_id = cost_of_production_account.id
        final_product = self.env['product.product'].create({
            'name': 'final product',
            'is_storable': True,
            'standard_price': 0,
            'categ_id': self.category_avco_auto.id,
            'route_ids': [(6, 0, self.env['stock.route'].search([('name', '=', 'Manufacture')], limit=1).ids)],
        })
        comp_1, comp_2 = self.env['product.product'].create([{
            'name': name,
            'is_storable': True,
            'standard_price': 0,
            'categ_id': self.category_avco_auto.id,
            'route_ids': [(4, self.env['stock.route'].search([('name', '=', 'Buy')], limit=1).id)],
        } for name in ('comp_1', 'comp_2')])
        final_product_bom = self.env['mrp.bom'].create({
            'product_tmpl_id': final_product.product_tmpl_id.id,
            'type': 'normal',
            'bom_line_ids': [(0, 0, {
                'product_id': comp_prod_id,
                'product_qty': 2,
            }) for comp_prod_id in (comp_1.id, comp_2.id)],
        })
        production_1 = make_purchase_and_production([comp_1.id, comp_2.id], [50, 40])
        make_purchase_and_production([comp_1.id, comp_2.id], [55, 45])
        action = production_1.button_unbuild()
        wizard = Form(self.env[action['res_model']].with_context(action['context']))
        wizard.product_qty = 1
        wizard = wizard.save()
        wizard.action_validate()
        self.assertTrue(float_is_zero(
            sum(self.env['account.move.line'].search([
                ('account_id', '=', cost_of_production_account.id),
                ('product_id', 'in', (final_product.id, comp_1.id, comp_2.id)),
            ]).mapped('balance')),
            precision_rounding=self.env.company.currency_id.rounding
        ))

    def test_avco_purchase_nested_kit_explode_cost_share(self):
        """
        Test the cost share calculation when purchasing a nested kit with several levels of BoMs

        Giga Kit:
            - C01, cost share 0%
            - Super Kit, cost share 100%:
                - C02, cost share 10%
                - Kit, cost share 60%:
                    - C02, cost share 25%
                    - C03, cost share 25%
                    - Sub Kit, cost share 50%
                        - C04, cost share 0%
                        - C05, cost share 0%
                - Sub Kit, cost share 20%
                    - C04, cost share 0%
                    - C05, cost share 0%
                - Phantom Kit, cost share 0%
                    - C05, cost share 100%
                - Triple Kit, cost share 10%
                    - C01, cost share 0%
                    - C02, cost share 0%
                    - C03, cost share 0% (Last line should round to reach 100%)
        Buy and receive 1 kit Giga Kit @ 1000
        """
        avco_category = self.env['product.category'].create({
            'name': 'AVCO',
            'property_cost_method': 'average',
            'property_valuation': 'real_time',
        })
        component01, component02, component03, component04, component05 = self.env['product.product'].create([{
            'name': 'Component %s' % name,
            'categ_id': avco_category.id,
        } for name in ('01', '02', '03', '04', '05')])

        giga_kit, super_kit, kit, sub_kit, phantom_kit, triple_kit = self.env['product.product'].create([{
            'name': name,
        } for name in ('Giga Kit', 'Super Kit', 'Kit', 'Sub Kit', 'Phantom Kit', 'Triple Kit')])

        self.env['mrp.bom'].create([{
            'product_tmpl_id': giga_kit.product_tmpl_id.id,
            'type': 'phantom',
            'bom_line_ids': [
                Command.create({'product_id': component01.id, 'product_qty': 1, 'cost_share': 0}),
                Command.create({'product_id': super_kit.id, 'product_qty': 1, 'cost_share': 100}),
            ],
        }, {
            'product_tmpl_id': super_kit.product_tmpl_id.id,
            'type': 'phantom',
            'bom_line_ids': [
                Command.create({'product_id': component02.id, 'product_qty': 1, 'cost_share': 10}),
                Command.create({'product_id': kit.id, 'product_qty': 1, 'cost_share': 60}),
                Command.create({'product_id': sub_kit.id, 'product_qty': 1, 'cost_share': 20}),
                Command.create({'product_id': phantom_kit.id, 'product_qty': 1, 'cost_share': 0}),
                Command.create({'product_id': triple_kit.id, 'product_qty': 2, 'cost_share': 10}),
            ],
        }, {
            'product_tmpl_id': kit.product_tmpl_id.id,
            'type': 'phantom',
            'bom_line_ids': [
                Command.create({'product_id': component02.id, 'product_qty': 1, 'cost_share': 25}),
                Command.create({'product_id': component03.id, 'product_qty': 1, 'cost_share': 25}),
                Command.create({'product_id': sub_kit.id, 'product_qty': 1, 'cost_share': 50}),
            ],
        }, {
            'product_tmpl_id': sub_kit.product_tmpl_id.id,
            'type': 'phantom',
            'bom_line_ids': [
                Command.create({'product_id': component04.id, 'product_qty': 1, 'cost_share': 0}),
                Command.create({'product_id': component05.id, 'product_qty': 1, 'cost_share': 0}),
            ],
        }, {
            'product_tmpl_id': phantom_kit.product_tmpl_id.id,
            'type': 'phantom',
            'bom_line_ids': [
                Command.create({'product_id': component05.id, 'product_qty': 1, 'cost_share': 100}),
            ],
        }, {
            'product_tmpl_id': triple_kit.product_tmpl_id.id,
            'type': 'phantom',
            'bom_line_ids': [
                Command.create({'product_id': component01.id, 'product_qty': 1, 'cost_share': 0}),
                Command.create({'product_id': component02.id, 'product_qty': 1, 'cost_share': 0}),
                Command.create({'product_id': component03.id, 'product_qty': 2, 'cost_share': 0}),
            ],
        }])
        vendor = self.env['res.partner'].create({'name': 'Super vendor'})
        purchase_orders = self.env['purchase.order'].create([
            {
                'partner_id': vendor.id,
                'order_line': [
                    Command.create({'product_id': super_kit.id, 'product_qty': qty, 'price_unit': 1000}),
                ],
            }
            for qty in [1, 3]
        ])
        purchase_orders.button_confirm()

        # Actual cost shares:
        # Component01:
        #   0 -> No stock valuation for that line
        #   1.0 * 0.1 * 0.333... (O%) = 0.0333... -> 3.33%
        # Component02:
        #   1.0 * 0.1  = 0.1 -> 10%
        #   1.0 * 0.6 * 0.25 = 0.15 -> 15%
        #   1.0 * 0.1 * 0.333... (O%) = 0.0333... -> 3.33%
        # Component03:
        #   1.0 * 0.6 * 0.25 = 0.15 -> 15%
        #   1.0 * 0.1 * 0.333... (O%) = 0.0333... -> 3.34% (last exploded line rounded)
        # Component04:
        #   1.0 * 0.6 * 0.5 * 0.5 (0%) = 0.15 -> 15%
        #   1.0 * 0.2 * 0.5 (0%) = 0.1 -> 10%
        # Component05:
        #   1.0 * 0.6 * 0.5 * 0.5 (0%) = 0.15 -> 15%
        #   1.0 * 0.2 * 0.5 (0%) = 0.1 -> 10%
        #   1.0 * 0.0 * 1.0 = 0.0 -> 0%
        self.assertEqual(
            [
                sum(moves.mapped('cost_share'))
                for moves in purchase_orders.order_line.move_ids.grouped('picking_id').values()
            ], [100, 100])
        receipts = purchase_orders.picking_ids
        # Create a backorder by receiving only the half of component01
        receipts[1].move_line_ids.filtered(lambda ml: ml.product_id.id == component01.id).quantity = 3
        res = receipts.button_validate()
        self.env[res["res_model"]].with_context(res["context"]).create({}).process()
        receipts = purchase_orders.picking_ids
        receipts[2].button_validate()

        self.assertEqual(sum(purchase_orders[0].order_line.move_ids.mapped('cost_share')), 100.0)
        moves = purchase_orders.order_line.move_ids.sorted(lambda m: (m.picking_id.id, m.cost_share))
        cost_share_values = moves.mapped('cost_share')
        expected_cost_share = [
            0.0, 3.3333333333333, 3.3333333333333, 3.3333333333333, 10.0, 10.0, 10.0, 15.0, 15.0, 15.0, 15.0,  # receipt 1
            0.0, 3.3333333333333, 3.3333333333333, 3.3333333333333, 10.0, 10.0, 10.0, 15.0, 15.0, 15.0, 15.0,  # receipt 2
            3.3333333333333,  # receipt 2 backorder
        ]
        for actual, expected in zip(cost_share_values, expected_cost_share):
            self.assertAlmostEqual(actual, expected)

        expected_values = [
            {'product_id': component01.id, 'value': 33.33},
            {'product_id': component02.id, 'value': 33.33},
            {'product_id': component02.id, 'value': 100.0},
            {'product_id': component02.id, 'value': 150.0},
            {'product_id': component03.id, 'value': 33.33},
            {'product_id': component03.id, 'value': 150.0},
            {'product_id': component04.id, 'value': 100.0},
            {'product_id': component04.id, 'value': 150.0},
            {'product_id': component05.id, 'value': 0.0},
            {'product_id': component05.id, 'value': 100.0},
            {'product_id': component05.id, 'value': 150.0},
            {'product_id': component01.id, 'value': 50.0},
            {'product_id': component02.id, 'value': 100.0},
            {'product_id': component02.id, 'value': 300.0},
            {'product_id': component02.id, 'value': 450.0},
            {'product_id': component03.id, 'value': 100.0},
            {'product_id': component03.id, 'value': 450.0},
            {'product_id': component04.id, 'value': 300.0},
            {'product_id': component04.id, 'value': 450.0},
            {'product_id': component05.id, 'value': 0.0},
            {'product_id': component05.id, 'value': 300.0},
            {'product_id': component05.id, 'value': 450.0},
            {'product_id': component01.id, 'value': 50.0}
        ]

        self.assertRecordValues(receipts.move_ids.sorted(lambda m: (m.picking_id, m.product_id.id, m.cost_share)), expected_values)

        move_form = Form(self.env['account.move'].with_context(default_move_type='in_invoice'))
        move_form.purchase_vendor_bill_id = self.env['purchase.bill.union'].browse(-purchase_orders[0].id)
        move_form.invoice_date = Datetime.today()
        move = move_form.save()
        move.action_post()
        self.assertRecordValues(receipts.move_ids.sorted(lambda m: (m.picking_id, m.product_id.id, m.cost_share)), expected_values)

    def test_kit_bom_cost_share_constraint_with_variants(self):
        """
        Check that the cost share constraint is well behaved with respect to product attribute values:
        the sum of the cost share's of the bom of any product variant should either be 0% or 100%
        """
        avco_category = self.env['product.category'].create({
            'name': 'AVCO',
            'property_cost_method': 'average',
            'property_valuation': 'real_time',
        })
        attributes = self.env['product.attribute'].create([
            {'name': name} for name in ('Size', 'Color')
        ])
        attributes_values = ((attributes[0], ('S', 'M')), (attributes[1], ('Blue', 'Red')))
        self.env['product.attribute.value'].create([{
            'name': name,
            'attribute_id': attribute.id
        } for attribute, names in attributes_values for name in names])
        product_template = self.env['product.template'].create({
            'name': "lovely product",
            'is_storable': True,
        })
        size_attribute_lines, color_attribute_lines = self.env['product.template.attribute.line'].create([{
            'product_tmpl_id': product_template.id,
            'attribute_id': attribute.id,
            'value_ids': [Command.set(attribute.value_ids.ids)]
        } for attribute in attributes])
        self.assertEqual(product_template.product_variant_count, 4)
        c1, c2, c3 = self.env['product.product'].create([
            {'name': f'Comp {i + 1}', 'categ_id': avco_category.id} for i in range(3)
        ])

        # Total cost share is 100% but in reality it is either 25% or 75% depending on the variant -> Invalid
        with self.assertRaises(UserError):
            self.env['mrp.bom'].create({
                'product_tmpl_id': product_template.id,
                'product_uom_id': product_template.uom_id.id,
                'product_qty': 1.0,
                'type': 'phantom',
                'bom_line_ids': [
                    Command.create({'product_id': c1.id, 'product_qty': 1, 'cost_share': 25, 'bom_product_template_attribute_value_ids': [Command.link(size_attribute_lines.product_template_value_ids[0].id)]}),  # S size
                    Command.create({'product_id': c2.id, 'product_qty': 1, 'cost_share': 75, 'bom_product_template_attribute_value_ids': [Command.link(size_attribute_lines.product_template_value_ids[1].id)]}),  # M size
                ]
            })

        # The total cost share for Blue is 100% but for Red is 105% -> Invalid
        with self.assertRaises(UserError):
            self.env['mrp.bom'].create({
                'product_tmpl_id': product_template.id,
                'product_uom_id': product_template.uom_id.id,
                'product_qty': 1.0,
                'type': 'phantom',
                'bom_line_ids': [
                    Command.create({'product_id': c1.id, 'product_qty': 1, 'cost_share': 25, 'bom_product_template_attribute_value_ids': [Command.link(color_attribute_lines.product_template_value_ids[0].id)]}),  # Blue
                    Command.create({'product_id': c2.id, 'product_qty': 1, 'cost_share': 30, 'bom_product_template_attribute_value_ids': [Command.link(color_attribute_lines.product_template_value_ids[1].id)]}),  # Red
                    Command.create({'product_id': c3.id, 'product_qty': 1, 'cost_share': 75}),  # All attributes
                ]
            })

        # Check that optional lines (with a product_qty of 0) are ignored -> Valid
        self.env['mrp.bom'].create({
            'product_tmpl_id': product_template.id,
            'product_uom_id': product_template.uom_id.id,
            'product_qty': 1.0,
            'type': 'phantom',
            'bom_line_ids': [
                Command.create({'product_id': c1.id, 'product_qty': 1, 'cost_share': 100}),  # All attributes
                Command.create({'product_id': c2.id, 'product_qty': 0, 'cost_share': 100}),  # All attributes - Qty 0 are Optional so the cost share should not impact the validation
            ]
        })

        # Variant with S attribute sum up to 100% others to 0% -> Valid
        self.env['mrp.bom'].create({
            'product_tmpl_id': product_template.id,
            'product_uom_id': product_template.uom_id.id,
            'product_qty': 1.0,
            'type': 'phantom',
            'bom_line_ids': [
                Command.create({'product_id': c1.id, 'product_qty': 1, 'cost_share': 35, 'bom_product_template_attribute_value_ids': [Command.link(size_attribute_lines.product_template_value_ids[0].id)]}),  # S size
                Command.create({'product_id': c1.id, 'product_qty': 1, 'cost_share': 65, 'bom_product_template_attribute_value_ids': [Command.link(size_attribute_lines.product_template_value_ids[0].id)]}),  # S size
                Command.create({'product_id': c2.id, 'product_qty': 1, 'cost_share': 0}),  # All attributes
            ]
        })

        # All attribute values of a given attribute are equi-distributed -> Valid
        self.env['mrp.bom'].create({
            'product_tmpl_id': product_template.id,
            'product_uom_id': product_template.uom_id.id,
            'product_qty': 1.0,
            'type': 'phantom',
            'bom_line_ids': [
                Command.create({'product_id': c1.id, 'product_qty': 1, 'cost_share': 30, 'bom_product_template_attribute_value_ids': [Command.link(size_attribute_lines.product_template_value_ids[0].id)]}),  # S
                Command.create({'product_id': c1.id, 'product_qty': 1, 'cost_share': 15, 'bom_product_template_attribute_value_ids': [Command.link(size_attribute_lines.product_template_value_ids[1].id)]}),  # M
                Command.create({'product_id': c2.id, 'product_qty': 1, 'cost_share': 15, 'bom_product_template_attribute_value_ids': [Command.link(size_attribute_lines.product_template_value_ids[1].id)]}),  # M
                Command.create({'product_id': c2.id, 'product_qty': 1, 'cost_share': 70}),  # All attributes
            ]
        })

        # Keep only the S Blue and the M Red variant
        product_template.product_variant_ids[1:3].action_archive()
        self.assertEqual(product_template.product_variant_count, 2)

        # Set up is fine for S Blue and M Red but fails for other non existing combination -> Valid
        self.env['mrp.bom'].create({
            'product_tmpl_id': product_template.id,
            'product_uom_id': product_template.uom_id.id,
            'product_qty': 1.0,
            'type': 'phantom',
            'bom_line_ids': [
                Command.create({'product_id': c1.id, 'product_qty': 1, 'cost_share': 30, 'bom_product_template_attribute_value_ids': [
                    Command.link(size_attribute_lines.product_template_value_ids[0].id),  # S
                    Command.link(color_attribute_lines.product_template_value_ids[0].id),  # Blue
                ]}),  # S or Blue
                Command.create({'product_id': c2.id, 'product_qty': 1, 'cost_share': 30, 'bom_product_template_attribute_value_ids': [
                    Command.link(size_attribute_lines.product_template_value_ids[1].id),  # M
                    Command.link(color_attribute_lines.product_template_value_ids[1].id),  # Red
                ]}),  # M or Red
                Command.create({'product_id': c3.id, 'product_qty': 1, 'cost_share': 70}),  # All attributes
            ]
        })

    def test_avco_purchase_nested_kit_explode_cost_share_2(self):
        """
        Test the cost share calculation when purchasing a kit with nested quantities
        """
        kit, sub_kit_1, sub_kit_2, component = self.env['product.product'].create([
            {
                'name': name,
                'categ_id': self.category_avco_auto.id,
            } for name in ('Kit', 'Sub kit 1', 'Sub kit 2', 'Component')
        ])

        self.env['mrp.bom'].create([
            {
                'product_tmpl_id': kit.product_tmpl_id.id,
                'type': 'phantom',
                'bom_line_ids': [
                    Command.create({'product_id': sub_kit_1.id, 'product_qty': 2}),
                    Command.create({'product_id': sub_kit_2.id, 'product_qty': 2}),
                ],
            },
            {
                'product_tmpl_id': sub_kit_1.product_tmpl_id.id,
                'type': 'phantom',
                'bom_line_ids': [
                    Command.create({'product_id': component.id, 'product_qty': 2}),
                ],
            },
            {
                'product_tmpl_id': sub_kit_2.product_tmpl_id.id,
                'type': 'phantom',
                'bom_line_ids': [
                    Command.create({'product_id': component.id, 'product_qty': 2}),
                ],
            },
        ])
        purchase_order = self.env['purchase.order'].create({
            'partner_id': self.vendor.id,
            'order_line': [
                Command.create({'product_id': kit.id, 'product_qty': 1, 'price_unit': 1000})
            ],
        })
        purchase_order.button_confirm()
        moves = purchase_order.order_line.move_ids.sorted('cost_share')
        cost_share_values = moves.mapped('cost_share')
        self.assertEqual(sum(cost_share_values), 100.0)
        for cost_share_value in cost_share_values:
            self.assertAlmostEqual(cost_share_value, 50.0)
        receipt = purchase_order.picking_ids
        receipt.button_validate()
        valued_moves = receipt.move_ids.sorted('value')
        self.assertEqual(sum(valued_moves.mapped('value')), 1000.0)
        self.assertRecordValues(valued_moves, [
            {'value': val} for val in (500.0, 500.0)
        ])

    def test_avco_purchase_nested_kit_explode_cost_share_backorder(self):
        """
        Test the component cost calculation when purchasing and backordering a nested kit
        that contains the same component twice with different nested cost_share values.
        """
        super_kit, kit, sub_kit, component = self.env['product.product'].create([
            {
                'name': name,
                'categ_id': self.category_avco_auto.id,
            } for name in ('Super Kit', 'Kit', 'Sub kit', 'Component')
        ])

        boms = self.env['mrp.bom'].create([
            {
                'product_tmpl_id': super_kit.product_tmpl_id.id,
                'type': 'phantom',
                'bom_line_ids': [
                    Command.create({'product_id': sub_kit.id, 'product_qty': 2}),
                    Command.create({'product_id': kit.id, 'product_qty': 2}),
                ],
            },
            {
                'product_tmpl_id': sub_kit.product_tmpl_id.id,
                'type': 'phantom',
                'bom_line_ids': [
                    Command.create({'product_id': component.id, 'product_qty': 2}),
                ],
            },
            {
                'product_tmpl_id': kit.product_tmpl_id.id,
                'type': 'phantom',
                'bom_line_ids': [
                    Command.create({'product_id': sub_kit.id, 'product_qty': 2}),
                    Command.create({'product_id': component.id, 'product_qty': 2}),
                ],
            },
        ])
        purchase_order = self.env['purchase.order'].create({
            'partner_id': self.vendor.id,
            'order_line': [
                Command.create({'product_id': super_kit.id, 'product_qty': 1, 'price_unit': 1000})
            ],
        })
        purchase_order.button_confirm()
        moves = purchase_order.order_line.move_ids
        self.assertRecordValues(moves, [
            {'product_id': component.id, 'quantity': 4.0, 'cost_share': 50.0, 'bom_line_id': boms[1].bom_line_ids.id},  # from Sub Kit
            {'product_id': component.id, 'quantity': 8.0, 'cost_share': 25.0, 'bom_line_id': boms[1].bom_line_ids.id},  # from Sub Kit in Kit
            {'product_id': component.id, 'quantity': 4.0, 'cost_share': 25.0, 'bom_line_id': boms[2].bom_line_ids[1].id},  # from Kit
        ])
        receipt = purchase_order.picking_ids
        # partially validate and backorder
        receipt.move_ids.quantity = 2.0
        Form.from_action(self.env, receipt.button_validate()).save().process()
        backorder = receipt.backorder_ids
        backorder.button_validate()
        valued_moves = purchase_order.order_line.move_ids.sorted('id')
        self.assertEqual(sum(valued_moves.mapped('value')), 1000.0)
        expected_values = [
            {'quantity': 2.0, 'value': 250.0},
            {'quantity': 2.0, 'value': 62.5},
            {'quantity': 2.0, 'value': 125.0},
            {'quantity': 2.0, 'value': 250.0},
            {'quantity': 6.0, 'value': 187.5},
            {'quantity': 2.0, 'value': 125.0},
        ]
        self.assertRecordValues(valued_moves, expected_values)

        bill = self.env['account.move'].browse(purchase_order.action_create_invoice()['res_id'])
        bill.invoice_date = Date.today()
        bill.action_post()
        self.assertRecordValues(valued_moves, expected_values)

    def test_avco_purchase_nested_kit_explode_cost_share_backorder_2(self):
        """
        Test the component cost calculation when purchasing and backordering a nested kit that contains
        the same component twice with the same nested cost_share, resulting in a merged backorder move.
        """
        super_kit, kit, sub_kit, component = self.env['product.product'].create([
            {
                'name': name,
                'categ_id': self.category_avco_auto.id,
            } for name in ('Super Kit', 'Kit', 'Sub kit', 'Component')
        ])

        boms = self.env['mrp.bom'].create([
            {
                'product_tmpl_id': super_kit.product_tmpl_id.id,
                'type': 'phantom',
                'bom_line_ids': [
                    Command.create({'product_id': sub_kit.id, 'product_qty': 2, 'cost_share': 20.0}),
                    Command.create({'product_id': kit.id, 'product_qty': 2, 'cost_share': 80.0}),
                ],
            },
            {
                'product_tmpl_id': sub_kit.product_tmpl_id.id,
                'type': 'phantom',
                'bom_line_ids': [
                    Command.create({'product_id': component.id, 'product_qty': 2}),
                ],
            },
            {
                'product_tmpl_id': kit.product_tmpl_id.id,
                'type': 'phantom',
                'bom_line_ids': [
                    Command.create({'product_id': sub_kit.id, 'product_qty': 2, 'cost_share': 25.0}),
                    Command.create({'product_id': component.id, 'product_qty': 2, 'cost_share': 75.0}),
                ],
            },
        ])
        purchase_order = self.env['purchase.order'].create({
            'partner_id': self.vendor.id,
            'order_line': [
                Command.create({'product_id': super_kit.id, 'product_qty': 1, 'price_unit': 1000})
            ],
        })
        purchase_order.button_confirm()
        moves = purchase_order.order_line.move_ids
        self.assertRecordValues(moves, [
            {'product_id': component.id, 'quantity': 12.0, 'cost_share': 40.0, 'bom_line_id': boms[1].bom_line_ids.id},  # from Sub Kit and from Sub Kit in Kit
            {'product_id': component.id, 'quantity': 4.0, 'cost_share': 60.0, 'bom_line_id': boms[2].bom_line_ids[1].id},  # from Kit
        ])
        receipt = purchase_order.picking_ids
        # partially validate and backorder
        receipt.move_ids.quantity = 2.0
        Form.from_action(self.env, receipt.button_validate()).save().process()
        backorder = receipt.backorder_ids
        backorder.button_validate()
        valued_moves = purchase_order.order_line.move_ids.sorted('id')
        self.assertEqual(sum(valued_moves.mapped('value')), 1000.0)
        self.assertRecordValues(valued_moves, [
            {'quantity': 2.0, 'value': 66.67},
            {'quantity': 2.0, 'value': 300},
            {'quantity': 10.0, 'value': 333.33},
            {'quantity': 2.0, 'value': 300.0},
        ])

    def test_kit_cost_share_variant_and_optional_lines(self):
        """
        Ensure the cost share is well computed when purchasing a kit with optional or variant specific lines
        """
        avco_category = self.env['product.category'].create({
            'name': 'AVCO',
            'property_cost_method': 'average',
            'property_valuation': 'real_time',
        })
        size_attribute = self.env['product.attribute'].create({'name': 'Size'})
        self.env['product.attribute.value'].create([{
            'name': name,
            'attribute_id': size_attribute.id
        } for name in ('S', 'M', 'L')])
        product_template = self.env['product.template'].create({
            'name': "Lovely product",
            'is_storable': True,
        })
        attribute_lines = self.env['product.template.attribute.line'].create({
            'product_tmpl_id': product_template.id,
            'attribute_id': size_attribute.id,
            'value_ids': [Command.set(size_attribute.value_ids.ids)]
        })
        self.assertEqual(product_template.product_variant_count, 3)
        c1, c2, c3, c4, c5, c6 = self.env['product.product'].create([
            {
                'name': f'Comp {i + 1}',
                'categ_id': avco_category.id,
            } for i in range(6)
        ])
        self.env['mrp.bom'].create({
            'product_tmpl_id': product_template.id,
            'product_uom_id': product_template.uom_id.id,
            'product_qty': 1.0,
            'type': 'phantom',
            'bom_line_ids': [
                Command.create({'product_id': c1.id, 'product_qty': 1, 'cost_share': 25, 'bom_product_template_attribute_value_ids': [Command.link(attribute_lines[0].product_template_value_ids[0].id)]}),  # S size
                Command.create({'product_id': c2.id, 'product_qty': 1, 'cost_share': 75, 'bom_product_template_attribute_value_ids': [Command.link(attribute_lines[0].product_template_value_ids[0].id)]}),  # S size
                Command.create({'product_id': c3.id, 'product_qty': 1, 'cost_share': 100, 'bom_product_template_attribute_value_ids': [Command.link(attribute_lines[0].product_template_value_ids[1].id)]}),  # M size
                Command.create({'product_id': c4.id, 'product_qty': 1, 'cost_share': 0, 'bom_product_template_attribute_value_ids': [Command.link(attribute_lines[0].product_template_value_ids[2].id)]}),  # L sizes
                Command.create({'product_id': c5.id, 'product_qty': 1, 'cost_share': 0}),  # All sizes
                Command.create({'product_id': c6.id, 'product_qty': 0, 'cost_share': 100}),  # All sizes
            ]
        })
        # Purchase one variant for each sizes
        vendor = self.env['res.partner'].create({'name': 'Super vendor'})
        purchase_order = self.env['purchase.order'].create({
            'partner_id': vendor.id,
            'order_line': [
                Command.create({'product_id': variant.id, 'product_qty': 1, 'price_unit': 1000}) for variant in product_template.product_variant_ids
            ],
        })
        purchase_order.button_confirm()

        self.assertEqual(sum(purchase_order.order_line.move_ids.mapped('cost_share')), 300.0, 'There are 3 lines and each line should be associated with a total cost_share of 100%')
        self.assertRecordValues(purchase_order.order_line.move_ids.sorted(lambda m: m.product_id.id), [
            {'product_id': c1.id, 'cost_share': 25.0},
            {'product_id': c2.id, 'cost_share': 75.0},
            {'product_id': c3.id, 'cost_share': 100.0},
            {'product_id': c4.id, 'cost_share': 50.0},
            {'product_id': c5.id, 'cost_share': 0.0},
            {'product_id': c5.id, 'cost_share': 0.0},
            {'product_id': c5.id, 'cost_share': 50.0},
            {'product_id': c6.id, 'cost_share': 0.0},
            {'product_id': c6.id, 'cost_share': 0.0},
            {'product_id': c6.id, 'cost_share': 0.0},
        ])

        receipt = purchase_order.picking_ids
        receipt.button_validate()

        self.assertRecordValues(receipt.move_ids.sorted(lambda m: (m.purchase_line_id.product_id.id, m.product_id.id)), [
            # S attribute
            {'product_id': c1.id, 'value': 250.0},
            {'product_id': c2.id, 'value': 750.0},
            {'product_id': c5.id, 'value': 0.0},
            {'product_id': c6.id, 'value': 0.0},

            # M attribute
            {'product_id': c3.id, 'value': 1000.0},
            {'product_id': c5.id, 'value': 0.0},
            {'product_id': c6.id, 'value': 0.0},

            # L attribute - Cost share 0% automatically splitted
            {'product_id': c4.id, 'value': 500.0},
            {'product_id': c5.id, 'value': 500.0},
            {'product_id': c6.id, 'value': 0.0},
        ])

    def test_kit_components_cost_distribution(self):
        """
        Test that the cost of a kit without set cost_share is equidistributed among component moves
        and that the associated rounding error introduced by this process is handled at closing.
        """
        kit, *components = self.env['product.product'].create([{
            'name': 'Product %s' % i,
            'is_storable': True,
            'categ_id': self.category_avco_auto.id,
        } for i in range(7)])
        self.env['mrp.bom'].create([{
            'product_tmpl_id': kit.product_tmpl_id.id,
            'type': 'phantom',
            'bom_line_ids': [
                *[Command.create({'product_id': p.id}) for p in components],
            ],
        }])

        kit_price = 100
        purchase_order = self.env['purchase.order'].create({
            'partner_id': self.vendor.id,
            'order_line': [Command.create({
                'product_id': kit.id,
                'product_qty': 1,
                'price_unit': kit_price,
            })],
        })
        purchase_order.button_confirm()
        receipt = purchase_order.picking_ids
        receipt.button_validate()
        # Check that the monetary value of each component move is set to 16.67 ~ 100/6
        # Even if the total value is therefore of 100.02 rather than 100
        self.assertRecordValues(receipt.move_ids, [
            {'value': val} for val in (16.67, 16.67, 16.67, 16.67, 16.67, 16.67)
        ])

        # Upload the associated bill and process the valuation closing
        self._create_bill(kit, 1, 100)
        correction_data = receipt.move_ids.company_id.action_close_stock_valuation()
        # Check that correction data's counter balance the move values rounding issue
        closing_move = self.env['account.move'].browse(correction_data['res_id'])
        valuation_aml = closing_move.line_ids.filtered(lambda l: l.account_id == self.account_stock_valuation)
        variation_aml = closing_move.line_ids.filtered(lambda l: l.account_id == self.account_stock_variation)
        self.assertRecordValues(valuation_aml | variation_aml, [
            {'account_id': self.account_stock_valuation.id, 'debit': 0.02, 'credit': 0},
            {'account_id': self.account_stock_variation.id, 'debit': 0, 'credit': 0.02},
        ])

    def test_kit_components_value_with_partial_bills(self):
        """
        Buy 3 kits, receive 2 and bill 1, then receive 1 and bill 2: the unbilled components keep
        the purchase price and each bill values only its own kits.
        """
        kit, component01, component02 = self.env['product.product'].create([{
            'name': name,
            'categ_id': self.category_avco_auto.id,
        } for name in ('Kit', 'Component 01', 'Component 02')])
        self.env['mrp.bom'].create({
            'product_tmpl_id': kit.product_tmpl_id.id,
            'type': 'phantom',
            'bom_line_ids': [Command.create({'product_id': component.id}) for component in (component01, component02)],
        })
        purchase_order = self.env['purchase.order'].create({
            'partner_id': self.vendor.id,
            'order_line': [Command.create({'product_id': kit.id, 'product_qty': 3, 'price_unit': 100})],
        })
        purchase_order.button_confirm()
        receipt = purchase_order.picking_ids
        receipt.move_ids.quantity = 2
        Form.from_action(self.env, receipt.button_validate()).save().process()
        bill_form = Form(self.env['account.move'].browse(purchase_order.action_create_invoice()['res_id']))
        bill_form.invoice_date = Date.today()
        with bill_form.invoice_line_ids.edit(0) as line_form:
            line_form.quantity = 1
        bill_form.save().action_post()
        self.assertRecordValues(receipt.move_ids, [{'value': 100.0}, {'value': 100.0}])

        receipt.backorder_ids.button_validate()
        bill = self.env['account.move'].browse(purchase_order.action_create_invoice()['res_id'])
        bill.invoice_date = Date.today()
        bill.action_post()
        self.assertRecordValues(purchase_order.order_line.move_ids.sorted('id'), [
            {'quantity': 2.0, 'value': 100.0},
            {'quantity': 2.0, 'value': 100.0},
            {'quantity': 1.0, 'value': 50.0},
            {'quantity': 1.0, 'value': 50.0},
        ])

    def test_kit_components_cost_share_with_increased_purchase_qty(self):
        """
        Buy 1 kit containing a component directly, a sub-kit and a kit with the same sub-kit,
        increase the quantity to 2 then 3 on the confirmed purchase order and receive it: the
        component moves keep the cost share of one kit.
        """
        kit, kit_b, sub_kit, component01, component02 = self.env['product.product'].create([{
            'name': name,
            'categ_id': self.category_avco_auto.id,
        } for name in ('Kit', 'Kit B', 'Sub-kit', 'Component 01', 'Component 02')])
        self.env['mrp.bom'].create([{
            'product_tmpl_id': kit.product_tmpl_id.id,
            'type': 'phantom',
            'bom_line_ids': [
                Command.create({'product_id': component02.id, 'cost_share': 40}),
                Command.create({'product_id': sub_kit.id, 'cost_share': 20}),
                Command.create({'product_id': kit_b.id, 'cost_share': 40}),
            ],
        }, {
            'product_tmpl_id': kit_b.product_tmpl_id.id,
            'type': 'phantom',
            'bom_line_ids': [Command.create({'product_id': product.id}) for product in (sub_kit, component01)],
        }, {
            'product_tmpl_id': sub_kit.product_tmpl_id.id,
            'type': 'phantom',
            'bom_line_ids': [Command.create({'product_id': component01.id})],
        }])
        purchase_order = self.env['purchase.order'].create({
            'partner_id': self.vendor.id,
            'order_line': [Command.create({'product_id': kit.id, 'product_qty': 1, 'price_unit': 100})],
        })
        purchase_order.button_confirm()
        for product_qty in (2, 3):
            with Form(purchase_order) as purchase_order_form:
                with purchase_order_form.order_line.edit(0) as line_form:
                    line_form.product_qty = product_qty

        receipt = purchase_order.picking_ids
        receipt.button_validate()
        self.assertRecordValues(receipt.move_ids.sorted('id'), [
            {'product_id': component02.id, 'quantity': 3.0, 'cost_share': 40.0, 'value': 120.0},
            {'product_id': component01.id, 'quantity': 4.0, 'cost_share': 40.0, 'value': 80.0},  # Sub-kit twice
            {'product_id': component01.id, 'quantity': 3.0, 'cost_share': 20.0, 'value': 60.0},
            {'product_id': component01.id, 'quantity': 2.0, 'cost_share': 40.0, 'value': 40.0},  # Sub-kit twice
        ])

    def test_kit_same_component_on_two_bom_lines_value_from_bill(self):
        """
        Buy a kit containing a component directly and through a sub-kit, then bill it at twice the
        price: each component move gets its own part of the bill.
        """
        kit, sub_kit, component01, component02 = self.env['product.product'].create([{
            'name': name,
            'categ_id': self.category_avco_auto.id,
        } for name in ('Kit', 'Sub-kit', 'Component 01', 'Component 02')])
        self.env['mrp.bom'].create([{
            'product_tmpl_id': kit.product_tmpl_id.id,
            'type': 'phantom',
            'bom_line_ids': [Command.create({'product_id': product.id}) for product in (component01, sub_kit)],
        }, {
            'product_tmpl_id': sub_kit.product_tmpl_id.id,
            'type': 'phantom',
            'bom_line_ids': [Command.create({'product_id': component.id}) for component in (component01, component02)],
        }])
        purchase_order = self.env['purchase.order'].create({
            'partner_id': self.vendor.id,
            'order_line': [Command.create({'product_id': kit.id, 'product_qty': 1, 'price_unit': 100})],
        })
        purchase_order.button_confirm()
        receipt = purchase_order.picking_ids
        receipt.button_validate()
        bill_form = Form(self.env['account.move'].browse(purchase_order.action_create_invoice()['res_id']))
        bill_form.invoice_date = Date.today()
        with bill_form.invoice_line_ids.edit(0) as line_form:
            line_form.price_unit = 200
        bill_form.save().action_post()
        self.assertRecordValues(receipt.move_ids, [
            {'product_id': component01.id, 'cost_share': 50.0, 'value': 100.0},
            {'product_id': component01.id, 'cost_share': 25.0, 'value': 50.0},
            {'product_id': component02.id, 'cost_share': 25.0, 'value': 50.0},
        ])
