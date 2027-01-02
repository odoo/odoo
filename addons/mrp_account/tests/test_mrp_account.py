# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import timedelta
from freezegun import freeze_time

from odoo.addons.mrp.tests.common import TestMrpCommon
from odoo.addons.mrp_account.tests.common import TestBomPriceCommon, TestBomPriceOperationCommon
from odoo.tests import Form, tagged
from odoo.tests.common import new_test_user
from odoo.tools import float_compare, float_round
from odoo import Command, fields


class TestMrpAccount(TestBomPriceCommon, TestMrpCommon):

    _test_user_groups = (
        'mrp.group_mrp_user',  # subject: manufacturing orders (create/confirm/produce/unbuild)
        'account.group_account_invoice',  # subject: stock valuation journal entries asserted by the tests
    )

    _test_user_name = 'Test User'

    def test_00_production_order_with_accounting(self):
        # Inventory Product Table
        quants = self.env['stock.quant'].with_context(inventory_mode=True).create([{
            'product_id': self.leg.id,
            'inventory_quantity': 20,
            'location_id': self.stock_location.id,
        }, {
            'product_id': self.glass.id,
            'inventory_quantity': 20,
            'location_id': self.stock_location.id,
        }, {
            'product_id': self.screw.id,
            'inventory_quantity': 200000,
            'location_id': self.stock_location.id,
        }])
        quants.action_apply_inventory()

        production_table_form = Form(self.env['mrp.production'])
        production_table_form.product_id = self.dining_table
        production_table_form.bom_id = self.bom_1
        production_table_form.product_qty = 1
        production_table = production_table_form.save()

        production_table.extra_cost = 20
        production_table.action_confirm()

        mo_form = Form(production_table)
        mo_form.qty_producing = 1
        production_table = mo_form.save()
        production_table.button_mark_done()
        move_value = production_table.move_finished_ids.filtered(lambda x: x.state == "done").value

        # 1 table head at 468.75 + 4 table leg at 25 + 1 glass at 100 + 5 screw at 10 + 1*20 (extra cost)
        self.assertEqual(move_value, 738.75, 'Thing should have the correct price')

    def test_compute_price_byproduct_apply_on_variants(self):
        """ Only the by-products that apply to the variant should reduce its cost. """
        self.product_1.sudo().standard_price = 100  # setup master-data
        self.product_7_template.sudo().bom_ids = [Command.create({  # setup master-data
            'bom_line_ids': [Command.create({'product_id': self.product_1.id, 'product_qty': 1})],
            'byproduct_ids': [
                Command.create({
                    'product_id': self.product_2.id,
                    'product_qty': 1,
                    'cost_share': 40,
                    'bom_product_template_attribute_value_ids': [Command.set(self.product_7_attr1_v1.ids)],
                }),
                Command.create({
                    'product_id': self.product_3.id,
                    'product_qty': 1,
                    'cost_share': 10,
                    'bom_product_template_attribute_value_ids': [Command.set(self.product_7_attr1_v2.ids)],
                }),
            ],
        })]
        self.product_7_1.sudo().button_bom_cost()
        self.product_7_2.sudo().button_bom_cost()
        self.assertEqual(self.product_7_1.standard_price, 60)
        self.assertEqual(self.product_7_2.standard_price, 90)

    def test_stock_user_without_account_permissions_can_create_bom(self):
        mrp_manager = new_test_user(
            self.env['res.users'].sudo().env, 'temp_mrp_manager', 'mrp.group_mrp_manager,product.group_product_variant',  # setup master-data: user creation
        )

        bom_form = Form(self.env['mrp.bom'].with_user(mrp_manager))
        bom_form.product_id = self.dining_table

    def test_mrp_manager_without_account_permissions_can_duplicate_mo(self):
        mrp_manager = new_test_user(
            self.env['res.users'].sudo().env, 'temp_mrp_manager', 'mrp.group_mrp_manager,product.group_product_variant',  # setup master-data: user creation
        )
        self.assertTrue(self._create_mo(self.bom_1, 1).with_user(mrp_manager).copy())

    def test_two_productions_unbuild_one_sell_other_fifo(self):
        """ Unbuild orders, when supplied with a specific MO record, should restrict their value
        consumption to moves originating from that MO record.
        """
        mo_1 = self._create_mo(self.bom_1, 1)
        mo_1.action_confirm()
        mo_1.action_assign()
        mo_1.button_mark_done()
        self.assertRecordValues(
            self.env['stock.move'].search([('product_id', '=', self.dining_table.id)]),
            # MO_1
            [{'remaining_qty': 1.0, 'value': 718.75}],
        )

        self.plywood_sheet.sudo().standard_price = 400  # setup master-data
        mo_2 = self._create_mo(self.bom_1, 1)
        mo_2.action_confirm()
        mo_2.action_assign()
        mo_2.button_mark_done()
        self.assertRecordValues(
            self.env['stock.move'].search([('product_id', '=', self.dining_table.id)]),
            [
                {'remaining_qty': 1.0, 'value': 718.75},
                # MO_2 new value to reflect change of component's `standard_price`
                {'remaining_qty': 1.0, 'value': 918.75},
            ],
        )
        unbuild_form = Form(self.env['mrp.unbuild'])
        unbuild_form.product_id = self.dining_table
        unbuild_form.bom_id = self.bom_1
        unbuild_form.product_qty = 1
        unbuild_form.mo_id = mo_2
        unbuild_order = unbuild_form.save()
        unbuild_order.action_unbuild()
        self.assertRecordValues(
            self.env['stock.move'].search([('product_id', '=', self.dining_table.id)]),
            [
                {'remaining_qty': 0.0, 'value': 718.75, 'quantity': 1.0},
                {'remaining_qty': 1.0, 'value': 918.75, 'quantity': 1.0},
                {'remaining_qty': 0.0, 'value': -718.75, 'quantity': 1.0},
            ],
        )
        self._make_out_move(self.dining_table, 1)
        self.assertRecordValues(
            self.env['stock.move'].search([('product_id', '=', self.dining_table.id)]),
            [
                {'remaining_qty': 0.0, 'value': 718.75, 'quantity': 1.0},
                {'remaining_qty': 0.0, 'value': 918.75, 'quantity': 1.0},
                {'remaining_qty': 0.0, 'value': -718.75, 'quantity': 1.0},
                {'remaining_qty': 0.0, 'value': -918.75, 'quantity': 1.0},
            ],
        )

    def test_unbuild_account_00(self):
        """Test when after unbuild, the journal entries are the reversal of the
        journal entries created when produce the product.
        """
        # build
        production = self._create_mo(self.bom_1, 1)
        production.button_mark_done()

        # finished product move
        productA_debit_line = self.env['account.move.line'].search([('product_id', '=', self.dining_table.id), ('credit', '=', 0)])
        productA_credit_line = self.env['account.move.line'].search([('product_id', '=', self.dining_table.id), ('debit', '=', 0)])
        self.assertEqual(productA_debit_line.account_id, self.account_stock_valuation)
        self.assertEqual(productA_credit_line.account_id, self.account_production)
        # one of component move
        productB_debit_line = self.env['account.move.line'].search([('product_id', '=', self.glass.id), ('credit', '=', 0)])
        productB_credit_line = self.env['account.move.line'].search([('product_id', '=', self.glass.id), ('debit', '=', 0)])
        self.assertEqual(productB_debit_line.account_id, self.account_production)
        self.assertEqual(productB_credit_line.account_id, self.account_stock_valuation)

        # unbuild
        Form.from_action(self.env, production.button_unbuild()).save().action_validate()

        # finished product move
        productA_debit_line = self.env['account.move.line'].search([
            ('product_id', '=', self.dining_table.id),
            ('credit', '=', 0),
            ('name', 'ilike', 'UB'),
        ])
        productA_credit_line = self.env['account.move.line'].search([
            ('product_id', '=', self.dining_table.id),
            ('debit', '=', 0),
            ('name', 'ilike', 'UB'),
        ])
        self.assertEqual(productA_debit_line.account_id, self.account_production)
        self.assertEqual(productA_credit_line.account_id, self.account_stock_valuation)
        # component move
        productB_debit_line = self.env['account.move.line'].search([
            ('product_id', '=', self.glass.id),
            ('credit', '=', 0),
            ('name', 'ilike', 'UB'),
        ])
        productB_credit_line = self.env['account.move.line'].search([
            ('product_id', '=', self.glass.id),
            ('debit', '=', 0),
            ('name', 'ilike', 'UB'),
        ])
        self.assertEqual(productB_debit_line.account_id, self.account_stock_valuation)
        self.assertEqual(productB_credit_line.account_id, self.account_production)

    def test_cost_of_production_account_follows_inventory_valuation(self):
        """ The company Cost of Production account is prefilled when switching to
        perpetual valuation and emptied when switching back to periodic. """
        company = self.company.sudo()  # setup master-data
        default_account = self.env['account.chart.template'].with_company(company).ref('cost_of_production')
        custom_account = self.env['account.account'].sudo().create({
            'name': 'Custom Cost of Production',
            'code': '100103',
            'account_type': 'asset_current',
        })

        company.inventory_valuation = 'periodic'
        self.assertFalse(company.account_cost_of_production_account_id)

        company.inventory_valuation = 'real_time'
        self.assertEqual(company.account_cost_of_production_account_id, default_account)

        # A custom account is kept as long as the valuation doesn't change
        company.account_cost_of_production_account_id = custom_account
        company.inventory_valuation = 'real_time'
        self.assertEqual(company.account_cost_of_production_account_id, custom_account)

        company.inventory_valuation = 'periodic'
        self.assertFalse(company.account_cost_of_production_account_id)

        # Writing both at once respects the given account
        company.write({'inventory_valuation': 'real_time', 'account_cost_of_production_account_id': custom_account.id})
        self.assertEqual(company.account_cost_of_production_account_id, custom_account)

    def test_cost_of_production_account_location_priority(self):
        """ Production locations without a valuation account fall back on the
        company Cost of Production account, the location account has priority. """
        company_account = self.env['account.account'].sudo().create({
            'name': 'Company Cost of Production',
            'code': '100104',
            'account_type': 'asset_current',
        })
        self.company.sudo().account_cost_of_production_account_id = company_account  # setup master-data
        production_locations = self.env['stock.location'].sudo().search([
            ('usage', '=', 'production'), ('company_id', '=', self.company.id),
        ])

        # Location account set: it takes priority over the company one
        production = self._create_mo(self.bom_1, 1)
        production.button_mark_done()
        finished_aml = production.move_finished_ids.account_move_id.line_ids
        self.assertIn(self.account_production, finished_aml.account_id)
        self.assertNotIn(company_account, finished_aml.account_id)

        # No location account: the company one is used
        production_locations.valuation_account_id = False
        production = self._create_mo(self.bom_1, 1)
        production.button_mark_done()
        finished_aml = production.move_finished_ids.account_move_id.line_ids
        component_aml = production.move_raw_ids.account_move_id.line_ids
        self.assertIn(company_account, finished_aml.account_id)
        self.assertNotIn(self.account_production, finished_aml.account_id)
        self.assertIn(company_account, component_aml.account_id)

        # And the stock valuation report shows the Cost of Production section
        report_data = self.env['account.stock.valuation.report']._get_report_data(date=fields.Datetime.now())
        self.assertIn('cost_of_production', report_data)

    def test_mrp_user_without_account_permissions_can_create_bom(self):
        mrp_user = new_test_user(self.env['res.users'].sudo().env, 'temp_mrp_user', 'mrp.group_mrp_user')  # setup master-data: user creation
        mo_1 = self._create_mo(self.bom_1, 1)
        with freeze_time(fields.Datetime.now() - timedelta(days=2), auto_tick_seconds=1):
            mo_1.with_user(mrp_user).button_mark_done()

        # Value change on a locked entry by a non-accounting user creates a correction entry
        self.env.company.sudo().fiscalyear_lock_date = fields.Date.today() - timedelta(days=1)  # setup master-data
        mo_1.move_finished_ids.value += 10
        mo_1.move_finished_ids.with_user(mrp_user)._update_accounting_entries()
        self.assertEqual(sum(mo_1.move_finished_ids.sudo().invoice_line_ids.mapped('debit')), mo_1.move_finished_ids.value)

    def test_delivery_validate_after_product_converted_to_kit(self):
        """
        Create a delivery for a product, make the product a kit then
        validate it.
        """
        self.env['stock.quant']._update_available_quantity(self.dining_table, self.stock_location, 1)
        self.screw.sudo().categ_id = self.category_avco_auto  # setup master-data
        self.stock_location.sudo().valuation_account_id = self.account_production  # setup master-data
        delivery = self.env['stock.picking'].create({
            'location_id': self.stock_location.id,
            'location_dest_id': self.customer_location.id,
            'picking_type_id': self.picking_type_out.id,
            'move_ids': [Command.create({
                'product_id': self.dining_table.id,
                'product_uom_qty': 1,
                'location_id': self.stock_location.id,
                'location_dest_id': self.customer_location.id,
            })],
        })
        delivery.action_confirm()
        self.bom_1.sudo().bom_line_ids = self.bom_1.bom_line_ids[1]  # setup master-data
        self.bom_1.sudo().type = 'phantom'  # setup master-data
        self.dining_table.invalidate_recordset()
        delivery.button_validate()
        self.assertEqual(delivery.move_ids.product_id, self.bom_1.bom_line_ids.product_id)
        self.assertEqual(delivery.state, 'assigned')
        # Needs to validate the delivery twice
        delivery.move_ids.quantity = 5
        delivery.button_validate()
        self.assertEqual(delivery.move_ids.product_id, self.bom_1.bom_line_ids.product_id)
        self.assertEqual(delivery.state, 'done')
        product_aml = self.env['account.move.line'].search([('product_id', '=', self.dining_table.id)])
        comp_aml = self.env['account.move.line'].search([('product_id', '=', self.screw.id)], order='debit')
        self.assertEqual(len(product_aml), 0)
        self.assertRecordValues(comp_aml, [
            {'debit':  0.0, 'credit':  50.0},
            {'debit':  50.0, 'credit':  0.0},
        ])

    def test_bom_and_mo_overview_extra_cost_with_byproduct(self):
        """ Test that BoM and MO overviews split the extra cost between the finished
        product and by-products according to their configured cost shares.
        """
        self.bom_2.sudo().write({
            'type': 'normal',
            'extra_cost': 100,
            'byproduct_ids': [Command.create({
                'product_id': self.screw.id,
                'cost_share': 20,
            })],
        })
        # Total cost including extra cost is 5725, split 80/20 between the finished product and by-product.
        bom_data = self.env['report.mrp.report_bom_structure']._get_report_data(self.bom_2.id)['lines']
        self.assertEqual(bom_data['bom_cost'], 4580)
        self.assertEqual(bom_data['byproducts'][0]['bom_cost'], 1145)

        mo = self._create_mo(self.bom_2, 1)
        mo.button_mark_done()
        mo_data = self.env['report.mrp.report_mo_overview'].get_report_values(mo.id)['data']
        self.assertEqual(mo_data['summary']['mo_cost'], 4580)
        self.assertEqual(mo_data['extras']['total_mo_cost'], 5725)
        self.assertEqual(mo_data['byproducts']['summary']['mo_cost'], 1145)

    def test_compute_price_from_bom_extra_cost_per_unit(self):
        """ The BoM extra cost is a cost per manufactured unit: computing the product
        cost from a BoM producing several units must add it once per unit, like the
        manufacturing order valuation does. """
        product = self._create_product('Batch Product', 0, quantity=0, category=self.category_fifo_auto)
        bom = self.Bom.sudo().create({
            'product_id': product.id,
            'product_tmpl_id': product.product_tmpl_id.id,
            'product_qty': 10,
            'type': 'normal',
            'extra_cost': 5,
            'bom_line_ids': [Command.create({'product_id': self.screw.id, 'product_qty': 10})],
        })
        # 10 screws at 10 for 10 units + 5 of extra cost per unit -> 15 per unit
        product.sudo().button_bom_cost()
        self.assertEqual(product.standard_price, 15)

        mo = self._create_mo(bom, 10)
        mo.button_mark_done()
        self.assertEqual(mo.move_finished_ids.value, 150)

    def test_mo_overview_comp_different_uom(self):
        """ Test that the overview takes into account the uom of the component in the price computation
        """
        self.screw.sudo().uom_id = self.env.ref('uom.product_uom_pack_6')  # setup master-data
        self.bom_1.sudo().bom_line_ids.filtered(lambda l: l.product_id == self.screw).uom_id = self.env.ref('uom.product_uom_unit')  # setup master-data
        mo = self._create_mo(self.bom_1, 1)
        overview_values = self.env['report.mrp.report_mo_overview'].get_report_values(mo.id)
        self.assertEqual(round(overview_values['data']['summary']['mo_cost'], 2), 677.08, "718.75 - 50 + 50/6")
        mo.button_mark_done()
        overview_values = self.env['report.mrp.report_mo_overview'].get_report_values(mo.id)
        self.assertEqual(round(overview_values['data']['summary']['mo_cost'], 2), 677.08)

    def test_mo_overview_unit_cost_extra_component_after_unlock(self):
        """When a component is added to an unlocked done MO, its move must be correctly
        valued and its unit_cost in the overview must reflect the product's standard_price.
        """
        extra_product = self.product
        mo = self._create_mo(self.bom_1, 1)
        mo.button_mark_done()
        self.assertEqual(mo.state, 'done')

        mo.action_toggle_is_locked()

        overview_before = self.env['report.mrp.report_mo_overview'].get_report_values(mo.id)
        mo_cost_before = overview_before['data']['summary']['mo_cost']

        extra_move = self.env['stock.move'].create({
            'product_id': extra_product.id,
            'uom_id': extra_product.uom_id.id,
            'quantity': 1.0,
            'location_id': self.stock_location.id,
            'location_dest_id': self.prod_location.id,
            'raw_material_production_id': mo.id,
            'additional': True,
            'state': 'done',
        })
        self.assertEqual(extra_move.value, -extra_product.standard_price, "extra move must be valued at standard_price * qty")

        overview_after = self.env['report.mrp.report_mo_overview'].get_report_values(mo.id)
        mo_cost_after = overview_after['data']['summary']['mo_cost']
        self.assertAlmostEqual(mo_cost_after, mo_cost_before + extra_product.standard_price, places=2,
            msg="mo_cost must increase by the extra component's standard_price")
        components = overview_after['data']['components']
        extra_comp = next((c for c in components if c['summary']['product_id'] == extra_product.id), None)
        self.assertIsNotNone(extra_comp, "Extra component should appear in the overview")
        self.assertEqual(extra_comp['summary']['unit_cost'], extra_product.standard_price)

    def test_stock_valuation_report_cost_of_production_past_date(self):
        date_before = fields.Datetime.now() - timedelta(days=1)

        mo = self._create_mo(self.bom_1, 1)
        mo.button_mark_done()

        report = self.env['account.stock.valuation.report']
        report_data_before = report._get_report_data(date=date_before)

        cost_before = report_data_before.get('cost_of_production', {}).get('value', 0)
        self.assertEqual(cost_before, 0)

        report_data_after = report._get_report_data(date=fields.Datetime.now())
        cost_after = report_data_after.get('cost_of_production', {}).get('value', 0)
        self.assertNotEqual(cost_after, 0)

    def test_merge_then_qty_change_avco_prices_finished_moves(self):
        """ Same scenario as mrp's test_merge_then_qty_change_no_double_production
        but with an AVCO product: an order left with two finished moves for its
        product must allocate its production cost across both moves."""
        mo, _bom, product, component_1, component_2 = self.generate_mo(qty_final=30, qty_base_1=1, qty_base_2=1)
        # AVCO so that the production cost values the finished moves.
        product.categ_id = self.category_avco  # setup master-data
        self.assertEqual(product.cost_method, 'average')
        # 1 x component_1 + 1 x component_2 = 17.50 per produced unit.
        component_1.standard_price = 10
        component_2.standard_price = 7.5

        productions = mo._split_productions({mo: [10, 10, 10]})
        sibling_mo = productions[2]
        productions[:2].action_merge()

        # Create a move to simulate a MTO Manufacturing
        # so the qty change copies the finished move (-> 2 moves)
        sibling_mo.move_finished_ids.move_dest_ids = self.env['stock.move'].create({
            'product_id': product.id,
            'uom_id': product.uom_id.id,
            'location_id': sibling_mo.location_dest_id.id,
            'location_dest_id': self.env.ref('stock.stock_location_customers').id,
        })
        self.env['change.production.qty'].create({'mo_id': sibling_mo.id, 'product_qty': 15}).change_prod_qty()
        sibling_mo.qty_producing = 15
        sibling_mo._set_qty_producing()
        sibling_mo.button_mark_done()

        finished_moves = sibling_mo.move_finished_ids.filtered(lambda m: m.product_id == product)
        self.assertEqual(sibling_mo.state, 'done')
        self.assertEqual(sum(finished_moves.mapped('quantity')), 15.0)
        # Both finished moves must carry the same, correct unit valuation.
        self.assertEqual([move._get_price_unit() for move in finished_moves], [17.50, 17.50])

    def test_finished_product_cannot_be_own_byproduct(self):
        """ A duplicate stock move for the MO's own finished product on `move_finished_ids`
        must not crash the MO Overview report: it must still compute a unit cost.
        """
        mo = self._create_mo(self.bom_1, 1)
        mo.button_mark_done()
        mo.action_toggle_is_locked()
        self.assertEqual(mo.state, 'done')
        self.env['stock.move'].create({
            'product_id': mo.product_id.id,
            'uom_id': mo.product_id.uom_id.id,
            'quantity': 1.0,
            'location_id': mo.production_location_id.id,
            'location_dest_id': mo.location_dest_id.id,
            'production_id': mo.id,
        })
        self.assertEqual(len(mo.move_finished_ids.filtered(lambda m: m.product_id == mo.product_id)), 2)
        overview = self.env['report.mrp.report_mo_overview'].get_report_values(mo.id)
        self.assertEqual(overview['data']['summary']['unit_cost'], 718.75)


class TestMrpAccountWorkorder(TestBomPriceOperationCommon):

    _test_user_groups = (
        'mrp.group_mrp_user',  # subject: manufacturing orders with work orders
        'mrp.group_mrp_routings',  # subject: work order / routing operations and their labor cost
        'account.group_account_invoice',  # subject: labor/valuation journal entries asserted by the tests
        'account.group_account_manager',  # subject: mrp.account.wip.accounting wizard (test_wip_accounting_00)
        'product.group_product_manager',  # subject: button_bom_cost/action_bom_cost recompute product standard_price
    )

    _test_user_name = 'Test User'

    def test_01_compute_price_operation_cost(self):
        self.assertEqual(self.dining_table.standard_price, 1000, "Initial price of the Product should be 1000")
        self.dining_table.button_bom_cost()
        # Total cost of Dining Table = (550) + Total cost of operations (321.25) = 871.25
        # byproduct have 1%+12% of cost share so the final cost is 757.99
        self.assertEqual(float_round(self.dining_table.standard_price, precision_digits=2), 757.99)
        self.Product.browse([self.dining_table.id, self.table_head.id]).action_bom_cost()
        # Total cost of Dining Table = (718.75) + Total cost of all operations (321.25 + 25.52) = 1065.52
        # byproduct have 1%+12% of cost share so the final cost is 927
        self.assertEqual(float_compare(self.dining_table.standard_price, 927, precision_digits=2), 0)

    def test_labor_cost_posting_is_not_rounded_incorrectly(self):
        """ Test to ensure that labor costs are posted accurately without rounding errors."""
        # Build
        self.glass.qty_available = 1
        self.workcenter.sudo().costs_hour = 0.01  # setup master-data
        production = self._create_mo(self.bom_1, 1)
        production.qty_producing = 1
        workorder = production.workorder_ids
        workorder.duration = 30.2
        workorder.time_ids.write({'duration': 30.2})

        production.move_raw_ids.picked = True
        production.button_mark_done()

        self.assertEqual(production.workorder_ids.mapped('time_ids').mapped('account_move_line_id').mapped('credit'), [
            0.06,
        ])

    def test_reset_to_progress_unlinks_journal_entries(self):
        """Setting a validated MO back to progress unlinks the posted stock and labour journal entries
        """
        self.glass.qty_available = 1
        mo = self._create_mo(self.bom_1, 1)
        workorder = mo.workorder_ids
        workorder.duration = 30.2
        workorder.time_ids.write({'duration': 30.2})
        mo.move_raw_ids.picked = True
        mo.button_mark_done()
        self.assertEqual(mo.state, 'done')

        # stock journal entries
        done_moves = (mo.move_raw_ids | mo.move_finished_ids).filtered(lambda m: m.state == 'done')
        stock_jes = done_moves.account_move_id
        self.assertTrue(stock_jes, "producing must post stock journal entries")
        self.assertTrue(all(je.state == 'posted' for je in stock_jes))

        # production journal entries
        production_je = mo.workorder_ids.time_ids.account_move_line_id.move_id
        self.assertTrue(production_je, "producing must post a labour journal entry")
        self.assertEqual(production_je.state, 'posted')

        mo.action_reset_to_progress()
        # state should be to_close since workorders are already done
        self.assertEqual(mo.state, 'to_close')

        # stock and labour journal entries are unlinked
        self.assertFalse(stock_jes.exists(), "stock journal entries should be unlinked on reset")
        self.assertFalse(production_je.exists(), "labour journal entry should be unlinked on reset")

    def test_02_compute_byproduct_price(self):
        """Test BoM cost when byproducts with cost share"""

        self.assertEqual(self.dining_table.standard_price, 1000, "Initial price of the Product should be 1000")
        self.assertEqual(self.scrap_wood.standard_price, 30, "Initial price of the By-Product should be 30")
        # bom price is 871.25. Byproduct cost share is 12%+1% = 13% -> 113.26 for 8+12 units -> 5.66
        self.scrap_wood.button_bom_cost()
        self.assertAlmostEqual(self.scrap_wood.standard_price, 5.663125, "After computing price from BoM price should be 20.63")

    def test_wip_accounting_00(self):
        """ Test that posting a WIP accounting entry works as expected.
        WIP MO = MO with some time completed on WOs and/or 'consumed' components.
        Components are valued on their picked quantities, or on their reserved
        quantities when none of the MO's components is picked.
        """
        self.glass.qty_available = 2
        mo = self._create_mo(self.bom_1, 1, confirm=False)
        mo.move_raw_ids.workorder_id = mo.workorder_ids[0]

        # post a WIP for an invalid MO, i.e. draft/cancelled/done results in a "Manual Entry"
        wizard = Form(self.env['mrp.account.wip.accounting'].with_context({'active_ids': [mo.id]}))
        wizard.save().confirm()
        wip_manual_entry1 = self.env['account.move'].search([('ref', 'ilike', 'WIP - Manual Entry')])
        self.assertEqual(len(wip_manual_entry1), 2, "Should be 2 journal entries: 1 for the WIP accounting + 1 for its reversal")
        self.assertEqual(wip_manual_entry1[0].wip_production_count, 0, "Non-WIP MOs shouldn't be linked to manual entry")
        self.assertEqual(len(wip_manual_entry1.line_ids), 6, "Should be 3 lines per journal entry: 1 for 'Component Value', 1 for '(WO) overhead', 1 for WIP")
        self.assertRecordValues(wip_manual_entry1.line_ids, [
            {'account_id': self.account_stock_valuation.id, 'debit': 0.0, 'credit': 0.0},
            {'account_id': self.env.company.account_production_wip_overhead_account_id.id, 'debit': 0.0, 'credit': 0.0},
            {'account_id': self.env.company.account_production_wip_account_id.id, 'debit': 0.0, 'credit': 0.0},
            {'account_id': self.account_stock_valuation.id, 'debit': 0.0, 'credit': 0.0},
            {'account_id': self.env.company.account_production_wip_overhead_account_id.id, 'debit': 0.0, 'credit': 0.0},
            {'account_id': self.env.company.account_production_wip_account_id.id, 'debit': 0.0, 'credit': 0.0},
        ])

        # post a WIP for a valid MO - no WO time completed and no component picked => reserved components are valued
        mo.action_confirm()
        wizard = Form(self.env['mrp.account.wip.accounting'].with_context({'active_ids': [mo.id]}))
        wizard.save().confirm()
        wip_empty_entries = self.env['account.move'].search([('ref', 'ilike', 'WIP - ' + mo.name)])
        self.assertEqual(len(wip_empty_entries), 2, "Should be 2 journal entries: 1 for the WIP accounting + 1 for its reversal")
        self.assertEqual(wip_empty_entries[0].wip_production_count, 1, "WIP MOs should be linked to entries even if no 'done' work")
        self.assertEqual(len(wip_empty_entries.line_ids), 6, "Should be 3 lines per journal entry: 1 for 'Component Value', 1 for '(WO) overhead', 1 for WIP")
        self.assertRecordValues(wip_empty_entries.line_ids, [
            {'account_id': self.account_stock_valuation.id, 'debit': 718.75, 'credit': 0.0},
            {'account_id': self.env.company.account_production_wip_overhead_account_id.id, 'debit': 0.0, 'credit': 0.0},
            {'account_id': self.env.company.account_production_wip_account_id.id, 'debit': 0.0, 'credit': 718.75},
            {'account_id': self.account_stock_valuation.id, 'debit': 0.0, 'credit': 718.75},
            {'account_id': self.env.company.account_production_wip_overhead_account_id.id, 'debit': 0.0, 'credit': 0.0},
            {'account_id': self.env.company.account_production_wip_account_id.id, 'debit': 718.75, 'credit': 0.0},
        ])

        # one component picked, the others only reserved => only the picked component is valued
        picked_move = mo.move_raw_ids.filtered(lambda m: m.product_id == self.screw)
        picked_move.picked = True
        wizard = Form(self.env['mrp.account.wip.accounting'].with_context({'active_ids': [mo.id]}))
        wizard.save().confirm()
        wip_partial_entries = self.env['account.move'].search([('ref', 'ilike', 'WIP - ' + mo.name), ('id', 'not in', wip_empty_entries.ids)])
        self.assertEqual(len(wip_partial_entries), 2, "Should be 2 journal entries: 1 for the WIP accounting + 1 for its reversal")
        picked_component_price = picked_move.quantity * self.screw.standard_price
        self.assertRecordValues(wip_partial_entries.line_ids, [
            {'account_id': self.account_stock_valuation.id, 'debit': picked_component_price, 'credit': 0.0},
            {'account_id': self.env.company.account_production_wip_overhead_account_id.id, 'debit': 0.0, 'credit': 0.0},
            {'account_id': self.env.company.account_production_wip_account_id.id, 'debit': 0.0, 'credit': picked_component_price},
            {'account_id': self.account_stock_valuation.id, 'debit': 0.0, 'credit': picked_component_price},
            {'account_id': self.env.company.account_production_wip_overhead_account_id.id, 'debit': 0.0, 'credit': 0.0},
            {'account_id': self.env.company.account_production_wip_account_id.id, 'debit': picked_component_price, 'credit': 0.0},
        ])

        # WO time completed + components consumed
        mo_form = Form(mo)
        mo_form.qty_producing = mo.product_qty
        mo = mo_form.save()
        now = fields.Datetime.now()
        workorder = mo.workorder_ids.filtered('move_raw_ids')[0]
        self.env['mrp.workcenter.productivity'].create({
            'workcenter_id': self.workcenter.id,
            'workorder_id': workorder.id,
            'date_start': now - timedelta(hours=1),
            'date_end': now,
            'loss_id': self.env.ref('mrp.block_reason7').id,
        })
        workorder.button_finish()
        wizard = Form(self.env['mrp.account.wip.accounting'].with_context({'active_ids': [mo.id]}))
        wizard.save().confirm()
        wip_entries1 = self.env['account.move'].search([('ref', 'ilike', 'WIP - ' + mo.name), ('id', 'not in', (wip_empty_entries + wip_partial_entries).ids)])
        self.assertEqual(len(wip_entries1), 2, "Should be 2 journal entries: 1 for the WIP accounting + 1 for its reversal")
        self.assertEqual(wip_entries1[0].wip_production_count, 1, "WIP MOs should be linked to entry")
        self.assertEqual(len(wip_entries1.line_ids), 6, "Should be 3 lines per journal entry: 1 for 'Component Value', 1 for '(WO) overhead', 1 for WIP")
        total_component_price = sum(m.product_qty * m.product_id.standard_price for m in mo.move_raw_ids)
        self.assertRecordValues(wip_entries1.line_ids, [
            {'account_id': self.account_stock_valuation.id, 'debit': total_component_price, 'credit': 0.0},
            {'account_id': self.env.company.account_production_wip_overhead_account_id.id, 'debit': 100.0, 'credit': 0.0},
            {'account_id': self.env.company.account_production_wip_account_id.id, 'debit': 0.0, 'credit': 100.0 + total_component_price},
            {'account_id': self.account_stock_valuation.id, 'debit': 0.0, 'credit': total_component_price},
            {'account_id': self.env.company.account_production_wip_overhead_account_id.id, 'debit': 0.0, 'credit': 100.0},
            {'account_id': self.env.company.account_production_wip_account_id.id, 'debit': 100.0 + total_component_price, 'credit': 0.0},
        ])

        # Multi-records case
        previous_wip_ids = wip_entries1.ids + wip_empty_entries.ids + wip_partial_entries.ids
        mo_2 = self._create_mo(self.bom_1, 1, confirm=False)
        mos = (mo | mo_2)

        # Draft MOs should be ignored when selecting multiple MOs
        wizard = Form(self.env['mrp.account.wip.accounting'].with_context({'active_ids': mos.ids}))
        wizard.save().confirm()
        wip_entries2 = self.env['account.move'].search([('ref', 'ilike', 'WIP - ' + mo.name), ('id', 'not in', previous_wip_ids)])
        self.assertEqual(len(wip_entries2), 2, "Should be 2 journal entries: 1 for the WIP accounting + 1 for its reversal, for 1 MO")
        self.assertTrue(mo_2.name not in wip_entries2[0].ref, "Draft MO should be completely disregarded by wizard")
        self.assertEqual(wip_entries2[0].wip_production_count, 1, "Only WIP MOs should be linked to entry")
        self.assertEqual(len(wip_entries2.line_ids), 6, "Should be 3 lines per journal entry: 1 for 'Component Value', 1 for '(WO) overhead', 1 for WIP")
        self.assertRecordValues(wip_entries2.line_ids, [
            {'account_id': self.account_stock_valuation.id, 'debit': total_component_price, 'credit': 0.0},
            {'account_id': self.env.company.account_production_wip_overhead_account_id.id, 'debit': 100.0, 'credit': 0.0},
            {'account_id': self.env.company.account_production_wip_account_id.id, 'debit': 0.0, 'credit': 100.0 + total_component_price},
            {'account_id': self.account_stock_valuation.id, 'debit': 0.0, 'credit': total_component_price},
            {'account_id': self.env.company.account_production_wip_overhead_account_id.id, 'debit': 0.0, 'credit': 100.0},
            {'account_id': self.env.company.account_production_wip_account_id.id, 'debit': 100.0 + total_component_price, 'credit': 0.0},
        ])
        previous_wip_ids += wip_entries2.ids

        # MOs' WIP amounts should be aggregated
        mo_2.action_confirm()
        mo_2.qty_producing = mo_2.product_qty
        wizard = Form(self.env['mrp.account.wip.accounting'].with_context({'active_ids': mos.ids}))
        wizard.save().confirm()
        wip_entries3 = self.env['account.move'].search([('ref', 'ilike', 'WIP - ' + mo.name), ('id', 'not in', previous_wip_ids)])
        self.assertEqual(len(wip_entries3), 2, "Should be 2 journal entries: 1 for the WIP accounting + 1 for its reversal, for both MOs")
        self.assertTrue(mo_2.name in wip_entries3[0].ref, "Both MOs should have been considered")
        self.assertEqual(wip_entries3[0].wip_production_count, 2, "Both WIP MOs should be linked to entry")
        self.assertEqual(len(wip_entries3.line_ids), 6, "Should be 3 lines per journal entry: 1 for 'Component Value', 1 for '(WO) overhead', 1 for WIP")
        total_component_price = sum(m.quantity * m.product_id.standard_price for m in mos.move_raw_ids)
        self.assertRecordValues(wip_entries3.line_ids, [
            {'account_id': self.account_stock_valuation.id, 'debit': total_component_price, 'credit': 0.0},
            {'account_id': self.env.company.account_production_wip_overhead_account_id.id, 'debit': 100.0, 'credit': 0.0},
            {'account_id': self.env.company.account_production_wip_account_id.id, 'debit': 0.0, 'credit': 100.0 + total_component_price},
            {'account_id': self.account_stock_valuation.id, 'debit': 0.0, 'credit': total_component_price},
            {'account_id': self.env.company.account_production_wip_overhead_account_id.id, 'debit': 0.0, 'credit': 100.0},
            {'account_id': self.env.company.account_production_wip_account_id.id, 'debit': 100.0 + total_component_price, 'credit': 0.0},
        ])
        previous_wip_ids += wip_entries3.ids

        # Done MO should be ignored
        mo_2.move_raw_ids.picked = True
        mo_2.button_mark_done()
        wizard = Form(self.env['mrp.account.wip.accounting'].with_context({'active_ids': mos.ids}))
        wizard.save().confirm()
        wip_entries4 = self.env['account.move'].search([('ref', 'ilike', 'WIP - ' + mo.name), ('id', 'not in', previous_wip_ids)])
        self.assertEqual(len(wip_entries4), 2, "Should be 2 journal entries: 1 for the WIP accounting + 1 for its reversal, for 1 MO")
        self.assertTrue(mo_2.name not in wip_entries4[0].ref, "Done MO should be completely disregarded by wizard")
        self.assertEqual(wip_entries4[0].wip_production_count, 1, "Only WIP MOs should be linked to entry")
        self.assertEqual(len(wip_entries4.line_ids), 6, "Should be 3 lines per journal entry: 1 for 'Component Value', 1 for '(WO) overhead', 1 for WIP")
        total_component_price = sum(m.product_qty * m.product_id.standard_price for m in mo.move_raw_ids)
        self.assertRecordValues(wip_entries4.line_ids, [
            {'account_id': self.account_stock_valuation.id, 'debit': total_component_price, 'credit': 0.0},
            {'account_id': self.env.company.account_production_wip_overhead_account_id.id, 'debit': 100.0, 'credit': 0.0},
            {'account_id': self.env.company.account_production_wip_account_id.id, 'debit': 0.0, 'credit': 100.0 + total_component_price},
            {'account_id': self.account_stock_valuation.id, 'debit': 0.0, 'credit': total_component_price},
            {'account_id': self.env.company.account_production_wip_overhead_account_id.id, 'debit': 0.0, 'credit': 100.0},
            {'account_id': self.env.company.account_production_wip_account_id.id, 'debit': 100.0 + total_component_price, 'credit': 0.0},
        ])
        previous_wip_ids += wip_entries4.ids

        # WO time completed + components consumed, but WIP date is for before they were done => nothing to debit/credit
        wizard = Form(self.env['mrp.account.wip.accounting'].with_context({'active_ids': [mo.id]}))
        wizard.date = now - timedelta(days=2)
        wizard.save().confirm()
        wip_entries5 = self.env['account.move'].search([('ref', 'ilike', 'WIP - ' + mo.name), ('id', 'not in', previous_wip_ids)])
        self.assertEqual(len(wip_entries5), 2, "Should be 2 journal entries: 1 for the WIP accounting + 1 for its reversal")
        self.assertEqual(wip_entries5[0].wip_production_count, 1, "WIP MOs should be linked to entry")
        self.assertEqual(len(wip_entries5.line_ids), 6, "Should be 3 lines per journal entry: 1 for 'Component Value', 1 for '(WO) overhead', 1 for WIP")
        self.assertRecordValues(wip_entries5.line_ids, [
            {'account_id': self.account_stock_valuation.id, 'debit': 0.0, 'credit': 0.0},
            {'account_id': self.env.company.account_production_wip_overhead_account_id.id, 'debit': 0.0, 'credit': 0.0},
            {'account_id': self.env.company.account_production_wip_account_id.id, 'debit': 0.0, 'credit': 0.0},
            {'account_id': self.account_stock_valuation.id, 'debit': 0.0, 'credit': 0.0},
            {'account_id': self.env.company.account_production_wip_overhead_account_id.id, 'debit': 0.0, 'credit': 0.0},
            {'account_id': self.env.company.account_production_wip_account_id.id, 'debit': 0.0, 'credit': 0.0},
        ])

    def test_wip_accounting_of_extra_cost(self):
        """ Test that posting a WIP accounting entry with extra costs works as expected.
        """
        self.bom_1.sudo().write({'extra_cost': 10})
        mo = self._create_mo(self.bom_1, 1)
        mo.qty_producing = mo.product_qty
        wizard = Form(self.env['mrp.account.wip.accounting'].with_context({'active_ids': [mo.id]}))
        wizard.save().confirm()
        wip_entries = self.env['account.move'].search([('ref', 'ilike', 'WIP - ' + mo.name)], limit=2)
        self.assertEqual(len(wip_entries), 2, "Should be 2 journal entries: 1 for the WIP accounting + 1 for its reversal")
        self.assertEqual(wip_entries[0].wip_production_count, 1, "WIP MO should be linked to entry")
        self.assertEqual(len(wip_entries.line_ids), 6, "Should be 3 lines per journal entry: 1 for 'Component Value', 1 for '(WO) overhead', 1 for WIP")
        # no component picked => the reserved components are valued
        self.assertRecordValues(wip_entries.line_ids, [
            {'account_id': self.account_stock_valuation.id, 'debit': 618.75, 'credit': 0.0},
            {'account_id': self.env.company.account_production_wip_overhead_account_id.id, 'debit': 10.0, 'credit': 0.0},
            {'account_id': self.env.company.account_production_wip_account_id.id, 'debit': 0.0, 'credit': 628.75},
            {'account_id': self.account_stock_valuation.id, 'debit': 0.0, 'credit': 618.75},
            {'account_id': self.env.company.account_production_wip_overhead_account_id.id, 'debit': 0.0, 'credit': 10.0},
            {'account_id': self.env.company.account_production_wip_account_id.id, 'debit': 628.75, 'credit': 0.0},
        ])

    def test_wip_component_different_valuation_accounts(self):
        """ Check that the WIP account move lines target the valuation account of the components"""
        account_comp_valuation = self.env['account.account'].create({
            'name': 'Component Stock Valuation',
            'code': '100112',
            'account_type': 'asset_current',
        })
        category_specific = self.category_standard_auto.copy({
            'name': 'Standard Auto - specific valuation account',
            'property_stock_valuation_account_id': account_comp_valuation.id,
        })
        finished = self._create_product('Finished', 0, quantity=0, category=self.category_standard_auto)
        comp_1 = self._create_product('Comp 1', 10, category=category_specific)
        comp_2 = self._create_product('Comp 2', 20, category=self.category_standard_auto)
        bom = self.env['mrp.bom'].sudo().create({
            'product_id': finished.id,
            'product_tmpl_id': finished.product_tmpl_id.id,
            'product_qty': 1,
            'bom_line_ids': [
                Command.create({'product_id': comp_1.id, 'product_qty': 1}),
                Command.create({'product_id': comp_2.id, 'product_qty': 1}),
            ],
        })
        # create MO, produce partially and confirm WIP wizard
        mo = self._create_mo(bom, 10)
        mo = self._produce(mo, quantity=4)
        mo.move_raw_ids.picked = True

        wizard = Form(self.env['mrp.account.wip.accounting'].with_context({'active_ids': [mo.id]}))
        wizard.save().confirm()
        wip_entry = self.env['account.move'].search([
            ('ref', 'ilike', 'WIP - ' + mo.name),
            ('reversed_entry_id', '=', False),
        ])
        # we check the WIP entry
        self.assertEqual(len(wip_entry), 1)
        self.assertEqual(len(wip_entry.line_ids), 4, "2 'Component Value' lines (1 per valuation account) + overhead + WIP")
        self.assertRecordValues(wip_entry.line_ids.sorted('balance'), [
            {'account_id': self.account_stock_valuation.id, 'debit': 0.0, 'credit': 80.0},
            {'account_id': account_comp_valuation.id, 'debit': 0.0, 'credit': 40.0},
            {'account_id': self.env.company.account_production_wip_overhead_account_id.id, 'debit': 0.0, 'credit': 0.0},
            {'account_id': self.env.company.account_production_wip_account_id.id, 'debit': 120.0, 'credit': 0.0},
        ])
        # we also check the reverse WIP entry
        reverse_wip_entry = self.env['account.move'].search([
            ('ref', 'ilike', 'WIP - ' + mo.name),
            ('reversed_entry_id', '=', wip_entry.id),
        ])
        self.assertEqual(len(reverse_wip_entry), 1)
        self.assertEqual(len(reverse_wip_entry.line_ids), 4, "2 'Component Value' lines (1 per valuation account) + overhead + WIP")
        self.assertRecordValues(reverse_wip_entry.line_ids.sorted('balance'), [
            {'account_id': self.env.company.account_production_wip_account_id.id, 'debit': 0.0, 'credit': 120.0},
            {'account_id': self.env.company.account_production_wip_overhead_account_id.id, 'debit': 0.0, 'credit': 0.0},
            {'account_id': account_comp_valuation.id, 'debit': 40.0, 'credit': 0.0},
            {'account_id': self.account_stock_valuation.id, 'debit': 80.0, 'credit': 0.0},
        ])

    def test_labor_cost_balancing(self):
        """ When the workcenter_cost ends up like x.xx5 with a currency rounding of 0.01,
        the valuation 'account.move' was unbalanced.
        This happened because the credit value rounded up twice, and instead of having -0.005 + 0.005 => 0,
        we had -0 + 0.01 => +0.01, which made the credit differ from the debit by 0.01.
        This test ensures that if the workcenter_cost is rounded to 0.01, then the credit value is correctly
        decremented by 0.01.
        """
        # Build
        self.dining_table.categ_id = self.category_avco_auto
        self.glass.qty_available = 1
        production = self._create_mo(self.bom_1, 1)
        production.qty_producing = 1
        workorder = production.workorder_ids
        workorder.duration = 0.03  # ~= 2 seconds (1.8 seconds exactly)
        workorder.time_ids.write({'duration': 0.03})  # Ensure that the duration is correct
        self.assertEqual(workorder._cal_cost(), (len(workorder) * 2 / 3600) * 100)  # 2 seconds at $100/h

        production.move_raw_ids.picked = True
        production.button_mark_done()

        # value = finished product value + labour cost - byproduct cost share
        account_move = production.move_finished_ids.account_move_id
        self.assertRecordValues(account_move.line_ids, [
            {'credit': 625.6, 'debit': 0.00},  # Credit Line
            {'credit': 0.00, 'debit': 625.6},  # Debit Line
        ])
        labour_move = workorder.time_ids.account_move_line_id.move_id
        # sum of workorder costs but rounded at company currency
        self.assertRecordValues(labour_move.line_ids, [
            {'credit': 0.36, 'debit': 0.00},
            {'credit': 0.00, 'debit': 0.36},
        ])

    def test_labor_cost_over_consumption(self):
        """ Test the labour accounting entries creation is independent of consumption variation"""
        self.glass.qty_available = 1
        production = self._create_mo(self.bom_1, 1)
        production.workorder_ids.duration = 60

        production.qty_producing = 1

        # overconsume one component to get a warning wizard
        production.move_raw_ids[0].quantity += 2

        production.move_raw_ids.picked = True
        action = production.button_mark_done()
        consumption_warning = Form(self.env['mrp.consumption.warning'].with_context(**action['context'])).save()
        consumption_warning.action_confirm()

        mo_aml = self.env['account.move.line'].search([('name', 'like', production.name)])
        labour = 600
        compo_price = 718.75 + 2 * 200
        cost_share = 0.13
        self.assertEqual(len(mo_aml), 6, "2 Labour + 2 finished product + 7 for the components")
        self.assertRecordValues(mo_aml, [
            {'name': production.name + ' - Labour', 'debit': 0.0, 'credit': labour},
            {'name': production.name + ' - Labour', 'debit': labour, 'credit': 0.0},
            {'name': production.name + ' - ' + self.dining_table.name, 'debit': 0.0, 'credit': (labour + compo_price) * (1 - cost_share)},
            {'name': production.name + ' - ' + self.dining_table.name, 'debit': (labour + compo_price) * (1 - cost_share), 'credit': 0.0},
            {'name': production.name + ' - ' + self.glass.name, 'debit': 0.0, 'credit': 100.0},
            {'name': production.name + ' - ' + self.glass.name, 'debit': 100.0, 'credit': 0.0},
        ])

    def test_estimated_cost_valuation(self):
        """ Test that operations with 'estimated' cost correctly compute the cost.
        The cost should be equal to workcenter.costs_hour * workorder.duration_expected. """
        mo = self._create_mo(self.bom_1, 1)
        self.bom_1.operation_ids.sudo().cost_mode = 'actual'  # setup master-data
        mo.workorder_ids.duration = 60
        self.assertEqual(mo.workorder_ids._cal_cost(), 600)

        # Cost should stay the same for a done MO if nothing else is changed
        mo.button_mark_done()
        self.workcenter.sudo().costs_hour = 333  # setup master-data
        self.assertEqual(mo.workorder_ids._cal_cost(), 600)

    def test_mo_without_finished_moves(self):
        """Test that a MO without finished moves can post inventory and be completed."""
        mo = self._create_mo(self.bom_1, 1)
        workorder = mo.workorder_ids
        workorder.duration = 60
        self.assertEqual(workorder._cal_cost(), 600)
        # Simulate missing finished moves
        mo.move_finished_ids.unlink()
        mo.button_mark_done()
        self.assertEqual(mo.state, 'done')

    def test_labor_move_not_duplicated_when_backorder_always(self):
        """Ensure labor accounting entry is not duplicated when create backorder is set to always."""
        self.env.ref('base.group_user').sudo().implied_ids += self.env.ref('mrp.group_mrp_routings')

        picking_type = self.env['stock.picking.type'].search([
            ('code', '=', 'mrp_operation'),
            ('company_id', '=', self.env.company.id),
        ], limit=1)
        self.assertTrue(picking_type, "Manufacturing operation type not found")
        picking_type.sudo().create_backorder = 'always'  # setup master-data

        self.workcenter.sudo().costs_hour = 20  # setup master-data

        self.env['mrp.routing.workcenter'].sudo().create({  # setup master-data
            'name': 'work',
            'bom_id': self.bom_1.id,
            'workcenter_id': self.workcenter.id,
            'time_cycle': 60,
            'sequence': 1,
        })

        production = self._create_mo(self.bom_1, 100)
        production.action_confirm()

        workorder = production.workorder_ids
        self.assertTrue(workorder, "Workorder should have been created")
        workorder.duration = 1.0
        workorder.time_ids.write({'duration': 1.0})

        mo_form = Form(production)
        mo_form.qty_producing = 50
        production = mo_form.save()

        production.move_raw_ids.picked = True
        production.button_mark_done()

        labour_moves = self.env['account.move'].search([
            ('ref', '=', f'{production.name} - Labour'),
            ('state', '=', 'posted'),
            ('company_id', '=', production.company_id.id),
        ])
        self.assertEqual(
            len(labour_moves), 1,
            "Labor entry should not be duplicated when backorder=always",
        )

    def test_mrp_user_with_timesheet_permissions_can_produce_mo(self):
        """ Test that an MRP user with timesheet access but without accounting rights
        can complete a Manufacturing Order when analytic distribution is applied,
        ensuring timesheet rules do not block the process. """
        if 'hr_timesheet' not in self.env["ir.module.module"]._installed():
            self.skipTest('Timesheets is not installed')

        mrp_user = new_test_user(self.env, 'temp_mrp_user', 'mrp.group_mrp_user, hr_timesheet.group_hr_timesheet_user')
        analytic_plan = self.env['account.analytic.plan'].sudo().create({'name': 'Plan Test'})
        wc_analytic_account = self.env['account.analytic.account'].sudo().create({'name': 'Analytic Account', 'plan_id': analytic_plan.id})
        mo_1 = self._create_mo(self.bom_1, 1)

        mo_1.workorder_ids[0].workcenter_id.analytic_distribution = {str(wc_analytic_account.id): 100.0}
        with freeze_time(fields.Datetime.now(), auto_tick_seconds=1):
            mo_1.with_user(mrp_user).button_mark_done()
        self.assertEqual(mo_1.state, 'done')
