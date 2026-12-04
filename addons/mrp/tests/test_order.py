# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import datetime, timedelta
from freezegun import freeze_time

from odoo import Command, fields
from odoo.exceptions import UserError
from odoo.tests import Form, users
from odoo.tools.misc import format_date
from odoo.tests.common import HttpCase

from odoo.addons.mail.tests.common import MailCase
from odoo.addons.mrp.tests.common import TestMrpCommon


class TestMrpOrder(TestMrpCommon, MailCase):

    _test_user_groups = (
        'product.group_product_manager',  # FIXME: use base.group_user
        'mrp.group_mrp_manager',
        'mrp.group_mrp_routings',  # view visibility (duration/workorder fields) granted to cls.env.user in Common
        'mrp.group_mrp_byproducts',  # view visibility (byproducts) granted to mrp users in Common
        'stock.group_stock_manager',  # setup: warehouse/route/rule/orderpoint/location/picking_type config in test bodies
        'uom.group_uom',  # view visibility (uom_id) granted to cls.env.user in Common
        'hr.group_hr_manager',  # FIXME: used by self.env['hr.employee'].create(
    )

    _test_user_name = 'Test Product & Inventory Manager'

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.ref('mrp.route_warehouse0_manufacture').write({
            'product_selectable': True,
        })
        cls.env.ref('base.group_user').write({'implied_ids': [(4, cls.env.ref('stock.group_production_lot').id)]})

    def _handle_workorder_compatibility(self):
        # Once `mrp_workorder` is installed, an employee is required for a lot of workorder usecases.
        # To avoid issues when running these tests post-install, we add an employee if that module is installed.
        if self.env['ir.module.module']._get('mrp_workorder').state == 'installed':
            self.env['hr.employee'].create({
                'name': 'Current User Employee',
                'user_id': self.env.user.id,
            })

    def test_mrp_plan_and_unplan_reset_date_start(self):
        past_date = fields.Datetime.now() - timedelta(days=1)
        mo = self.env['mrp.production'].create({
            'product_id': self.bom_4.product_id.id,
            'product_uom_qty': 1.0,
            'date_start': past_date,
        })
        self.env.cr.flush()
        mo.action_confirm()
        mo.button_plan()
        self.env.cr.flush()
        self.assertEqual(past_date, mo.previous_date_start)

    def test_access_rights_manager(self):
        """ Checks an MRP manager can create, confirm and cancel a manufacturing order. """
        man_order_form = Form(self.env['mrp.production'].with_user(self.user_mrp_manager))
        man_order_form.product_id = self.product_4
        man_order_form.product_qty = 5.0
        man_order_form.bom_id = self.bom_1
        man_order_form.location_src_id = self.shelf_1
        man_order_form.location_dest_id = self.output_location
        man_order = man_order_form.save()
        man_order.action_confirm()
        man_order.action_cancel()
        self.assertEqual(man_order.state, 'cancel', "Production order should be in cancel state.")
        man_order.unlink()

    def test_access_rights_user(self):
        """ Checks an MRP user can create, confirm and cancel a manufacturing order. """
        man_order_form = Form(self.env['mrp.production'].with_user(self.user_mrp_user))
        man_order_form.product_id = self.product_4
        man_order_form.product_qty = 5.0
        man_order_form.bom_id = self.bom_1
        man_order_form.location_src_id = self.shelf_1
        man_order_form.location_dest_id = self.output_location
        man_order = man_order_form.save()
        man_order.action_confirm()
        man_order.action_cancel()
        self.assertEqual(man_order.state, 'cancel', "Production order should be in cancel state.")
        man_order.unlink()

    def test_basic(self):
        """ Checks a basic manufacturing order: no routing (thus no workorders), no lot and
        consume strictly what's needed. """
        self.product_1.is_storable = True
        self.product_2.is_storable = True
        self.env['stock.quant'].create({
            'location_id': self.warehouse_1.lot_stock_id.id,
            'product_id': self.product_1.id,
            'inventory_quantity': 500
        }).action_apply_inventory()
        self.env['stock.quant'].create({
            'location_id': self.warehouse_1.lot_stock_id.id,
            'product_id': self.product_2.id,
            'inventory_quantity': 500
        }).action_apply_inventory()

        date_start = fields.Datetime.now() - timedelta(days=1)
        test_quantity = 3.0
        man_order_form = Form(self.env['mrp.production'].with_user(self.user_mrp_user))
        man_order_form.product_id = self.product_4
        man_order_form.bom_id = self.bom_1
        man_order_form.uom_id = self.product_4.uom_id
        man_order_form.product_qty = test_quantity
        man_order_form.date_start = date_start
        man_order_form.location_src_id = self.shelf_1
        man_order_form.location_dest_id = self.output_location
        man_order = man_order_form.save()

        self.assertEqual(man_order.state, 'draft', "Production order should be in draft state.")
        man_order.action_confirm()
        self.assertEqual(man_order.state, 'confirmed', "Production order should be in confirmed state.")

        # check production move
        production_move = man_order.move_finished_ids
        self.assertAlmostEqual(production_move.date, date_start + timedelta(hours=1), delta=timedelta(seconds=10))
        self.assertEqual(production_move.product_id, self.product_4)
        self.assertEqual(production_move.uom_id, man_order.uom_id)
        self.assertEqual(production_move.product_qty, man_order.product_qty)
        self.assertEqual(production_move.location_id, self.product_4.property_stock_production)
        self.assertEqual(production_move.location_dest_id, man_order.location_dest_id)

        # check consumption moves
        for move in man_order.move_raw_ids:
            self.assertEqual(move.date, date_start)
        first_move = man_order.move_raw_ids.filtered(lambda move: move.product_id == self.product_2)
        self.assertEqual(first_move.product_qty, test_quantity / self.bom_1.product_qty * self.product_4.uom_id.factor * 2)
        first_move = man_order.move_raw_ids.filtered(lambda move: move.product_id == self.product_1)
        self.assertEqual(first_move.product_qty, test_quantity / self.bom_1.product_qty * self.product_4.uom_id.factor * 4)

        # produce product
        mo_form = Form(man_order)
        mo_form.qty_producing = 2.0
        man_order = mo_form.save()

        action = man_order.button_mark_done()
        self.assertEqual(man_order.state, 'confirmed', "Production order should be open a backorder wizard, then not done yet.")

        backorder = Form(self.env['mrp.production.backorder'].with_context(**action['context'])).save()
        Form.from_action(self.env, backorder.action_close_mo()).save().action_confirm()
        self.assertEqual(man_order.state, 'done', "Production order should be done.")

        # check that copy handles moves correctly
        mo_copy = man_order.copy()
        self.assertEqual(mo_copy.state, 'draft', "Copied production order should be draft.")
        self.assertEqual(len(mo_copy.move_raw_ids), 2,
                         "Incorrect number of component moves [i.e. all non-0 (even cancelled) moves should be copied].")
        self.assertEqual(len(mo_copy.move_finished_ids), 1, "Incorrect number of moves for products to produce [i.e. cancelled moves should not be copied")
        self.assertEqual(mo_copy.move_finished_ids.product_uom_qty, 3, "Incorrect qty of products to produce")

        # check that a cancelled MO is copied correctly
        mo_copy.action_cancel()
        self.assertEqual(mo_copy.state, 'cancel')
        mo_copy_2 = mo_copy.copy()
        self.assertEqual(mo_copy_2.state, 'draft', "Copied production order should be draft.")
        self.assertEqual(len(mo_copy_2.move_raw_ids), 2, "Incorrect number of component moves.")
        self.assertEqual(len(mo_copy_2.move_finished_ids), 1, "Incorrect number of moves for products to produce [i.e. copying a cancelled MO should copy its cancelled moves]")
        self.assertEqual(mo_copy_2.move_finished_ids.product_uom_qty, 3, "Incorrect qty of products to produce")

    def test_production_availability(self):
        """ Checks the availability of a production order through mutliple calls to `action_assign`.
        """
        self.bom_3.bom_line_ids.filtered(lambda x: x.product_id == self.product_5).unlink()
        self.bom_3.bom_line_ids.filtered(lambda x: x.product_id == self.product_4).unlink()
        self.bom_3.ready_to_produce = 'all_available'

        production_form = Form(self.env['mrp.production'])
        production_form.product_id = self.product_6
        production_form.bom_id = self.bom_3
        production_form.product_qty = 5.0
        production_form.uom_id = self.product_6.uom_id
        production_2 = production_form.save()

        production_2.action_confirm()
        production_2.action_assign()

        # check sub product availability state is waiting
        self.assertEqual(production_2.reservation_state, 'confirmed', 'Production order should be availability for waiting state')

        # Update Inventory
        self.env['stock.quant'].with_context(inventory_mode=True).create({
            'product_id': self.product_2.id,
            'inventory_quantity': 2.0,
            'location_id': self.shelf_1.id
        }).action_apply_inventory()

        production_2.action_assign()
        # check sub product availability state is partially available
        self.assertEqual(production_2.reservation_state, 'confirmed', 'Production order should be availability for partially available state')

        # Update Inventory
        self.env['stock.quant'].with_context(inventory_mode=True).create({
            'product_id': self.product_2.id,
            'inventory_quantity': 5.0,
            'location_id': self.shelf_1.id
        }).action_apply_inventory()

        production_2.action_assign()
        # check sub product availability state is assigned
        self.assertEqual(production_2.reservation_state, 'assigned', 'Production order should be availability for assigned state')

    def test_workorder_sequence(self):
        """ Test that workorders are correctly sequenced after creation and confirmation. """
        mo_form = Form(self.env['mrp.production'])
        mo_form.bom_id = self.bom_3
        mo = mo_form.save()
        self.assertEqual(len(mo.workorder_ids), 3)
        self.assertListEqual(mo.workorder_ids.mapped('sequence'), [0, 1, 2])
        self.assertEqual(mo.workorder_ids[0].operation_id.bom_id.type, 'phantom')    # Kit operations should go first
        with Form(mo) as mo_form_2:
            with mo_form_2.workorder_ids.new() as wo:
                wo.name = 'Do important stuff'
                wo.workcenter_id = self.workcenter_2
        mo.action_confirm()
        self.assertEqual(mo.workorder_ids.mapped('sequence'), [0, 1, 2, 100])

    @freeze_time('2022-06-28 08:00')
    def test_end_date(self):
        """ End date must be the day the MO is done (regardless of lead times)"""
        self.env = self.env(context={**self.env.context, 'lang': 'en_US'})
        mo, bom_id, _p_final, _p1, _p2 = self.generate_mo(qty_base_1=10, qty_final=1, qty_base_2=1)
        bom_id.produce_delay = 5
        mo.button_mark_done()
        self.assertEqual(mo.date_finished.day, 28)

        # test tracking in case of finished date change wo state chage
        self.flush_tracking()
        new_date_finished = datetime(2022, 6, 28, 18, 0)
        with self.mock_mail_gateway(), self.mock_mail_app():
            mo.with_env(self.env).write({'date_finished': new_date_finished})
            self.flush_tracking()
        self.assertMessageFields(self._new_msgs, {
            'body': '',
            'message_type': 'tracking',
            'subject': False,
            'subtype_id': self.env.ref('mail.mt_note'),
            'tracking_values': [
                ('date_finished', 'datetime', datetime(2022, 6, 28, 8, 0), new_date_finished),
            ],
        })

    def test_over_consumption(self):
        """ Consume more component quantity than the initial demand. No split on moves.
        """
        mo, _bom, _p_final, _p1, _p2 = self.generate_mo(qty_base_1=10, qty_final=1, qty_base_2=1)
        mo.action_assign()
        # check is_quantity_done_editable
        mo_form = Form(mo)
        mo_form.qty_producing = 1
        mo = mo_form.save()
        details_operation_form = Form(mo.move_raw_ids[0], view=self.env.ref('stock.view_stock_move_operations'))
        with details_operation_form.move_line_ids.edit(0) as ml:
            ml.quantity = 2
        details_operation_form.save()
        details_operation_form = Form(mo.move_raw_ids[1], view=self.env.ref('stock.view_stock_move_operations'))
        with details_operation_form.move_line_ids.edit(0) as ml:
            ml.quantity = 11
        details_operation_form.save()

        self.assertEqual(len(mo.move_raw_ids), 2)
        self.assertEqual(len(mo.move_raw_ids.mapped('move_line_ids')), 2)
        self.assertEqual(mo.move_raw_ids[0].move_line_ids.mapped('quantity'), [2])
        self.assertEqual(mo.move_raw_ids[1].move_line_ids.mapped('quantity'), [11])
        self.assertEqual(mo.move_raw_ids[0].quantity, 2)
        self.assertEqual(mo.move_raw_ids[1].quantity, 11)
        warning = Form.from_action(self.env, mo.button_mark_done()).save()
        warning.action_confirm()
        self.assertEqual(len(mo.move_raw_ids), 2)
        self.assertEqual(len(mo.move_raw_ids.mapped('move_line_ids')), 2)
        self.assertRecordValues(warning.mrp_consumption_warning_line_ids, [
            {'product_consumed_qty_uom': 2, 'product_expected_qty_uom':  1},
            {'product_consumed_qty_uom': 11, 'product_expected_qty_uom': 10},
        ])
        self.assertEqual(mo.move_raw_ids.mapped('quantity'), [2, 11])
        self.assertEqual(mo.move_raw_ids.mapped('move_line_ids.quantity'), [2, 11])

    def test_under_consumption(self):
        """ Consume less component quantity than the initial demand.
            Before done:
                p1, to consume = 1, consumed = 0
                p2, to consume = 10, consumed = 5
            After done:
                p1, to consume = 1, consumed = 0, state = cancel
                p2, to consume = 10, consumed = 5, state = done
        """
        mo, _bom, _p_final, _p1, _p2 = self.generate_mo(qty_base_1=10, qty_final=1, qty_base_2=1)
        mo.action_assign()
        # check is_quantity_done_editable
        mo_form = Form(mo)
        mo_form.qty_producing = 1
        mo = mo_form.save()
        details_operation_form = Form(mo.move_raw_ids[0], view=self.env.ref('stock.view_stock_move_operations'))
        with details_operation_form.move_line_ids.edit(0) as ml:
            ml.quantity = 0
        details_operation_form.save()
        details_operation_form = Form(mo.move_raw_ids[1], view=self.env.ref('stock.view_stock_move_operations'))
        with details_operation_form.move_line_ids.edit(0) as ml:
            ml.quantity = 5
        details_operation_form.save()

        self.assertEqual(len(mo.move_raw_ids), 2)
        self.assertEqual(len(mo.move_raw_ids.mapped('move_line_ids')), 2)
        self.assertEqual(mo.move_raw_ids[0].move_line_ids.mapped('quantity'), [0])
        self.assertEqual(mo.move_raw_ids[1].move_line_ids.mapped('quantity'), [5])
        self.assertEqual(mo.move_raw_ids[0].quantity, 0)
        self.assertEqual(mo.move_raw_ids[1].quantity, 5)
        warning = Form.from_action(self.env, mo.button_mark_done()).save()
        warning.action_confirm()
        self.assertEqual(len(mo.move_raw_ids), 2)
        self.assertEqual(len(mo.move_raw_ids.mapped('move_line_ids')), 1)
        self.assertRecordValues(warning.mrp_consumption_warning_line_ids, [
            {'product_consumed_qty_uom': 0, 'product_expected_qty_uom': 1},
            {'product_consumed_qty_uom': 5, 'product_expected_qty_uom': 10},
        ])
        self.assertEqual(mo.move_raw_ids.mapped('quantity'), [0, 5])
        self.assertEqual(mo.move_raw_ids.mapped('product_uom_qty'), [1, 10])
        self.assertEqual(mo.move_raw_ids.mapped('state'), ['cancel', 'done'])
        self.assertEqual(mo.move_raw_ids.mapped('move_line_ids.quantity'), [5])

    def test_update_quantity_1(self):
        """ Build 5 final products with different consumed lots,
        then edit the finished quantity and update the Manufacturing
        order quantity. Then check if the produced quantity do not
        change and it is possible to close the MO.
        """
        mo, bom, p_final, p1, p2 = self.generate_mo(tracking_base_1='lot')
        self.assertEqual(len(mo), 1, 'MO should have been created')

        lot_1 = self.env['stock.lot'].create({
            'name': 'lot1',
            'product_id': p1.id,
        })
        lot_2 = self.env['stock.lot'].create({
            'name': 'lot2',
            'product_id': p1.id,
        })

        self.env['stock.quant']._update_available_quantity(p1, self.stock_location, 10, lot_id=lot_1)
        self.env['stock.quant']._update_available_quantity(p1, self.stock_location, 10, lot_id=lot_2)

        self.env['stock.quant']._update_available_quantity(p2, self.stock_location, 5)
        mo.action_assign()

        mo_form = Form(mo)
        mo_form.qty_producing = 1
        mo = mo_form.save()

        details_operation_form = Form(mo.move_raw_ids[1], view=self.env.ref('stock.view_stock_move_operations'))
        with details_operation_form.move_line_ids.edit(0) as ml:
            ml.lot_id = lot_1
            ml.quantity = 21
        details_operation_form.save()
        mo.move_raw_ids[1].picked = True
        mo.move_raw_ids[1]._onchange_quantity()
        update_quantity_wizard = self.env['change.production.qty'].create({
            'mo_id': mo.id,
            'product_qty': 4,
        })
        update_quantity_wizard.change_prod_qty()

        self.assertEqual(mo.move_raw_ids.filtered(lambda m: m.product_id == p1).quantity, 21, 'Update the produce quantity should not impact already produced quantity.')
        self.assertEqual(mo.move_finished_ids.product_uom_qty, 4)
        mo.button_mark_done()

    def test_update_quantity_2(self):
        """ Build 5 final products with different consumed lots,
        then edit the finished quantity and update the Manufacturing
        order quantity. Then check if the produced quantity do not
        change and it is possible to close the MO.
        """
        mo, bom, p_final, p1, p2 = self.generate_mo(qty_final=3)
        self.assertEqual(len(mo), 1, 'MO should have been created')

        self.env['stock.quant']._update_available_quantity(p1, self.stock_location, 20)
        self.env['stock.quant']._update_available_quantity(p2, self.stock_location, 5)
        mo.action_assign()

        mo_form = Form(mo)
        mo_form.qty_producing = 2
        mo = mo_form.save()

        # Produce & backorder
        action = mo.button_mark_done()
        backorder = Form(self.env['mrp.production.backorder'].with_context(**action['context']))
        backorder.save().action_backorder()
        mo_backorder = mo.production_group_id.production_ids[-1]
        self.assertEqual(mo_backorder.product_qty, 1)

        update_quantity_wizard = self.env['change.production.qty'].create({
            'mo_id': mo_backorder.id,
            'product_qty': 3,
        })
        update_quantity_wizard.change_prod_qty()
        mo_back_form = Form(mo_backorder)
        mo_back_form.qty_producing = 3
        mo_backorder = mo_back_form.save()
        mo_backorder.button_mark_done()

        productions = mo | mo_backorder
        self.assertEqual(sum(productions.move_raw_ids.filtered(lambda m: m.product_id == p1).mapped('quantity')), 20)
        self.assertEqual(productions.move_finished_ids.mapped('quantity'), [2.0, 3.0])

    def test_update_quantity_3(self):
        bom = self.env['mrp.bom'].create({
            'product_id': self.product_6.id,
            'product_tmpl_id': self.product_6.product_tmpl_id.id,
            'product_qty': 1,
            'uom_id': self.product_6.uom_id.id,
            'type': 'normal',
            'bom_line_ids': [
                Command.create({'product_id': self.product_2.id, 'product_qty': 2.03}),
                Command.create({'product_id': self.product_8.id, 'product_qty': 4.16}),
            ],
            'operation_ids': [
                Command.create({
                    'name': 'Gift Wrap Maching',
                    'workcenter_id': self.workcenter_1.id,
                    'time_cycle': 15,
                    'sequence': 1,
                }),
            ]
        })
        production_form = Form(self.env['mrp.production'])
        production_form.product_id = self.product_6
        production_form.bom_id = bom
        production_form.product_qty = 1
        production_form.uom_id = self.product_6.uom_id
        production = production_form.save()
        self.assertEqual(production.workorder_ids.duration_expected, 90)
        self.assertEqual([production.date_finished], production.move_finished_ids.mapped('date'))
        mo_form = Form(production)
        mo_form.product_qty = 3
        production = mo_form.save()
        self.assertEqual(production.workorder_ids.duration_expected, 165)

        # The same test than above but without form
        production = self.env['mrp.production'].create({
            'product_id': self.product_6.id,
            'bom_id': bom.id,
            'product_qty': 1,
            'uom_id': self.product_6.uom_id.id,
        })
        self.assertEqual(production.workorder_ids.duration_expected, 90)
        production.product_qty = 3
        self.assertEqual(production.workorder_ids.duration_expected, 165)

    def test_update_quantity_4(self):
        """ Workcenter 1 has 10' start time and 5' stop time """
        # Required for `workerorder_ids` to be visible in the view
        self.env.user.group_ids += self.env.ref('mrp.group_mrp_routings')
        bom = self.env['mrp.bom'].create({
            'product_id': self.product_6.id,
            'product_tmpl_id': self.product_6.product_tmpl_id.id,
            'product_qty': 1,
            'uom_id': self.product_6.uom_id.id,
            'type': 'normal',
            'bom_line_ids': [
                Command.create({'product_id': self.product_2.id, 'product_qty': 2.03}),
                Command.create({'product_id': self.product_8.id, 'product_qty': 4.16}),
            ],
        })
        production_form = Form(self.env['mrp.production'])
        production_form.product_id = self.product_6
        production_form.bom_id = bom
        production_form.product_qty = 1
        production_form.uom_id = self.product_6.uom_id
        production = production_form.save()
        production_form = Form(production)
        with production_form.workorder_ids.new() as wo:
            wo.name = 'OP1'
            wo.workcenter_id = self.workcenter_1
            wo.duration_expected = 40
        production = production_form.save()
        self.assertEqual(production.workorder_ids.duration_expected, 40)
        mo_form = Form(production)
        mo_form.product_qty = 3
        production = mo_form.save()
        self.assertEqual(production.workorder_ids.duration_expected, 40)

        production.action_confirm()
        update_quantity_wizard = self.env['change.production.qty'].create({
            'mo_id': production.id,
            'product_qty': 9,
        })
        update_quantity_wizard.change_prod_qty()
        self.assertEqual(production.workorder_ids.duration_expected, 90)

        # The same test than above but without form
        production = self.env['mrp.production'].create({
            'product_id': self.product_6.id,
            'bom_id': bom.id,
            'product_qty': 1,
            'uom_id': self.product_6.uom_id.id,
            'workorder_ids': [Command.create({
                'name': 'OP1',
                'uom_id': self.product_6.uom_id.id,
                'workcenter_id': self.workcenter_1.id,
                'duration_expected': 40,
            })],
        })
        self.assertEqual(production.workorder_ids.duration_expected, 40)
        production.product_qty = 3
        self.assertEqual(production.workorder_ids.duration_expected, 40)

        production.action_confirm()
        update_quantity_wizard = self.env['change.production.qty'].create({
            'mo_id': production.id,
            'product_qty': 9,
        })
        update_quantity_wizard.change_prod_qty()
        self.assertEqual(production.workorder_ids.duration_expected, 90)

    def test_qty_producing(self):
        """Qty producing should be the qty remain to produce, instead of 0"""
        # Required for `workerorder_ids` to be visible in the view
        self.env.user.group_ids += self.env.ref('mrp.group_mrp_routings')
        bom = self.env['mrp.bom'].create({
            'product_id': self.product_6.id,
            'product_tmpl_id': self.product_6.product_tmpl_id.id,
            'product_qty': 1,
            'uom_id': self.product_6.uom_id.id,
            'type': 'normal',
            'bom_line_ids': [
                Command.create({'product_id': self.product_2.id, 'product_qty': 2.00}),
            ],
        })
        production_form = Form(self.env['mrp.production'])
        production_form.product_id = self.product_6
        production_form.bom_id = bom
        production_form.product_qty = 5
        production_form.uom_id = self.product_6.uom_id
        production = production_form.save()
        production_form = Form(production)
        with production_form.workorder_ids.new() as wo:
            wo.name = 'OP1'
            wo.workcenter_id = self.workcenter_1
            wo.duration_expected = 40
        production = production_form.save()
        production.action_confirm()
        production.button_plan()

        wo = production.workorder_ids[0]
        wo.button_start()
        self.assertEqual(wo.qty_producing, 5, "Wrong quantity is suggested to produce.")

        # Simulate changing the qty_producing in the frontend
        wo.qty_producing = 4
        wo.button_pending()
        wo.button_start()
        self.assertEqual(wo.qty_producing, 4, "Changing the qty_producing in the frontend is not persisted")

    def test_recursive_work_orders(self):
        """ When planning more than 322 work orders,
            there is a recursion error
            (with the default getrecursionlimit of 1000)
        """
        mo_no_company = self.env['mrp.production'].create({
            'product_id': self.product.id,
            'uom_id': self.uom_unit.id,
        })
        values = [
            {
                'name': f'Work order {n}',
                'workcenter_id': self.workcenter_1.id,
                'uom_id': self.uom_unit.id,
                'production_id': mo_no_company.id,
                'duration': 60,
            } for n in range(300)
        ]
        self.env['mrp.workorder'].create(values)
        mo_no_company.action_confirm()
        mo_no_company.button_plan()

    def test_update_quantity_5(self):
        bom = self.env['mrp.bom'].create({
            'product_id': self.product_6.id,
            'product_tmpl_id': self.product_6.product_tmpl_id.id,
            'product_qty': 1,
            'uom_id': self.product_6.uom_id.id,
            'type': 'normal',
            'bom_line_ids': [
                Command.create({'product_id': self.product_2.id, 'product_qty': 3}),
            ],
        })
        production_form = Form(self.env['mrp.production'])
        production_form.product_id = self.product_6
        production_form.bom_id = bom
        production_form.product_qty = 1
        production_form.uom_id = self.product_6.uom_id
        production = production_form.save()
        production.action_confirm()
        production.action_assign()
        production.is_locked = False
        production_form = Form(production)
        # change the quantity producing and the initial demand
        # in the same transaction
        production_form.qty_producing = 10
        with production_form.move_raw_ids.edit(0) as move:
            move.product_uom_qty = 2
        production = production_form.save()
        production.button_mark_done()

    def test_update_plan_date(self):
        """Editing the scheduled date after planning the MO should unplan the MO, and adjust the date on the stock moves"""
        date_start = datetime(2023, 5, 15, 9, 0)
        mo_form = Form(self.env['mrp.production'])
        mo_form.product_id = self.product_6
        mo_form.bom_id = self.bom_4
        mo_form.product_qty = 1
        mo_form.date_start = date_start
        mo = mo_form.save()
        self.assertEqual(mo.move_finished_ids[0].date, datetime(2023, 5, 15, 10, 0))
        mo.action_confirm()
        mo.button_plan()
        self.assertTrue(mo.is_planned)
        mo.date_start = datetime(2024, 5, 15, 9, 0)
        self.assertFalse(mo.is_planned)
        self.assertEqual(mo.move_finished_ids[0].date, datetime(2024, 5, 15, 10, 0))

    def test_rounding(self):
        """ Checks we round up when bringing goods to produce and round half-up when producing.
        This implementation allows to implement an efficiency notion (see rev 347f140fe63612ee05e).
        """
        # FIXME QUWO: Still needs to production of bom from bigger uom with no decimals
        # Only consider whole units
        bom_eff = self.env['mrp.bom'].create({
            'product_id': self.product_6.id,
            'product_tmpl_id': self.product_6.product_tmpl_id.id,
            'product_qty': 1,
            'uom_id': self.product_6.uom_id.id,
            'type': 'normal',
            'bom_line_ids': [
                Command.create({'product_id': self.product_2.id, 'product_qty': 2.03}),
                Command.create({'product_id': self.product_8.id, 'product_qty': 4.16}),
            ]
        })
        self.env['decimal.precision'].sudo().search([('name', '=', 'Product Unit')]).digits = 0
        production_form = Form(self.env['mrp.production'])
        production_form.product_id = self.product_6
        production_form.bom_id = bom_eff
        production_form.product_qty = 20
        production_form.uom_id = self.product_6.uom_id
        production = production_form.save()
        production.action_confirm()
        #Check the production order has the right quantities
        self.assertEqual(production.move_raw_ids[0].product_qty, 41, 'The quantity should be rounded up')
        self.assertEqual(production.move_raw_ids[1].product_qty, 84, 'The quantity should be rounded up')

        # produce product
        mo_form = Form(production)
        mo_form.qty_producing = 8
        production = mo_form.save()
        self.assertEqual(production.move_raw_ids[0].quantity, 16, 'Should use half-up rounding when producing')
        self.assertEqual(production.move_raw_ids[1].quantity, 34, 'Should use half-up rounding when producing')

    def test_product_produce_1(self):
        """ Checks the production wizard contains lines even for untracked products. """
        mo, bom, p_final, p1, p2 = self.generate_mo()
        self.assertEqual(len(mo), 1, 'MO should have been created')

        self.env['stock.quant']._update_available_quantity(p1, self.stock_location, 100)
        self.env['stock.quant']._update_available_quantity(p2, self.stock_location, 5)

        mo.action_assign()

        # change the quantity done in one line
        details_operation_form = Form(mo.move_raw_ids[0], view=self.env.ref('stock.view_stock_move_operations'))
        with details_operation_form.move_line_ids.edit(0) as ml:
            ml.quantity = 1
        details_operation_form.save()

        # change the quantity producing
        mo_form = Form(mo)
        mo_form.qty_producing = 3

        # check than all quantities are update correctly
        self.assertEqual(mo_form.move_raw_ids._records[0]['product_uom_qty'], 5, "Wrong quantity to consume")
        self.assertEqual(mo_form.move_raw_ids._records[0]['quantity'], 3, "Wrong quantity done")
        self.assertEqual(mo_form.move_raw_ids._records[1]['product_uom_qty'], 20, "Wrong quantity to consume")
        self.assertEqual(mo_form.move_raw_ids._records[1]['quantity'], 12, "Wrong quantity done")

    def test_product_produce_2(self):
        """ Checks that, for a BOM where one of the components is tracked by serial number and the
        other is not tracked, when creating a manufacturing order for two finished products and
        reserving, the produce wizards proposes the corrects lines when producing one at a time.
        """
        mo, bom, p_final, p1, p2 = self.generate_mo(tracking_base_1='serial', qty_base_1=1, qty_final=2)
        self.assertEqual(len(mo), 1, 'MO should have been created')

        lot_p1_1 = self.env['stock.lot'].create({
            'name': 'lot1',
            'product_id': p1.id,
        })
        lot_p1_2 = self.env['stock.lot'].create({
            'name': 'lot2',
            'product_id': p1.id,
        })

        self.env['stock.quant']._update_available_quantity(p1, self.stock_location, 1, lot_id=lot_p1_1)
        self.env['stock.quant']._update_available_quantity(p1, self.stock_location, 1, lot_id=lot_p1_2)
        self.env['stock.quant']._update_available_quantity(p2, self.stock_location, 5)

        mo.action_assign()

        self.assertEqual(len(mo.move_raw_ids.move_line_ids), 3, 'You should have 3 stock move lines. One for each serial to consume and for the untracked product.')
        mo_form = Form(mo)
        mo_form.qty_producing = 1
        mo = mo_form.save()

        # get the proposed lot
        details_operation_form = Form(mo.move_raw_ids.filtered(lambda move: move.product_id == p1), view=self.env.ref('stock.view_stock_move_operations'))
        self.assertEqual(len(details_operation_form.move_line_ids), 1)
        with details_operation_form.move_line_ids.edit(0) as ml:
            consumed_lots = ml.lot_id
            ml.quantity = 1
        details_operation_form.save()

        remaining_lot = (lot_p1_1 | lot_p1_2) - consumed_lots
        remaining_lot.ensure_one()
        action = mo.button_mark_done()
        backorder = Form(self.env['mrp.production.backorder'].with_context(**action['context']))
        backorder.save().action_backorder()

        # Check MO backorder
        mo_backorder = mo.production_group_id.production_ids[-1]

        mo_form = Form(mo_backorder)
        mo_form.qty_producing = 1
        mo_backorder = mo_form.save()
        details_operation_form = Form(mo_backorder.move_raw_ids.filtered(lambda move: move.product_id == p1), view=self.env.ref('stock.view_stock_move_operations'))
        self.assertEqual(len(details_operation_form.move_line_ids), 1)
        with details_operation_form.move_line_ids.edit(0) as ml:
            self.assertEqual(ml.lot_id, remaining_lot)

    def test_product_produce_4(self):
        """ Possibility to produce with a given raw material in multiple locations. """
        mo, _, p_final, p1, p2 = self.generate_mo(qty_final=1, qty_base_1=5)

        self.env['stock.quant']._update_available_quantity(p1, self.shelf_1, 2)
        self.env['stock.quant']._update_available_quantity(p1, self.shelf_2, 3)
        self.env['stock.quant']._update_available_quantity(p2, self.stock_location, 1)

        mo.action_assign()

        m_p1 = mo.move_raw_ids.filtered(lambda x: x.product_id == p1)
        ml_p1 = m_p1.move_line_ids
        ml_p2 = mo.move_raw_ids.filtered(lambda x: x.product_id == p2).move_line_ids

        self.assertEqual(len(ml_p1), 2)
        self.assertEqual(len(ml_p2), 1)

        # Produce baby!
        mo_form = Form(mo)
        mo_form.qty_producing = 1
        mo = mo_form.save()

        self.assertEqual(sorted(ml_p1.mapped('quantity')), [2.0, 3.0], 'Quantity should be 2.0 and 3.0')
        self.assertEqual(m_p1.quantity, 5.0, 'Total qty done should be 5.0')

        mo.button_mark_done()
        self.assertEqual(mo.state, 'done', "Production order should be in done state.")

    def test_finished_mo_quantity_readonly(self):
        """The produced quantity cannot be edited through the form of a done MO."""
        mo, _, _, p1, p2 = self.generate_mo(qty_final=1)
        self.assertEqual(len(mo), 1, 'MO should have been created')

        self.env['stock.quant']._update_available_quantity(p1, self.stock_location, 20)
        self.env['stock.quant']._update_available_quantity(p2, self.stock_location, 5)
        mo.action_assign()

        mo_form = Form(mo)
        mo_form.qty_producing = 2
        mo = mo_form.save()
        mo.button_mark_done()
        self.assertEqual(sum(mo.move_finished_ids.move_line_ids.mapped('quantity')), 2)
        self.assertTrue(mo.is_locked)

        mo.action_toggle_is_locked()
        self.assertFalse(mo.is_locked)
        mo_form = Form(mo)
        with self.assertRaisesRegex(AssertionError, "can't write on readonly field 'qty_producing'"):
            mo_form.qty_producing = 5
        self.assertAlmostEqual(sum(mo.move_finished_ids.move_line_ids.mapped('quantity')), 2)

    def test_consumption_warning_1(self):
        """ Checks the constraints of a strict BOM without tracking when playing around
        quantities to consume."""
        mo, _, _, p1, p2 = self.generate_mo(qty_final=1)
        self.assertEqual(len(mo), 1, 'MO should have been created')

        self.env['stock.quant']._update_available_quantity(p1, self.stock_location, 100)
        self.env['stock.quant']._update_available_quantity(p2, self.stock_location, 5)

        mo.action_assign()

        mo_form = Form(mo)

        # try adding another line for a bom product to increase the quantity
        mo_form.qty_producing = 1
        with mo_form.move_raw_ids.new() as line:
            line.product_id = p1
        mo = mo_form.save()
        details_operation_form = Form(mo.move_raw_ids[-1], view=self.env.ref('stock.view_stock_move_operations'))
        with details_operation_form.move_line_ids.new() as ml:
            ml.quantity = 1
        details_operation_form.save()

        # Won't accept to be done, instead return a wizard
        mo.button_mark_done()
        self.assertEqual(mo.state, 'confirmed')

        consumption_issues = mo._get_consumption_issues()
        action = mo._action_generate_consumption_wizard(consumption_issues)
        warning = Form(self.env['mrp.consumption.warning'].with_context(**action['context']))
        warning = warning.save()

        self.assertEqual(len(warning.mrp_consumption_warning_line_ids), 1)
        self.assertEqual(warning.mrp_consumption_warning_line_ids[0].product_consumed_qty_uom, 5)
        self.assertEqual(warning.mrp_consumption_warning_line_ids[0].product_expected_qty_uom, 4)

        # Force the warning
        warning.action_confirm()
        self.assertEqual(mo.state, 'done')

    def test_product_produce_10(self):
        """ Produce byproduct with serial, lot and not tracked.
        byproduct1 serial 1.0
        byproduct2 lot    2.0
        byproduct3 none   1.0 dozen
        Check qty producing update and moves finished values.
        """
        # Required for `byproduct_ids` to be visible in the view
        self.env.user.group_ids += self.env.ref('mrp.group_mrp_byproducts')
        self.byproduct1 = self.env['product.product'].create({
            'name': 'Byproduct 1',
            'is_storable': True,
            'tracking': 'serial'
        })
        self.serial_1 = self.env['stock.lot'].create({
            'product_id': self.byproduct1.id,
            'name': 'serial 1',
        })
        self.serial_2 = self.env['stock.lot'].create({
            'product_id': self.byproduct1.id,
            'name': 'serial 2',
        })

        self.byproduct2 = self.env['product.product'].create({
            'name': 'Byproduct 2',
            'is_storable': True,
            'tracking': 'lot',
        })
        self.lot_1 = self.env['stock.lot'].create({
            'product_id': self.byproduct2.id,
            'name': 'Lot 1',
        })
        self.lot_2 = self.env['stock.lot'].create({
            'product_id': self.byproduct2.id,
            'name': 'Lot 2',
        })

        self.byproduct3 = self.env['product.product'].create({
            'name': 'Byproduct 3',
            'is_storable': True,
        })

        with Form(self.bom_1) as bom:
            bom.product_qty = 1.0
            with bom.byproduct_ids.new() as bp:
                bp.product_id = self.byproduct1
                bp.product_qty = 1.0
            with bom.byproduct_ids.new() as bp:
                bp.product_id = self.byproduct2
                bp.product_qty = 2.0
            with bom.byproduct_ids.new() as bp:
                bp.product_id = self.byproduct3
                bp.product_qty = 2.0
                bp.uom_id = self.uom_dozen

        mo_form = Form(self.env['mrp.production'])
        mo_form.product_id = self.product_4
        mo_form.bom_id = self.bom_1
        mo_form.product_qty = 2
        mo = mo_form.save()

        mo.action_confirm()
        move_byproduct_1 = mo.move_finished_ids.filtered(lambda l: l.product_id == self.byproduct1)
        self.assertEqual(len(move_byproduct_1), 1)
        self.assertEqual(move_byproduct_1.product_uom_qty, 2.0)
        self.assertEqual(move_byproduct_1.quantity, 2)
        self.assertEqual(len(move_byproduct_1.move_line_ids), 2)

        move_byproduct_2 = mo.move_finished_ids.filtered(lambda l: l.product_id == self.byproduct2)
        self.assertEqual(len(move_byproduct_2), 1)
        self.assertEqual(move_byproduct_2.product_uom_qty, 4.0)
        self.assertEqual(move_byproduct_2.quantity, 4)
        self.assertEqual(len(move_byproduct_2.move_line_ids), 1)

        move_byproduct_3 = mo.move_finished_ids.filtered(lambda l: l.product_id == self.byproduct3)
        self.assertEqual(move_byproduct_3.product_uom_qty, 4.0)
        self.assertEqual(move_byproduct_3.quantity, 4)
        self.assertEqual(move_byproduct_3.uom_id, self.uom_dozen)
        self.assertEqual(len(move_byproduct_3.move_line_ids), 1)

        mo_form = Form(mo)
        mo_form.qty_producing = 1.0
        mo = mo_form.save()
        move_byproduct_1 = mo.move_finished_ids.filtered(lambda l: l.product_id == self.byproduct1)
        self.assertEqual(len(move_byproduct_1), 1)
        self.assertEqual(move_byproduct_1.product_uom_qty, 2.0)
        self.assertEqual(move_byproduct_1.quantity, 1)
        self.assertFalse(move_byproduct_1.picked)

        move_byproduct_2 = mo.move_finished_ids.filtered(lambda l: l.product_id == self.byproduct2)
        self.assertEqual(len(move_byproduct_2), 1)
        self.assertEqual(move_byproduct_2.product_uom_qty, 4.0)
        self.assertEqual(move_byproduct_2.quantity, 2)
        self.assertFalse(move_byproduct_2.picked)

        move_byproduct_3 = mo.move_finished_ids.filtered(lambda l: l.product_id == self.byproduct3)
        self.assertEqual(move_byproduct_3.product_uom_qty, 4.0)
        self.assertEqual(move_byproduct_3.quantity, 2.0)
        self.assertFalse(move_byproduct_3.picked)
        self.assertEqual(move_byproduct_3.uom_id, self.uom_dozen)

        details_operation_form = Form(move_byproduct_1, view=self.env.ref('stock.view_stock_move_operations'))
        with details_operation_form.move_line_ids.edit(0) as ml:
            ml.lot_id = self.serial_1
        details_operation_form.save()
        details_operation_form = Form(move_byproduct_2, view=self.env.ref('stock.view_stock_move_operations'))
        with details_operation_form.move_line_ids.edit(0) as ml:
            ml.lot_id = self.lot_1
        details_operation_form.save()
        action = mo.button_mark_done()
        backorder = Form(self.env['mrp.production.backorder'].with_context(**action['context']))
        backorder.save().action_backorder()
        mo2 = mo.production_group_id.production_ids[-1]

        mo_form = Form(mo2)
        mo_form.qty_producing = 1
        mo2 = mo_form.save()

        move_byproduct_1 = mo2.move_finished_ids.filtered(lambda l: l.product_id == self.byproduct1)
        self.assertEqual(len(move_byproduct_1), 1)
        self.assertEqual(move_byproduct_1.product_uom_qty, 1.0)
        self.assertEqual(move_byproduct_1.quantity, 1)
        self.assertFalse(move_byproduct_1.picked)

        move_byproduct_2 = mo2.move_finished_ids.filtered(lambda l: l.product_id == self.byproduct2)
        self.assertEqual(len(move_byproduct_2), 1)
        self.assertEqual(move_byproduct_2.product_uom_qty, 2.0)
        self.assertEqual(move_byproduct_2.quantity, 2)
        self.assertFalse(move_byproduct_2.picked)

        move_byproduct_3 = mo2.move_finished_ids.filtered(lambda l: l.product_id == self.byproduct3)
        self.assertEqual(move_byproduct_3.product_uom_qty, 2.0)
        self.assertEqual(move_byproduct_3.quantity, 2.0)
        self.assertFalse(move_byproduct_3.picked)
        self.assertEqual(move_byproduct_3.uom_id, self.uom_dozen)

        details_operation_form = Form(move_byproduct_1, view=self.env.ref('stock.view_stock_move_operations'))
        with details_operation_form.move_line_ids.edit(0) as ml:
            ml.lot_id = self.serial_2
            ml.quantity = 1
        details_operation_form.save()
        details_operation_form = Form(move_byproduct_2, view=self.env.ref('stock.view_stock_move_operations'))
        with details_operation_form.move_line_ids.edit(0) as ml:
            ml.lot_id = self.lot_2
        details_operation_form.save()
        details_operation_form = Form(move_byproduct_3, view=self.env.ref('stock.view_stock_move_operations'))
        with details_operation_form.move_line_ids.edit(0) as ml:
            ml.quantity = 3
        details_operation_form.save()

        mo2.button_mark_done()
        move_lines_byproduct_1 = (mo | mo2).move_finished_ids.filtered(lambda l: l.product_id == self.byproduct1).mapped('move_line_ids')
        move_lines_byproduct_2 = (mo | mo2).move_finished_ids.filtered(lambda l: l.product_id == self.byproduct2).mapped('move_line_ids')
        move_lines_byproduct_3 = (mo | mo2).move_finished_ids.filtered(lambda l: l.product_id == self.byproduct3).mapped('move_line_ids')
        self.assertEqual(move_lines_byproduct_1.filtered(lambda ml: ml.lot_id == self.serial_1).quantity, 1.0)
        self.assertEqual(move_lines_byproduct_1.filtered(lambda ml: ml.lot_id == self.serial_2).quantity, 1.0)
        self.assertEqual(move_lines_byproduct_2.filtered(lambda ml: ml.lot_id == self.lot_1).quantity, 2.0)
        self.assertEqual(move_lines_byproduct_2.filtered(lambda ml: ml.lot_id == self.lot_2).quantity, 2.0)
        self.assertEqual(sum(move_lines_byproduct_3.mapped('quantity')), 5.0)
        self.assertEqual(move_lines_byproduct_3.mapped('uom_id'), self.uom_dozen)

    def test_product_produce_11(self):
        """ Checks that, for a BOM with two components, when creating a manufacturing order for one
        finished products and without reserving, the produce wizards proposes the corrects lines
        even if we change the quantity to produce multiple times.
        """
        mo, bom, p_final, p1, p2 = self.generate_mo(qty_final=1)
        self.assertEqual(len(mo), 1, 'MO should have been created')

        self.env['stock.quant']._update_available_quantity(p1, self.stock_location, 4)
        self.env['stock.quant']._update_available_quantity(p2, self.stock_location, 1)

        mo.action_assign()
        mo.is_locked = False

        mo_form = Form(mo)
        mo_form.qty_producing = 3
        self.assertEqual(sum([x['quantity'] for x in mo_form.move_raw_ids._records]), 15, 'Update the produce quantity should change the components quantity.')
        mo = mo_form.save()
        mo_form = Form(mo)
        mo_form.qty_producing = 4
        self.assertEqual(sum([x['quantity'] for x in mo_form.move_raw_ids._records]), 20, 'Update the produce quantity should change the components quantity.')
        mo = mo_form.save()
        mo_form = Form(mo)
        mo_form.qty_producing = 1
        self.assertEqual(sum([x['quantity'] for x in mo_form.move_raw_ids._records]), 5, 'Update the produce quantity should change the components quantity.')
        mo = mo_form.save()
        # try adding another product that doesn't belong to the BoM
        with mo_form.move_raw_ids.new() as move:
            move.product_id = self.product_4
        mo = mo_form.save()
        details_operation_form = Form(mo.move_raw_ids[-1], view=self.env.ref('stock.view_stock_move_operations'))
        with details_operation_form.move_line_ids.new() as ml:
            ml.quantity = 10
        details_operation_form.save()
        # Check that this new product is not updated by qty_producing
        mo_form = Form(mo)
        mo_form.qty_producing = 2
        for move in mo_form.move_raw_ids._records:
            if move['product_id'] == self.product_4.id:
                self.assertEqual(move['quantity'], 10)
                break
        mo = mo_form.save()
        mo.button_mark_done()

    def test_byproduct_update_produced(self):
        """ Ensures that when the MO quantity to produce is updated, the
        by-products quantity are updated aswell when they are not produced yet,
        and the by-products quantity is NOT updated when already produced.
        """
        self.env.user.group_ids += self.env.ref('mrp.group_mrp_byproducts')
        byproduct1, byproduct2 = self.env['product.product'].create([{
            'name': f'byproduct{i}',
            'is_storable': True,
        } for i in [1, 2]])

        self.bom_1.product_qty = 1
        self.bom_1.byproduct_ids = [
            Command.create({
                'product_id': byproduct1.id,
                'product_qty': 1.0,
            }),
            Command.create({
                'product_id': byproduct2.id,
                'product_qty': 1.0,
            }),
        ]

        # Create a MO for 2 product_4
        mo_form = Form(self.env['mrp.production'])
        mo_form.product_id = self.product_4
        mo_form.bom_id = self.bom_1
        mo_form.product_qty = 2
        mo = mo_form.save()
        mo.action_confirm()
        self.assertRecordValues(mo.move_byproduct_ids, [
            {'product_id': byproduct1.id, 'quantity': 2, 'picked': False},
            {'product_id': byproduct2.id, 'quantity': 2, 'picked': False},
        ])

        # Update quantity to produce to 1 => Both by-product qty should be updated to 1 too.
        mo_form = Form(mo)
        mo_form.qty_producing = 1
        mo = mo_form.save()
        self.assertRecordValues(mo.move_byproduct_ids, [
            {'product_id': byproduct1.id, 'quantity': 1, 'picked': False},
            {'product_id': byproduct2.id, 'quantity': 1, 'picked': False},
        ])

        # Mark first by-product as produced and update MO qty to 2 => only
        # second by-product qty should be updated to 2.
        move_byproduct_1 = mo.move_finished_ids.filtered(lambda l: l.product_id == byproduct1)
        move_byproduct_1.picked = True
        mo_form = Form(mo)
        mo_form.qty_producing = 2
        mo = mo_form.save()
        self.assertRecordValues(mo.move_byproduct_ids, [
            {'product_id': byproduct1.id, 'quantity': 1, 'picked': True},
            {'product_id': byproduct2.id, 'quantity': 2, 'picked': False},
        ])

    def test_product_produce_duplicate_1(self):
        """ produce a finished product tracked by serial number 2 times with the
        same SN. Check that an error is raised the second time"""
        mo1, bom, p_final, p1, p2 = self.generate_mo(tracking_final='serial', qty_final=1, qty_base_1=1,)

        mo1.action_generate_serial()
        sn = mo1.lot_producing_ids
        mo1.button_mark_done()

        mo_form = Form(self.env['mrp.production'])
        mo_form.product_id = p_final
        mo_form.bom_id = bom
        mo_form.product_qty = 1
        mo2 = mo_form.save()
        mo2.action_confirm()

        mo_form = Form(mo2)
        with self.assertLogs(level="WARNING"):
            mo_form.lot_producing_ids.set(sn)
        mo2 = mo_form.save()
        with self.assertRaises(UserError):
            mo2.button_mark_done()

    def test_product_produce_duplicate_2(self):
        """ produce a finished product with component tracked by serial number 2
        times with the same SN. Check that an error is raised the second time"""
        mo1, bom, p_final, p1, p2 = self.generate_mo(tracking_base_2='serial', qty_final=1, qty_base_1=1,)
        sn = self.env['stock.lot'].create({
            'name': 'sn used twice',
            'product_id': p2.id,
        })
        mo_form = Form(mo1)
        mo_form.qty_producing = 1
        mo1 = mo_form.save()
        details_operation_form = Form(mo1.move_raw_ids[0], view=self.env.ref('stock.view_stock_move_operations'))
        with details_operation_form.move_line_ids.edit(0) as ml:
            ml.lot_id = sn
        details_operation_form.save()
        mo1.move_raw_ids.picked = True
        mo1.button_mark_done()

        mo_form = Form(self.env['mrp.production'])
        mo_form.product_id = p_final
        mo_form.bom_id = bom
        mo_form.product_qty = 1
        mo2 = mo_form.save()
        mo2.action_confirm()

        mo_form = Form(mo2)
        mo_form.qty_producing = 1
        mo2 = mo_form.save()
        details_operation_form = Form(mo2.move_raw_ids[0], view=self.env.ref('stock.view_stock_move_operations'))
        with details_operation_form.move_line_ids.edit(0) as ml:
            ml.lot_id = sn
        details_operation_form.save()
        mo2.move_raw_ids.picked = True
        with self.assertRaises(UserError):
            mo2.button_mark_done()

    def test_product_produce_duplicate_3(self):
        """ produce a finished product with by-product tracked by serial number 2
        times with the same SN. Check that an error is raised the second time"""
        finished_product = self.env['product.product'].create({'name': 'finished product'})
        byproduct = self.env['product.product'].create({'name': 'byproduct', 'tracking': 'serial'})
        component = self.env['product.product'].create({'name': 'component'})
        bom = self.env['mrp.bom'].create({
            'product_id': finished_product.id,
            'product_tmpl_id': finished_product.product_tmpl_id.id,
            'uom_id': finished_product.uom_id.id,
            'product_qty': 1.0,
            'type': 'normal',
            'bom_line_ids': [
                Command.create({'product_id': component.id, 'product_qty': 1}),
            ],
            'byproduct_ids': [
                Command.create({'product_id': byproduct.id, 'product_qty': 1, 'uom_id': byproduct.uom_id.id}),
            ]})
        mo_form = Form(self.env['mrp.production'])
        mo_form.product_id = finished_product
        mo_form.bom_id = bom
        mo_form.product_qty = 1
        mo = mo_form.save()
        mo.action_confirm()

        sn = self.env['stock.lot'].create({
            'name': 'sn used twice',
            'product_id': byproduct.id,
        })

        mo_form = Form(mo)
        mo_form.qty_producing = 1
        mo = mo_form.save()
        move_byproduct = mo.move_finished_ids.filtered(lambda m: m.product_id != mo.product_id)
        details_operation_form = Form(move_byproduct, view=self.env.ref('stock.view_stock_move_operations'))
        with details_operation_form.move_line_ids.edit(0) as ml:
            ml.lot_id = sn
        details_operation_form.save()
        mo.button_mark_done()

        mo_form = Form(self.env['mrp.production'])
        mo_form.product_id = finished_product
        mo_form.bom_id = bom
        mo_form.product_qty = 1
        mo2 = mo_form.save()
        mo2.action_confirm()

        mo_form = Form(mo2)
        mo_form.qty_producing = 1
        mo2 = mo_form.save()
        move_byproduct = mo2.move_finished_ids.filtered(lambda m: m.product_id != mo.product_id)
        move_byproduct.move_line_ids = [Command.create({'product_id': byproduct.id, 'lot_id': sn.id, 'quantity': 1})]
        with self.assertRaises(UserError):
            mo2.button_mark_done()

    def test_product_produce_duplicate_4(self):
        """ Consuming the same serial number two times should not give an error if
        a repair order of the first production has been made before the second one"""
        mo1, bom, p_final, p1, p2 = self.generate_mo(tracking_base_2='serial', qty_final=1, qty_base_1=1,)
        sn = self.env['stock.lot'].create({
            'name': 'sn used twice',
            'product_id': p2.id,
        })
        mo_form = Form(mo1)
        mo_form.qty_producing = 1
        mo1 = mo_form.save()
        details_operation_form = Form(mo1.move_raw_ids[0], view=self.env.ref('stock.view_stock_move_operations'))
        with details_operation_form.move_line_ids.edit(0) as ml:
            ml.lot_id = sn
        details_operation_form.save()
        mo1.move_raw_ids.picked = True
        mo1.button_mark_done()

        unbuild_form = Form(self.env['mrp.unbuild'])
        unbuild_form.product_id = p_final
        unbuild_form.bom_id = bom
        unbuild_form.product_qty = 1
        unbuild_form.mo_id = mo1
        unbuild_order = unbuild_form.save()
        unbuild_order.action_unbuild()

        mo_form = Form(self.env['mrp.production'])
        mo_form.product_id = p_final
        mo_form.bom_id = bom
        mo_form.product_qty = 1
        mo2 = mo_form.save()
        mo2.action_confirm()

        mo_form = Form(mo2)
        mo_form.qty_producing = 1
        mo2 = mo_form.save()
        details_operation_form = Form(mo2.move_raw_ids[0], view=self.env.ref('stock.view_stock_move_operations'))
        with details_operation_form.move_line_ids.edit(0) as ml:
            ml.lot_id = sn
        details_operation_form.save()
        mo2.move_raw_ids.picked = True
        mo2.button_mark_done()

    def test_product_produce_duplicate_5(self):
        """Produce a subassembly for the second time with the same serial
        after having unbuilt both the subassembly and finished good it was part of"""
        subassembly_product = self.env["product.product"].create(
            {
                "name": "Subassembly",
                "is_storable": True,
                "tracking": "serial",
            }
        )

        subassembly_sn = self.env["stock.lot"].create(
            {
                "name": "SN",
                "product_id": subassembly_product.id,
            }
        )

        subassembly_mo1_form = Form(self.env["mrp.production"])
        subassembly_mo1_form.product_id = subassembly_product
        subassembly_mo1 = subassembly_mo1_form.save()
        subassembly_mo1.action_confirm()
        subassembly_mo1.lot_producing_ids = subassembly_sn
        subassembly_mo1.button_mark_done()

        finished_good_product = self.env["product.product"].create(
            {
                "name": "Finished Good",
                "is_storable": True,
                "tracking": "serial",
            }
        )
        finished_good_product_bom = self.env["mrp.bom"].create(
            {
                "product_tmpl_id": finished_good_product.product_tmpl_id.id,
                "product_qty": 1,
                "type": "normal",
                "bom_line_ids": [
                    Command.create({"product_id": subassembly_product.id, "product_qty": 1}),
                ],
            }
        )
        finished_good_mo_form = Form(self.env["mrp.production"])
        finished_good_mo_form.product_id = finished_good_product
        finished_good_mo_form.bom_id = finished_good_product_bom
        finished_good_mo = finished_good_mo_form.save()
        finished_good_mo.action_confirm()
        finished_good_mo.qty_producing = 1
        finished_good_mo.action_generate_serial()
        finished_good_detailed_operations_form = Form(
            finished_good_mo.move_raw_ids[0],
            view=self.env.ref("stock.view_stock_move_operations"),
        )
        with finished_good_detailed_operations_form.move_line_ids.edit(0) as ml:
            ml.quantity = 1
            ml.lot_id = subassembly_sn
        finished_good_detailed_operations_form.save()
        finished_good_mo.move_raw_ids.picked = True
        finished_good_mo.button_mark_done()

        finished_good_ub_form = Form(self.env["mrp.unbuild"])
        finished_good_ub_form.mo_id = finished_good_mo
        finished_good_ub_form.lot_ids = finished_good_mo.lot_producing_ids[:1]
        finished_good_ub = finished_good_ub_form.save()
        finished_good_ub.action_unbuild()

        subassembly_ub_form = Form(self.env["mrp.unbuild"])
        subassembly_ub_form.mo_id = subassembly_mo1
        subassembly_ub_form.lot_ids = subassembly_mo1.lot_producing_ids[:1]
        subassembly_ub = subassembly_ub_form.save()
        subassembly_ub.action_unbuild()

        subassembly_mo2_form = Form(self.env["mrp.production"])
        subassembly_mo2_form.product_id = subassembly_product
        subassembly_mo2 = subassembly_mo2_form.save()
        subassembly_mo2.action_confirm()
        subassembly_mo2.lot_producing_ids = subassembly_sn
        subassembly_mo2.button_mark_done()

    def test_product_produce_duplicate_6(self):
        """Produce a product for the second time with the same serial
        after having unbuilt, scrapped and unscrapped the product"""
        product = self.env["product.product"].create(
            {
                "name": "Product",
                "is_storable": True,
                "tracking": "serial",
            }
        )

        sn = self.env["stock.lot"].create(
            {
                "name": "SN",
                "product_id": product.id,
            }
        )

        mo1_form = Form(self.env["mrp.production"])
        mo1_form.product_id = product
        mo1 = mo1_form.save()
        mo1.action_confirm()
        mo1.lot_producing_ids = sn
        mo1.button_mark_done()

        ub_form = Form(self.env["mrp.unbuild"])
        ub_form.mo_id = mo1
        ub_form.lot_ids = sn
        ub = ub_form.save()
        ub.action_unbuild()

        scrap = self.env['stock.move'].create({
            'is_scrap': True,
            'product_id': product.id,
            'lot_ids': sn.ids,
            'quantity': 1,
            'company_id': self.env.company.id,
            'location_id': self.stock_location.id,
            'location_dest_id': self.scrap_location.id,
        })
        scrap._action_scrap()

        unscrap_picking = self.env['stock.picking'].create({
            'picking_type_id': self.picking_type_int.id,
            'location_id': scrap.location_dest_id.id,
            'location_dest_id': scrap.location_id.id,
        })
        unscrap_move = self.env['stock.move'].create({
            'location_id': scrap.location_dest_id.id,
            'location_dest_id': scrap.location_id.id,
            'product_id': product.id,
            'uom_id': product.uom_id.id,
            'picking_id': unscrap_picking.id,
        })
        unscrap_picking.action_confirm()
        self.env['stock.move.line'].create({
            'move_id': unscrap_move.id,
            'product_id': unscrap_move.product_id.id,
            'lot_id': sn.id,
            'quantity': 1,
            'uom_id': unscrap_move.uom_id.id,
            'picking_id': unscrap_move.picking_id.id,
        })
        unscrap_picking.button_validate()

        mo2_form = Form(self.env["mrp.production"])
        mo2_form.product_id = product
        mo2 = mo2_form.save()
        mo2.action_confirm()
        mo2.lot_producing_ids = sn
        mo2.button_mark_done()

    def test_product_produce_12(self):
        """ Checks that, the production is robust against deletion of finished move."""
        mo, bom, p_final, p1, p2 = self.generate_mo(qty_final=1)
        self.assertEqual(len(mo), 1, 'MO should have been created')

        mo_form = Form(mo)
        mo_form.qty_producing = 1
        mo = mo_form.save()
        # remove the finished move from the available to be updated
        mo.move_finished_ids._action_done()
        mo.button_mark_done()

    def test_product_produce_13(self):
        """ Check that the production can be completed without any consumption."""
        product = self.env['product.product'].create({
            'name': 'Product no BoM',
            'is_storable': True,
        })
        mo_form = Form(self.env['mrp.production'])
        mo_form.product_id = product
        mo = mo_form.save()
        move = self.env['stock.move'].create({
            'product_id': self.product_2.id,
            'uom_id': self.uom_unit.id,
            'production_id': mo.id,
            'location_dest_id': self.output_location.id,
        })

        self.assertEqual(move.reference, mo.name)
        self.assertEqual(move.origin, mo._get_origin())
        self.assertEqual(move.production_group_id, mo.production_group_id)
        self.assertEqual(move.propagate_cancel, mo.propagate_cancel)
        self.assertFalse(move.raw_material_production_id)
        self.assertEqual(move.location_id, mo.production_location_id)
        self.assertEqual(move.date, mo.date_finished)
        self.assertEqual(move.date_deadline, mo.date_deadline)

        mo.move_raw_ids |= move
        mo.action_confirm()

        mo.qty_producing = 1
        mo.button_mark_done()
        self.assertEqual(mo.state, 'done')
        self.assertEqual(mo.qty_produced, 1)
        self.assertEqual(mo.move_raw_ids.state, 'cancel')
        # Check that the duplicated production does not have the same reference
        mo2 = mo.copy()
        self.assertNotEqual(mo2.reference_ids, mo.reference_ids)

    def test_product_produce_14(self):
        """ Check two component move with the same product are not merged."""
        product = self.env['product.product'].create({
            'name': 'Product no BoM',
            'is_storable': True,
        })
        mo_form = Form(self.env['mrp.production'])
        mo_form.product_id = product
        mo = mo_form.save()
        for i in range(2):
            move = self.env['stock.move'].create({
                'product_id': self.product_2.id,
                'uom_id': self.uom_unit.id,
                'production_id': mo.id,
                'location_id': self.stock_location.id,
                'location_dest_id': self.output_location.id,
            })
            mo.move_raw_ids |= move
        mo.action_confirm()
        self.assertEqual(len(mo.move_raw_ids), 2)

    def test_consumed_and_produced_in_operation(self):
        """
            Check if component and byproduct quantities correctly changes when we
            update the qty_producing and mark their respective operations from Consume
            In Operation as done directly through the WO record
        """
        self.env.user.group_ids += self.env.ref('mrp.group_mrp_byproducts')
        demo = self.env['product.product'].create({
            'name': 'DEMO'
        })
        comp1 = self.env['product.product'].create({
            'name': 'COMP1'
        })
        comp2 = self.env['product.product'].create({
            'name': 'COMP2'
        })
        comp3 = self.env['product.product'].create({
            'name': 'COMP3'
        })
        bprod1 = self.env['product.product'].create({
            'name': 'BPROD1'
        })
        bprod2 = self.env['product.product'].create({
            'name': 'BPROD2'
        })
        bprod3 = self.env['product.product'].create({
            'name': 'BPROD3'
        })
        work_center_1 = self.env['mrp.workcenter'].create({"name": "WorkCenter 1", "time_start": 11})
        work_center_2 = self.env['mrp.workcenter'].create({"name": "WorkCenter 2", "time_start": 12})
        work_center_3 = self.env['mrp.workcenter'].create({"name": "WorkCenter 3", "time_start": 13})
        bom = self.env['mrp.bom'].create({
            'product_id': demo.id,
            'product_tmpl_id': demo.product_tmpl_id.id,
            'uom_id': self.uom_unit.id,
            'product_qty': 1.0,
            'type': 'normal',
            'operation_ids': [
                Command.create({'name': 'OP1', 'workcenter_id': work_center_1.id, 'time_cycle': 12, 'sequence': 1}),
                Command.create({'name': 'OP2', 'workcenter_id': work_center_2.id, 'time_cycle': 18, 'sequence': 2}),
                Command.create({'name': 'OP3', 'workcenter_id': work_center_3.id, 'time_cycle': 24, 'sequence': 3})
            ]
        })
        self.env['mrp.bom.line'].create([
            {
                'product_id': comp.id,
                'product_qty': qty,
                'bom_id': bom.id,
                'operation_id': operation.id,
            } for (comp, qty, operation) in zip([comp1, comp2, comp3], [1.0, 2.0, 3.0], bom.operation_ids)
        ])
        self.env['mrp.bom.byproduct'].create([
            {
                'product_id': bprod.id,
                'product_qty': qty,
                'bom_id': bom.id,
                'operation_id': operation.id,
            } for (bprod, qty, operation) in zip([bprod1, bprod2, bprod3], [1.0, 2.0, 3.0], bom.operation_ids)
        ])

        def _change_qty_producing_and_finish_wo(mo, new_qty, wo_index):
            mo.qty_producing = new_qty
            self.assertEqual(mo.qty_producing, new_qty)
            wo = mo.workorder_ids.sorted()[wo_index]
            wo.button_start()
            wo.button_finish()

        mo_form = Form(self.env['mrp.production'])
        mo_form.bom_id = bom
        mo_form.product_qty = 5
        mo = mo_form.save()
        mo.action_confirm()
        self.assertRecordValues(mo.move_raw_ids + mo.move_byproduct_ids, [
            {'picked': False, 'quantity': 5},
            {'picked': False, 'quantity': 10},
            {'picked': False, 'quantity': 15},
            {'picked': False, 'quantity': 5},
            {'picked': False, 'quantity': 10},
            {'picked': False, 'quantity': 15},
        ])

        self.assertEqual(mo.qty_producing, 0)
        mo.qty_producing = 5
        self.assertEqual(mo.qty_producing, 5)
        self.assertRecordValues(mo.move_raw_ids + mo.move_byproduct_ids, [
            {'picked': False, 'quantity': 5},
            {'picked': False, 'quantity': 10},
            {'picked': False, 'quantity': 15},
            {'picked': False, 'quantity': 5},
            {'picked': False, 'quantity': 10},
            {'picked': False, 'quantity': 15},
        ])

        _change_qty_producing_and_finish_wo(mo, 4, 0)
        self.assertRecordValues(mo.move_raw_ids + mo.move_byproduct_ids, [
            {'picked': True, 'quantity': 4},
            {'picked': False, 'quantity': 10},
            {'picked': False, 'quantity': 15},
            {'picked': True, 'quantity': 4},
            {'picked': False, 'quantity': 10},
            {'picked': False, 'quantity': 15},
        ])

        _change_qty_producing_and_finish_wo(mo, 3, 1)
        self.assertRecordValues(mo.move_raw_ids + mo.move_byproduct_ids, [
            {'picked': True, 'quantity': 4},
            {'picked': True, 'quantity': 6},
            {'picked': False, 'quantity': 15},
            {'picked': True, 'quantity': 4},
            {'picked': True, 'quantity': 6},
            {'picked': False, 'quantity': 15},
        ])

        _change_qty_producing_and_finish_wo(mo, 2, 2)
        self.assertRecordValues(mo.move_raw_ids + mo.move_byproduct_ids, [
            {'picked': True, 'quantity': 4},
            {'picked': True, 'quantity': 6},
            {'picked': True, 'quantity': 6},
            {'picked': True, 'quantity': 4},
            {'picked': True, 'quantity': 6},
            {'picked': True, 'quantity': 6},
        ])

    def test_product_produce_uom(self):
        """ Produce a finished product tracked by serial number. Set another
        UoM on the bom. The produce wizard should keep the UoM of the product (unit)
        and quantity = 1."""
        plastic_laminate = self.env['product.product'].create({
            'name': 'Plastic Laminate',
            'is_storable': True,
            'uom_id': self.uom_unit.id,
            'tracking': 'serial',
        })
        ply_veneer = self.env['product.product'].create({
            'name': 'Ply Veneer',
            'is_storable': True,
            'uom_id': self.uom_unit.id,
        })
        bom = self.env['mrp.bom'].create({
            'product_tmpl_id': plastic_laminate.product_tmpl_id.id,
            'uom_id': self.uom_unit.id,
            'sequence': 1,
            'bom_line_ids': [Command.create({
                'product_id': ply_veneer.id,
                'product_qty': 1,
                'uom_id': self.uom_unit.id,
                'sequence': 1,
            })]
        })

        mo_form = Form(self.env['mrp.production'])
        mo_form.product_id = plastic_laminate
        mo_form.bom_id = bom
        mo_form.uom_id = self.uom_dozen
        mo_form.product_qty = 1
        mo = mo_form.save()

        final_product_lot = self.env['stock.lot'].create({
            'name': 'lot1',
            'product_id': plastic_laminate.id,
        })

        mo.action_confirm()
        mo.action_assign()
        self.assertEqual(mo.move_raw_ids.product_qty, 12, '12 units should be reserved.')

        # produce product
        mo.lot_producing_ids = final_product_lot
        mo.qty_producing = 1
        mo.set_qty_producing()

        move_line_raw = mo.move_raw_ids.mapped('move_line_ids').filtered(lambda m: m.quantity)
        self.assertEqual(move_line_raw.quantity, 1)
        self.assertEqual(move_line_raw.uom_id, self.uom_unit, 'Should be 1 unit since the tracking is serial.')

        mo._post_inventory()
        move_line_finished = mo.move_finished_ids.move_line_ids.filtered(lambda m: m.state == 'done' and m.quantity)
        self.assertEqual(move_line_finished.quantity, 1)
        self.assertEqual(move_line_finished.uom_id, self.uom_unit, 'Should be 1 unit since the tracking is serial.')

    def test_product_type_service_1(self):
        # Create finished product
        finished_product = self.env['product.product'].create({
            'name': 'Geyser',
            'is_storable': True,
        })

        # Create service type product
        product_raw = self.env['product.product'].create({
            'name': 'raw Geyser',
            'type': 'service',
        })

        # Create bom for finish product
        bom = self.env['mrp.bom'].create({
            'product_id': finished_product.id,
            'product_tmpl_id': finished_product.product_tmpl_id.id,
            'uom_id': self.uom_unit.id,
            'product_qty': 1.0,
            'type': 'normal',
            'bom_line_ids': [Command.clear(), Command.create({'product_id': product_raw.id})],
        })

        mo_form = Form(self.env['mrp.production'])
        mo_form.product_id = finished_product
        mo_form.bom_id = bom
        mo_form.uom_id = self.uom_unit
        mo_form.product_qty = 1
        mo = mo_form.save()

        # Check Mo is created or not
        self.assertTrue(mo, "Mo is created")

    def test_immediate_validate_1(self):
        """ In a production with a single available move raw, clicking on mark as done without filling any
        quantities should open a wizard asking to process all the reservation (so, the whole move).
        """
        mo, bom, p_final, p1, p2 = self.generate_mo(qty_final=1, qty_base_1=1, qty_base_2=1)
        self.env['stock.quant']._update_available_quantity(p1, self.stock_location_components, 5.0)
        self.env['stock.quant']._update_available_quantity(p2, self.stock_location_components, 5.0)
        mo.action_assign()
        res_dict = mo.button_mark_done()
        self.assertEqual(mo.move_raw_ids.mapped('state'), ['done', 'done'])
        self.assertEqual(mo.move_raw_ids.mapped('quantity'), [1, 1])
        self.assertEqual(mo.move_finished_ids.state, 'done')
        self.assertEqual(mo.move_finished_ids.quantity, 1)

    def test_immediate_validate_3(self):
        """ In a production with a serial number tracked product. Check that the immediate production only creates
        one unit of finished product. Test with reservation."""
        mo, bom, p_final, p1, p2 = self.generate_mo(tracking_final='serial', qty_final=2, qty_base_1=1, qty_base_2=1)
        self.env['stock.quant']._update_available_quantity(p1, self.stock_location_components, 5.0)
        self.env['stock.quant']._update_available_quantity(p2, self.stock_location_components, 5.0)
        mo.action_assign()
        res_dict = mo.action_generate_serial()
        self.assertEqual(res_dict.get('res_model'), 'mrp.production.serials')
        serials_wizard = Form.from_action(self.env, res_dict)
        serials_wizard.lot_name = 'sn#1'
        serials_wizard.lot_quantity = 1
        res_dict = serials_wizard.save().action_generate_serial_numbers()
        serials_wizard = Form.from_action(self.env, res_dict)
        serials_wizard.save().action_apply()
        action = mo.button_mark_done()
        self.assertEqual(action.get('res_model'), 'mrp.production.backorder')
        Form.from_action(self.env, action).save().action_backorder()
        self.assertEqual(mo.qty_producing, 1)
        self.assertEqual(mo.move_raw_ids.mapped('quantity'), [1, 1])
        self.assertEqual(len(mo.production_group_id.production_ids), 2)
        mo_backorder = mo.production_group_id.production_ids[-1]
        self.assertEqual(mo_backorder.product_qty, 1)
        self.assertEqual(mo_backorder.move_raw_ids.mapped('product_uom_qty'), [1, 1])

    def test_immediate_validate_4(self):
        """ In a production with a serial number tracked product. Check that the immediate production only creates
        one unit of finished product. Test without reservation."""
        mo, bom, p_final, p1, p2 = self.generate_mo(tracking_final='serial', qty_final=2, qty_base_1=1, qty_base_2=1)
        self.env['stock.quant']._update_available_quantity(p1, self.stock_location_components, 5.0)
        self.env['stock.quant']._update_available_quantity(p2, self.stock_location_components, 5.0)
        res_dict = mo.action_generate_serial()
        self.assertEqual(res_dict.get('res_model'), 'mrp.production.serials')
        serials_wizard = Form.from_action(self.env, res_dict)
        serials_wizard.lot_name = 'sn#1'
        serials_wizard.lot_quantity = 1
        res_dict = serials_wizard.save().action_generate_serial_numbers()
        serials_wizard = Form.from_action(self.env, res_dict)
        serials_wizard.save().action_apply()
        action = mo.button_mark_done()
        self.assertEqual(action.get('res_model'), 'mrp.production.backorder')
        Form.from_action(self.env, action).save().action_backorder()
        self.assertEqual(mo.qty_producing, 1)
        self.assertEqual(mo.move_raw_ids.mapped('quantity'), [1, 1])
        self.assertEqual(len(mo.production_group_id.production_ids), 2)
        mo_backorder = mo.production_group_id.production_ids[-1]
        self.assertEqual(mo_backorder.product_qty, 1)
        self.assertEqual(mo_backorder.move_raw_ids.mapped('product_uom_qty'), [1, 1])

    def test_immediate_validate_5(self):
        """Validate three productions at once."""
        mo1, bom, p_final, p1, p2 = self.generate_mo(qty_final=1, qty_base_1=1, qty_base_2=1)
        self.env['stock.quant']._update_available_quantity(p1, self.stock_location_components, 5.0)
        self.env['stock.quant']._update_available_quantity(p2, self.stock_location_components, 5.0)
        mo1.action_assign()
        mo2_form = Form(self.env['mrp.production'])
        mo2_form.product_id = p_final
        mo2_form.bom_id = bom
        mo2_form.product_qty = 1
        mo2 = mo2_form.save()
        mo2.action_confirm()
        mo2.action_assign()
        mo3_form = Form(self.env['mrp.production'])
        mo3_form.product_id = p_final
        mo3_form.bom_id = bom
        mo3_form.product_qty = 1
        mo3 = mo3_form.save()
        mo3.action_confirm()
        mo3.action_assign()
        mos = mo1 | mo2 | mo3
        mos.button_mark_done()
        self.assertEqual(mos.move_raw_ids.mapped('state'), ['done'] * 6)
        self.assertEqual(mos.move_raw_ids.mapped('quantity'), [1] * 6)
        self.assertEqual(mos.move_finished_ids.mapped('state'), ['done'] * 3)
        self.assertEqual(mos.move_finished_ids.mapped('quantity'), [1] * 3)

    def test_components_availability(self):
        def check_availability_state(state):
            self.assertEqual(mo.components_availability_state, state)
            MO = self.env['mrp.production']
            self.assertIn(mo, MO.search([('components_availability_state', '=', state)]))
            self.assertNotIn(mo, MO.search([('components_availability_state', '!=', state)]))

        self.bom_2.unlink()  # remove the kit bom of product_5
        now = fields.Datetime.now()
        mo_form = Form(self.env['mrp.production'])
        mo_form.bom_id = self.bom_3  # product_5 (2), product_4 (8), product_2 (12)
        mo_form.date_start = now
        mo = mo_form.save()
        self.assertEqual(mo.components_availability, False)  # no compute for draft
        mo.action_confirm()
        self.assertEqual(mo.components_availability, 'Not Available')

        tommorrow = fields.Datetime.now() + timedelta(days=1)
        after_tommorrow = fields.Datetime.now() + timedelta(days=2)
        move1 = self._create_move(
            self.product_5, self.supplier_location, self.stock_location,
            product_uom_qty=2, date=tommorrow
        )
        move2 = self._create_move(
            self.product_4, self.supplier_location, self.stock_location,
            product_uom_qty=8, date=tommorrow
        )
        move3 = self._create_move(
            self.product_2, self.supplier_location, self.stock_location,
            product_uom_qty=12, date=tommorrow
        )
        (move1 | move2 | move3)._action_confirm()

        mo.invalidate_recordset(['components_availability', 'components_availability_state'])
        self.assertEqual(mo.components_availability, f'Exp {format_date(self.env, tommorrow, date_format='MMM d')}')
        check_availability_state('late')

        mo.date_start = after_tommorrow

        self.assertEqual(mo.components_availability, f'Exp {format_date(self.env, tommorrow, date_format='MMM d')}')
        self.assertEqual(mo.components_availability_state, 'expected')
        check_availability_state('expected')

        (move1 | move2).picked = True
        (move1 | move2)._action_done()

        # Still expected because move3 not yet done
        self.assertEqual(mo.components_availability, f'Exp {format_date(self.env, tommorrow, date_format='MMM d')}')
        self.assertEqual(mo.components_availability_state, 'expected')
        check_availability_state('expected')

        move3.picked = True
        move3._action_done()

        mo.invalidate_recordset(['components_availability', 'components_availability_state'])
        self.assertEqual(mo.components_availability, 'Available')
        check_availability_state('available')

        mo.action_assign()

        self.assertEqual(mo.reservation_state, 'assigned')
        self.assertEqual(mo.components_availability, 'Available')
        check_availability_state('available')

    def test_immediate_validate_6(self):
        """In a production for a tracked product, clicking on mark as done without filling any quantities should
        pop up the immediate transfer wizard. Processing should choose a new lot for the finished product. """
        mo, bom, p_final, p1, p2 = self.generate_mo(qty_final=1, qty_base_1=1, qty_base_2=1, tracking_final='lot')
        self.env['stock.quant']._update_available_quantity(p1, self.stock_location_components, 5.0)
        self.env['stock.quant']._update_available_quantity(p2, self.stock_location_components, 5.0)
        mo.action_assign()
        mo.button_mark_done()
        self.assertEqual(mo.move_raw_ids.mapped('state'), ['done'] * 2)
        self.assertEqual(mo.move_raw_ids.mapped('quantity'), [1] * 2)
        self.assertEqual(mo.move_finished_ids.state, 'done')
        self.assertEqual(mo.move_finished_ids.quantity, 1)
        self.assertTrue(mo.move_finished_ids.move_line_ids.lot_id != False)

    def test_immediate_validate_uom(self):
        """In a production with a different uom than the finished product one, the
        immediate production wizard should fill the correct quantities. """
        p_final = self.env['product.product'].create({
            'name': 'final',
            'is_storable': True,
        })
        component = self.env['product.product'].create({
            'name': 'component',
            'is_storable': True,
        })
        bom = self.env['mrp.bom'].create({
            'product_id': p_final.id,
            'product_tmpl_id': p_final.product_tmpl_id.id,
            'uom_id': self.uom_unit.id,
            'product_qty': 1.0,
            'type': 'normal',
            'bom_line_ids': [Command.create({'product_id': component.id, 'product_qty': 1})],
        })
        self.env['stock.quant']._update_available_quantity(component, self.stock_location_components, 25.0)
        mo_form = Form(self.env['mrp.production'])
        mo_form.bom_id = bom
        mo_form.uom_id = self.uom_dozen
        mo_form.product_qty = 1
        mo = mo_form.save()
        mo.action_confirm()
        mo.action_assign()
        mo.button_mark_done()
        self.assertEqual(mo.move_raw_ids.state, 'done')
        self.assertEqual(mo.move_raw_ids.quantity, 12)
        self.assertEqual(mo.move_finished_ids.state, 'done')
        self.assertEqual(mo.move_finished_ids.quantity, 1)
        self.assertEqual(component.qty_available, 13)

    def test_immediate_validate_uom_2(self):
        """The rounding precision of a component should be based on the UoM used in the MO for this component,
        not on the produced product's UoM nor the default UoM of the component"""
        uom_L = self.env.ref('uom.product_uom_litre')
        uom_cL = self.env['uom.uom'].create({
            'name': 'cL',
            'relative_factor': 0.01,
            'relative_uom_id': uom_L.id,
        })

        product = self.env['product.product'].create({
            'name': 'SuperProduct',
            'uom_id': self.uom_unit.id,
        })
        consumable_component = self.env['product.product'].create({
            'name': 'Consumable Component',
            'type': 'consu',
            'uom_id': uom_cL.id,
        })
        storable_component = self.env['product.product'].create({
            'name': 'Storable Component',
            'is_storable': True,
            'uom_id': uom_cL.id,
        })
        self.env['stock.quant']._update_available_quantity(storable_component, self.stock_location, 100)

        # Despite the purpose of this test is to use multi uom
        # tests the production choose the right uoms on all models without
        # having the uom fields in the interface views
        self.env.user.group_ids -= self.env.ref('uom.group_uom')
        for component in [consumable_component, storable_component]:
            bom = self.env['mrp.bom'].create({
                'product_tmpl_id': product.product_tmpl_id.id,
                'bom_line_ids': [Command.create({
                    'product_id': component.id,
                    'product_qty': 0.2,
                    'uom_id': uom_L.id,
                })],
            })

            mo_form = Form(self.env['mrp.production'])
            mo_form.bom_id = bom
            mo = mo_form.save()
            mo.action_confirm()
            mo.button_mark_done()

            self.assertEqual(mo.move_raw_ids.product_uom_qty, 0.2)
            self.assertEqual(mo.move_raw_ids.quantity, 0.2)

    def test_copy(self):
        """ Check that copying a done production, create all the stock moves"""
        mo, bom, p_final, p1, p2 = self.generate_mo(qty_final=1, qty_base_1=1, qty_base_2=1)
        mo.action_confirm()
        mo_form = Form(mo)
        mo_form.qty_producing = 1
        mo = mo_form.save()
        mo.button_mark_done()
        self.assertEqual(mo.state, 'done')
        mo_copy = mo.copy()
        self.assertTrue(mo_copy.move_raw_ids)
        self.assertTrue(mo_copy.move_finished_ids)
        mo_copy.action_confirm()
        mo_form = Form(mo_copy)
        mo_form.qty_producing = 1
        mo_copy = mo_form.save()
        mo_copy.button_mark_done()
        self.assertEqual(mo_copy.state, 'done')

    def test_product_produce_different_uom(self):
        """ Check that for products tracked by lots,
        with component product UOM different from UOM used in the BOM,
        we do not create a new move line due to extra reserved quantity
        caused by decimal rounding conversions.
        """

        # the overall decimal accuracy is set to 3 digits
        precision = self.env.ref('uom.decimal_product_uom').sudo()
        precision.digits = 3

        # define L and ml, L has rounding .001 but ml has rounding .01
        # when producing e.g. 187.5ml, it will be rounded to .188L

        uom_ml = self.env['uom.uom'].create({
            'name': 'Test ml',
            'relative_factor': 1,
        })
        uom_L = self.env['uom.uom'].create({
            'name': 'Test Liters',
            'relative_factor': 1000,
            'relative_uom_id': uom_ml.id,
        })

        # create a product component and the final product using the component
        product_comp = self.env['product.product'].create({
            'name': 'Product Component',
            'is_storable': True,
            'tracking': 'lot',
            'uom_id': uom_L.id,
        })

        product_final = self.env['product.product'].create({
            'name': 'Product Final',
            'is_storable': True,
            'tracking': 'lot',
            'uom_id': uom_L.id,
        })

        # the products are tracked by lot, so we go through _generate_consumed_move_line
        self.env['stock.lot'].create({
            'name': 'Lot Final',
            'product_id': product_final.id,
        })

        lot_comp = self.env['stock.lot'].create({
            'name': 'Lot Component',
            'product_id': product_comp.id,
        })

        # update the quantity on hand for Component, in a lot
        self.env['stock.quant']._update_available_quantity(product_comp, self.stock_location, 1, lot_id=lot_comp)

        # create a BOM for Final, using Component
        test_bom = self.env['mrp.bom'].create({
            'product_id': product_final.id,
            'product_tmpl_id': product_final.product_tmpl_id.id,
            'uom_id': uom_L.id,
            'product_qty': 1.0,
            'type': 'normal',
            'bom_line_ids': [Command.create({
                'product_id': product_comp.id,
                'product_qty': 375.00,
                'uom_id': uom_ml.id
            })],
        })

        # create a MO for this BOM
        mo_product_final_form = Form(self.env['mrp.production'])
        mo_product_final_form.product_id = product_final
        mo_product_final_form.uom_id = uom_L
        mo_product_final_form.bom_id = test_bom
        mo_product_final_form.product_qty = 0.5
        mo_product_final_form = mo_product_final_form.save()

        mo_product_final_form.action_confirm()
        mo_product_final_form.action_assign()
        self.assertEqual(mo_product_final_form.reservation_state, 'assigned')

        # produce
        mo_product_final_form.button_mark_done()

        # check that in _generate_consumed_move_line,
        # we do not create an extra move line because
        # of a conversion 187.5ml = 0.188L
        # thus creating an extra line with 'product_uom_qty': 0.5
        self.assertEqual(len(mo_product_final_form.move_raw_ids.move_line_ids), 1, 'One move line should exist for the MO.')

    def test_mo_sn_warning(self):
        """ Checks that when a MO where the final product is tracked by serial, a warning pops up if
        the `lot_producting_id` has previously been used already (i.e. dupe SN). Also checks if a
        scrap linked to a MO has its sn warning correctly pop up.
        """
        mo, _, p_final, _, _ = self.generate_mo(tracking_final='serial', qty_base_1=1, qty_final=1)
        self.assertEqual(len(mo), 1, 'MO should have been created')

        sn1 = self.env['stock.lot'].create({
            'name': 'serial1',
            'product_id': p_final.id,
        })

        self.env['stock.quant']._update_available_quantity(p_final, self.stock_location, 1, lot_id=sn1)
        mo.lot_producing_ids = sn1

        warning = False
        warning = mo._onchange_lot_producing()
        self.assertTrue(warning, 'Reuse of existing serial number not detected')
        self.assertEqual(list(warning.keys())[0], 'warning', 'Warning message was not returned')

        mo.lot_producing_ids = self.env['stock.lot']
        mo.action_generate_serial()
        sn2 = mo.lot_producing_ids
        mo.button_mark_done()

        # scrap linked to MO but with wrong SN location
        scrap = self.env['stock.move'].create({
            'is_scrap': True,
            'product_id': p_final.id,
            'production_id': mo.id,
            'location_id': self.shelf_1.id,
            'location_dest_id': self.scrap_location.id,
            'company_id': self.env.company.id,
        })

        warning = False
        warning = scrap.onchange({'lot_ids': [Command.link(sn2.id)]}, ['lot_ids'], {'lot_ids': {'context': {}}})
        self.assertIn('Unavailable Serial numbers. Please correct the serial numbers encoded', warning.get('warning', {}).get('message'))

    def test_mo_assign_producing_lot(self):
        """ Checks that in an MO tracked by Lot the reservations of the raws are not
        modified if a LOT is assigned manually in the Form.
        """
        mo, _, p_final, comp1, comp2 = self.generate_mo(tracking_final='lot', tracking_base_1='serial', qty_base_1=1, qty_final=1, picking_type_id=self.picking_type_manu)
        self.assertEqual(len(mo), 1, 'MO should have been created')
        lot1, sn1 = self.env['stock.lot'].create([
            {
                'name': 'lot1',
                'product_id': p_final.id,
                'company_id': self.env.company.id,
            },
            {
                'name': 'sn1',
                'product_id': comp1.id,
                'company_id': self.env.company.id,
            },
        ])
        # make a reservation on the raw moves
        self.env['stock.quant']._update_available_quantity(comp1, self.stock_location, 1, lot_id=sn1)
        self.env['stock.quant']._update_available_quantity(comp2, self.stock_location, 1)
        mo.action_assign()
        self.assertEqual(mo.qty_producing, 0.0)
        self.assertRecordValues(mo.move_raw_ids, [
            {'product_id': comp2.id, 'quantity': 1, 'picked': False, 'lot_ids': []},
            {'product_id': comp1.id, 'quantity': 1, 'picked': False, 'lot_ids': sn1.ids},
        ])
        with Form(mo) as mo_form:
            mo_form.lot_producing_ids.add(lot1)
        self.assertEqual(mo.qty_producing, 0.0)
        self.assertEqual(mo.lot_producing_ids, lot1)
        self.assertRecordValues(mo.move_raw_ids, [
            {'product_id': comp2.id, 'quantity': 1, 'picked': False, 'lot_ids': []},
            {'product_id': comp1.id, 'quantity': 1, 'picked': False, 'lot_ids': sn1.ids},
        ])

    def test_a_multi_button_plan(self):
        """ Test batch methods (confirm/validate) of the MO with the same bom """
        self.bom_2.type = "normal"  # avoid to get the operation of the kit bom

        mo_3 = Form(self.env['mrp.production'])
        mo_3.bom_id = self.bom_3
        mo_3 = mo_3.save()

        self.assertEqual(len(mo_3.workorder_ids), 2)

        mo_3.button_plan()
        self.assertEqual(mo_3.state, 'draft')
        self.assertEqual(mo_3.workorder_ids[0].state, 'ready')  # No matter the MO Reservation state, the first WO is always ready

        mo_1 = Form(self.env['mrp.production'])
        mo_1.bom_id = self.bom_3
        mo_1 = mo_1.save()

        mo_2 = Form(self.env['mrp.production'])
        mo_2.bom_id = self.bom_3
        mo_2 = mo_2.save()

        self.assertEqual(mo_1.product_id, self.product_6)
        self.assertEqual(mo_2.product_id, self.product_6)
        self.assertEqual(len(self.bom_3.operation_ids), 2)
        self.assertEqual(len(mo_1.workorder_ids), 2)
        self.assertEqual(len(mo_2.workorder_ids), 2)

        (mo_1 | mo_2).action_confirm()
        (mo_1 | mo_2).button_plan()
        self.assertEqual(mo_1.state, 'confirmed')
        self.assertEqual(mo_2.state, 'confirmed')
        self.assertEqual(mo_1.workorder_ids[0].state, 'ready')
        self.assertEqual(mo_2.workorder_ids[0].state, 'ready')

        # produce
        (mo_1 | mo_2).button_mark_done()
        self.assertEqual(mo_1.state, 'done')
        self.assertEqual(mo_2.state, 'done')

    def test_workcenter_timezone(self):
        # Workcenter is based in Bangkok
        # Possible working hours are Monday to Friday, from 8:00 to 12:00 and from 13:00 to 17:00 (UTC+7)
        workcenter = self.workcenter_1
        workcenter.tz = 'Asia/Bangkok'
        # The test will try to plan some WO on next Monday. We need to unlink all
        # useless times off to ensure that nothing will disturb the slot reservation
        (workcenter.resource_calendar_id.global_leave_ids | workcenter.resource_calendar_id.leave_ids).unlink()

        bom = self.env['mrp.bom'].create({
            'product_tmpl_id': self.product_1.product_tmpl_id.id,
            'bom_line_ids': [Command.create({
                'product_id': self.product_2.id,
            })],
            'operation_ids': [
                Command.create({
                    'name': 'SuperOperation01',
                    'workcenter_id': workcenter.id,
                }),
                Command.create({
                    'name': 'SuperOperation01',
                    'workcenter_id': workcenter.id,
                }),
            ],
        })

        # Next Monday at 6:00 am UTC
        date_start = (fields.Datetime.now() + timedelta(days=7 - fields.Datetime.now().weekday())).replace(hour=6, minute=0, second=0)
        mo_form = Form(self.env['mrp.production'])
        mo_form.bom_id = bom
        mo_form.date_start = date_start
        mo = mo_form.save()

        mo.workorder_ids[0].duration_expected = 240
        mo.workorder_ids[1].duration_expected = 60

        mo.action_confirm()
        mo.button_plan(as_soon_as_possible=False)

        # Asia/Bangkok is UTC+7 and the start date is on Monday at 06:00 UTC (i.e., 13:00 UTC+7).
        # So, in Bangkok, the first workorder uses the entire Monday afternoon slot 13:00 - 17:00 UTC+7 (i.e., 06:00 - 10:00 UTC)
        # The second job uses the beginning of the Tuesday morning slot: 08:00 - 09:00 UTC+7 (i.e., 01:00 - 02:00 UTC)
        self.assertEqual(mo.workorder_ids[0].date_start, date_start)
        self.assertEqual(mo.workorder_ids[0].date_finished, date_start + timedelta(hours=4))
        tuesday = date_start + timedelta(days=1)
        self.assertEqual(mo.workorder_ids[1].date_start, tuesday.replace(hour=1))
        self.assertEqual(mo.workorder_ids[1].date_finished, tuesday.replace(hour=2))

    def test_update_duration_expected_ignores_other_workorders(self):
        """ Changing the expected duration of a planned workorder should not
        take the other workorders of the same workcenter into account. """
        workcenter = self.workcenter_1
        workcenter.tz = 'UTC'
        (workcenter.resource_calendar_id.global_leave_ids | workcenter.resource_calendar_id.leave_ids).unlink()
        # Next Monday at 8:00 am UTC
        date_start = (fields.Datetime.now() + timedelta(days=7 - fields.Datetime.now().weekday())).replace(hour=8, minute=0, second=0)
        mo = self.env['mrp.production'].create({
            'product_id': self.product_1.id,
            'date_start': date_start,
            'workorder_ids': [
                Command.create({
                    'name': f'Operation {i}',
                    'workcenter_id': workcenter.id,
                    'uom_id': self.product_1.uom_id.id,
                    'duration_expected': 60,
                })
                for i in range(3)
            ],
        })
        mo.action_confirm()
        mo.button_plan(as_soon_as_possible=False)
        self.assertEqual(mo.workorder_ids[0].date_finished, date_start + timedelta(hours=1))

        with Form(mo.workorder_ids[0]) as wo_form:
            wo_form.duration_expected = 65
        self.assertEqual(mo.workorder_ids[0].duration_expected, 65)
        self.assertEqual(mo.workorder_ids[0].date_finished, date_start + timedelta(minutes=65))

    def test_backorder_with_overconsumption(self):
        """ Check that the components of the backorder have the correct quantities
        when there is overconsumption in the initial MO
        """
        mo, _, _, _, _ = self.generate_mo(qty_final=30, qty_base_1=2, qty_base_2=3)
        mo.action_confirm()
        mo_form = Form(mo)
        mo_form.qty_producing = 10
        mo = mo_form.save()
        mo.move_raw_ids[0].quantity = 90
        mo.move_raw_ids[1].quantity = 70
        mo.move_raw_ids.picked = True
        action = mo.button_mark_done()
        warning = Form(self.env['mrp.consumption.warning'].with_context(**action['context'])).save()
        self.assertRecordValues(warning.mrp_consumption_warning_line_ids, [
            {'product_consumed_qty_uom': 90, 'product_expected_qty_uom': 30},
            {'product_consumed_qty_uom': 70, 'product_expected_qty_uom': 20},
        ])
        action = warning.action_confirm()
        backorder = Form(self.env['mrp.production.backorder'].with_context(**action['context']))
        backorder.save().action_backorder()
        mo_backorder = mo.production_group_id.production_ids[-1]

        # Check quantities of the original MO
        self.assertEqual(mo.product_uom_qty, 10.0)
        self.assertEqual(mo.qty_produced, 10.0)
        move_prod_1 = self.env['stock.move'].search([
            ('product_id', '=', mo.bom_id.bom_line_ids[0].product_id.id),
            ('raw_material_production_id', '=', mo.id)])
        move_prod_2 = self.env['stock.move'].search([
            ('product_id', '=', mo.bom_id.bom_line_ids[1].product_id.id),
            ('raw_material_production_id', '=', mo.id)])
        self.assertEqual(sum(move_prod_1.mapped('quantity')), 90.0)
        self.assertEqual(sum(move_prod_1.mapped('product_uom_qty')), 30.0)
        self.assertEqual(sum(move_prod_2.mapped('quantity')), 70.0)
        self.assertEqual(sum(move_prod_2.mapped('product_uom_qty')), 20.0)

        # Check quantities of the backorder MO
        self.assertEqual(mo_backorder.product_uom_qty, 20.0)
        move_prod_1_bo = self.env['stock.move'].search([
            ('product_id', '=', mo.bom_id.bom_line_ids[0].product_id.id),
            ('raw_material_production_id', '=', mo_backorder.id)])
        move_prod_2_bo = self.env['stock.move'].search([
            ('product_id', '=', mo.bom_id.bom_line_ids[1].product_id.id),
            ('raw_material_production_id', '=', mo_backorder.id)])
        self.assertEqual(sum(move_prod_1_bo.mapped('product_uom_qty')), 60.0)
        self.assertEqual(sum(move_prod_2_bo.mapped('product_uom_qty')), 40.0)

    def test_merge_then_qty_change_no_double_production(self):
        """ Test that a splitted production that is merged back together, then have its quantity
        changed and validated, does not create double the finished products"""
        mo, _bom, product, _c1, _c2 = self.generate_mo(qty_final=30, qty_base_1=1, qty_base_2=1)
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

    def test_qty_change_then_overproduction_no_inflated_production(self):
        """ Test that producing more than a reduced quantity to produce records exactly the
        produced quantity when the finished move demand is out of sync with product_qty"""
        mo = self.env['mrp.production'].create({'bom_id': self.bom_1.id, 'product_qty': 10.0})
        mo.action_confirm()
        with Form(mo) as mo_form:
            mo_form.qty_producing = 10.0
        mo.product_qty = 2.0
        finished_move = mo.move_finished_ids.filtered(lambda m: m.product_id == self.product_4)
        self.assertEqual(finished_move.product_uom_qty, 10.0)

        mo.with_context(skip_consumption=True, skip_backorder=True).button_mark_done()
        self.assertEqual(mo.state, 'done')
        self.assertEqual(finished_move.quantity, 10.0)

    def test_backorder_with_underconsumption(self):
        """ Check that the components of the backorder have the correct quantities
        when there is underconsumption in the initial MO
        """
        mo, _, _, p1, p2 = self.generate_mo(qty_final=20, qty_base_1=1, qty_base_2=1)
        mo.action_confirm()
        mo_form = Form(mo)
        mo_form.qty_producing = 10
        mo = mo_form.save()
        mo.move_raw_ids.filtered(lambda m: m.product_id == p1).quantity = 5
        mo.move_raw_ids.filtered(lambda m: m.product_id == p2).quantity = 10
        action = mo.button_mark_done()
        warning = Form(self.env['mrp.consumption.warning'].with_context(**action['context'])).save()
        self.assertRecordValues(warning.mrp_consumption_warning_line_ids, [
            {'product_consumed_qty_uom': 5, 'product_expected_qty_uom': 10},
        ])
        action = warning.action_confirm()
        backorder = Form(self.env['mrp.production.backorder'].with_context(**action['context']))
        backorder.save().action_backorder()
        mo_backorder = mo.production_group_id.production_ids[-1]

        # Check quantities of the original MO
        self.assertEqual(mo.product_uom_qty, 10.0)
        self.assertEqual(mo.qty_produced, 10.0)
        move_prod_1_done = mo.move_raw_ids.filtered(lambda m: m.product_id == p1)
        self.assertEqual(sum(move_prod_1_done.mapped('quantity')), 5)
        self.assertEqual(sum(move_prod_1_done.mapped('product_uom_qty')), 10)
        move_prod_2 = mo.move_raw_ids.filtered(lambda m: m.product_id == p2)
        self.assertEqual(sum(move_prod_2.mapped('quantity')), 10)
        self.assertEqual(sum(move_prod_2.mapped('product_uom_qty')), 10)

        # Check quantities of the backorder MO
        self.assertEqual(mo_backorder.product_uom_qty, 10.0)
        move_prod_1_bo = mo_backorder.move_raw_ids.filtered(lambda m: m.product_id == p1)
        move_prod_2_bo = mo_backorder.move_raw_ids.filtered(lambda m: m.product_id == p2)
        self.assertEqual(sum(move_prod_1_bo.mapped('product_uom_qty')), 10.0)
        self.assertEqual(sum(move_prod_2_bo.mapped('product_uom_qty')), 10.0)

    def test_state_workorders(self):
        bom = self.env['mrp.bom'].create({
            'product_id': self.product_4.id,
            'product_tmpl_id': self.product_4.product_tmpl_id.id,
            'uom_id': self.uom_unit.id,
            'product_qty': 1.0,
            'type': 'normal',
            'bom_line_ids': [
                Command.create({'product_id': self.product_2.id, 'product_qty': 1}),
            ],
            'operation_ids': [
                Command.create({
                    'name': 'amUgbidhaW1lIHBhcyBsZSBKUw==',
                    'workcenter_id': self.workcenter_1.id,
                    'time_cycle': 15,
                    'sequence': 1,
                }),
                Command.create({
                    'name': '137 Python',
                    'workcenter_id': self.workcenter_1.id,
                    'time_cycle': 1,
                    'sequence': 2,
                }),
            ],
        })

        self.env['stock.quant'].create({
            'location_id': self.stock_location_components.id,
            'product_id': self.product_2.id,
            'inventory_quantity': 10
        }).action_apply_inventory()

        mo = Form(self.env['mrp.production'])
        mo.bom_id = bom
        mo = mo.save()

        self.assertEqual(list(mo.workorder_ids.mapped("state")), ["ready", "ready"])  # default is ready

        mo.action_confirm()
        mo.action_assign()
        self.assertEqual(mo.move_raw_ids.state, "assigned")
        self.assertEqual(list(mo.workorder_ids.mapped("state")), ["ready", "blocked"])
        mo.do_unreserve()
        # No matter the MO Reservation state, the first WO is always ready
        self.assertEqual(list(mo.workorder_ids.mapped("state")), ["ready", "blocked"])

        mo.workorder_ids[0].unlink()

        self.assertEqual(list(mo.workorder_ids.mapped("state")), ["ready"])
        mo.action_assign()
        self.assertEqual(list(mo.workorder_ids.mapped("state")), ["ready"])

        mo.button_mark_done()
        self.assertEqual(list(mo.workorder_ids.mapped("state")), ["done"])

    def test_products_with_variants(self):
        """Check for product with different variants with same bom"""
        attribute = self.env['product.attribute'].create({
            'name': 'Test Attribute',
        })
        attribute_values = self.env['product.attribute.value'].create([{
            'name': 'Value 1',
            'attribute_id': attribute.id,
            'sequence': 1,
        }, {
            'name': 'Value 2',
            'attribute_id': attribute.id,
            'sequence': 2,
        }])
        product = self.env['product.template'].create({
            "attribute_line_ids": [
                [0, 0, {"attribute_id": attribute.id, "value_ids": [[6, 0, attribute_values.ids]]}]
            ],
            "name": "Product with variants",
        })

        variant_1 = product.product_variant_ids[0]
        variant_2 = product.product_variant_ids[1]

        component = self.env['product.template'].create({
            "name": "Component",
        })

        self.env['mrp.bom'].create({
            'product_id': False,
            'product_tmpl_id': product.id,
            'bom_line_ids': [
                Command.create({'product_id': component.product_variant_id.id, 'product_qty': 1}),
            ]
        })

        # First behavior to check, is changing the product (same product but another variant) after saving the MO a first time.
        mo_form_1 = Form(self.env['mrp.production'])
        mo_form_1.product_id = variant_1
        mo_1 = mo_form_1.save()
        mo_form_1 = Form(self.env['mrp.production'].browse(mo_1.id))
        mo_form_1.product_id = variant_2
        mo_1 = mo_form_1.save()
        mo_1.action_confirm()
        mo_1.action_assign()
        mo_form_1 = Form(self.env['mrp.production'].browse(mo_1.id))
        mo_form_1.qty_producing = 1
        mo_1 = mo_form_1.save()
        mo_1.button_mark_done()

        move_lines_1 = self.env['stock.move.line'].search([("reference", "=", mo_1.name)])
        move_finished_ids_1 = self.env['stock.move'].search([("production_id", "=", mo_1.id)])
        self.assertEqual(len(move_lines_1), 2, "There should only be 2 move lines: the component line and produced product line")
        self.assertEqual(len(move_finished_ids_1), 1, "There should only be 1 produced product for this MO")
        self.assertEqual(move_finished_ids_1.product_id, variant_2, "Incorrect variant produced")

        # Second behavior is changing the product before saving the MO
        mo_form_2 = Form(self.env['mrp.production'])
        mo_form_2.product_id = variant_1
        mo_form_2.product_id = variant_2
        mo_2 = mo_form_2.save()
        mo_2.action_confirm()
        mo_2.action_assign()
        mo_form_2 = Form(self.env['mrp.production'].browse(mo_2.id))
        mo_form_2.qty_producing = 1
        mo_2 = mo_form_2.save()
        mo_2.button_mark_done()

        move_lines_2 = self.env['stock.move.line'].search([("reference", "=", mo_2.name)])
        move_finished_ids_2 = self.env['stock.move'].search([("production_id", "=", mo_2.id)])
        self.assertEqual(len(move_lines_2), 2, "There should only be 2 move lines: the component line and produced product line")
        self.assertEqual(len(move_finished_ids_2), 1, "There should only be 1 produced product for this MO")
        self.assertEqual(move_finished_ids_2.product_id, variant_2, "Incorrect variant produced")

        # Third behavior is changing the product before saving the MO, then another time after
        mo_form_3 = Form(self.env['mrp.production'])
        mo_form_3.product_id = variant_1
        mo_form_3.product_id = variant_2
        mo_3 = mo_form_3.save()
        mo_form_3 = Form(self.env['mrp.production'].browse(mo_3.id))
        mo_form_3.product_id = variant_1
        mo_3 = mo_form_3.save()
        mo_3.action_confirm()
        mo_3.action_assign()
        mo_form_3 = Form(self.env['mrp.production'].browse(mo_3.id))
        mo_form_3.qty_producing = 1
        mo_3 = mo_form_3.save()
        mo_3.button_mark_done()

        move_lines_3 = self.env['stock.move.line'].search([("reference", "=", mo_3.name)])
        move_finished_ids_3 = self.env['stock.move'].search([("production_id", "=", mo_3.id)])
        self.assertEqual(len(move_lines_3), 2, "There should only be 2 move lines: the component line and produced product line")
        self.assertEqual(len(move_finished_ids_3), 1, "There should only be 1 produced product for this MO")
        self.assertEqual(move_finished_ids_3.product_id, variant_1, "Incorrect variant produced")

    def test_move_finished_onchanges(self):
        """ Test that move_finished_ids (i.e. produced products) are still correct even after
        multiple onchanges have changed the moves
        """

        product1 = self.env['product.product'].create({
            'name': 'Oatmeal Cookie',
        })
        product2 = self.env['product.product'].create({
            'name': 'Chocolate Chip Cookie',
        })

        # ===== product_id onchange checks ===== #
        # check product_id onchange without saving
        mo_form = Form(self.env['mrp.production'])
        mo_form.product_id = product1
        mo_form.product_id = product2
        mo = mo_form.save()
        self.assertEqual(len(mo.move_finished_ids), 1, 'Wrong number of finished product moves created')
        self.assertEqual(mo.move_finished_ids.product_id, product2, 'Wrong product to produce in finished product move')
        # check product_id onchange after saving
        mo_form = Form(self.env['mrp.production'].browse(mo.id))
        mo_form.product_id = product1
        mo = mo_form.save()
        self.assertEqual(len(mo.move_finished_ids), 1, 'Wrong number of finish product moves created')
        self.assertEqual(mo.move_finished_ids.product_id, product1, 'Wrong product to produce in finished product move')
        # check product_id onchange when mo._origin.product_id is unchanged
        mo_form = Form(self.env['mrp.production'].browse(mo.id))
        mo_form.product_id = product2
        mo_form.product_id = product1
        mo = mo_form.save()
        self.assertEqual(len(mo.move_finished_ids), 1, 'Wrong number of finish product moves created')
        self.assertEqual(mo.move_finished_ids.product_id, product1, 'Wrong product to produce in finished product move')

        # ===== product_qty onchange checks ===== #
        # check product_qty onchange without saving
        mo_form = Form(self.env['mrp.production'])
        mo_form.product_id = product1
        mo_form.product_qty = 5
        mo_form.product_qty = 10
        mo2 = mo_form.save()
        self.assertEqual(len(mo2.move_finished_ids), 1, 'Wrong number of finished product moves created')
        self.assertEqual(mo2.move_finished_ids.product_qty, 10, 'Wrong qty to produce for the finished product move')

        # check product_qty onchange after saving
        mo_form = Form(self.env['mrp.production'].browse(mo2.id))
        mo_form.product_qty = 5
        mo2 = mo_form.save()
        self.assertEqual(len(mo2.move_finished_ids), 1, 'Wrong number of finish product moves created')
        self.assertEqual(mo2.move_finished_ids.product_qty, 5, 'Wrong qty to produce for the finished product move')

        # check product_qty onchange when mo._origin.product_id is unchanged
        mo_form = Form(self.env['mrp.production'].browse(mo2.id))
        mo_form.product_qty = 10
        mo_form.product_qty = 5
        mo2 = mo_form.save()
        self.assertEqual(len(mo2.move_finished_ids), 1, 'Wrong number of finish product moves created')
        self.assertEqual(mo2.move_finished_ids.product_qty, 5, 'Wrong qty to produce for the finished product move')

        # ===== uom_id onchange checks ===== #
        mo_form = Form(self.env['mrp.production'])
        mo_form.product_id = product1
        mo_form.product_qty = 1
        mo_form.uom_id = self.env['uom.uom'].browse(self.ref('uom.product_uom_dozen'))
        mo3 = mo_form.save()
        self.assertEqual(len(mo3.move_finished_ids), 1, 'Wrong number of finish product moves created')
        self.assertEqual(mo3.move_finished_ids.product_qty, 12, 'Wrong qty to produce for the finished product move')

        # ===== bom_id onchange checks ===== #
        component = self.env['product.product'].create({
            "name": "Sugar",
        })

        bom1 = self.env['mrp.bom'].create({
            'product_id': False,
            'product_tmpl_id': product1.product_tmpl_id.id,
            'bom_line_ids': [
                Command.create({'product_id': component.id, 'product_qty': 1}),
            ]
        })

        bom2 = self.env['mrp.bom'].create({
            'product_id': False,
            'product_tmpl_id': product1.product_tmpl_id.id,
            'bom_line_ids': [
                Command.create({'product_id': component.id, 'product_qty': 10}),
            ]
        })
        # check bom_id onchange before product change
        mo_form = Form(self.env['mrp.production'])
        mo_form.bom_id = bom1
        mo_form.bom_id = bom2
        mo_form.product_id = product2
        mo4 = mo_form.save()
        self.assertFalse(mo4.bom_id, 'BoM should have been removed')
        self.assertEqual(len(mo4.move_finished_ids), 1, 'Wrong number of finished product moves created')
        self.assertEqual(mo4.move_finished_ids.product_id, product2, 'Wrong product to produce in finished product move')
        # check bom_id onchange after product change
        mo_form = Form(self.env['mrp.production'].browse(mo4.id))
        mo_form.product_id = product1
        mo_form.bom_id = bom1
        mo_form.bom_id = bom2
        mo4 = mo_form.save()
        self.assertEqual(len(mo4.move_finished_ids), 1, 'Wrong number of finish product moves created')
        self.assertEqual(mo4.move_finished_ids.product_id, product1, 'Wrong product to produce in finished product move')
        # check product_id onchange when mo._origin.product_id is unchanged
        mo_form = Form(self.env['mrp.production'].browse(mo4.id))
        mo_form.bom_id = bom2
        mo_form.bom_id = bom1
        mo4 = mo_form.save()
        self.assertEqual(len(mo4.move_finished_ids), 1, 'Wrong number of finish product moves created')
        self.assertEqual(mo4.move_finished_ids.product_id, product1, 'Wrong product to produce in finished product move')

    def test_compute_tracked_time_1(self):
        """
        Checks that the Duration Computation (`time_mode` of mrp.routing.workcenter) with value `auto` with Based On
        (`time_mode_batch`) set to 1 actually compute the time based on the last 1 operation, and not more.
        Create a first production in 15 minutes (expected should go from 60 to 15
        Create a second one in 10 minutes (expected should NOT go from 15 to 12.5, it should go from 15 to 10)
        """
        # First production, the default is 60 and there is 0 productions of that operation
        # Required for `workorder_ids` to be visible in the view
        self.env.user.group_ids += self.env.ref('mrp.group_mrp_routings')
        production_form = Form(self.env['mrp.production'])
        production_form.bom_id = self.bom_4
        production = production_form.save()
        self.assertEqual(production.workorder_ids[0].duration_expected, 60.0, "Default duration is 0+0+1*60.0")
        production.action_confirm()
        production.button_plan()
        # Production planned, time to start, I produce all the 1 product
        # 'invisible': [('state', '=', 'draft')]
        production_form = Form(production)
        production_form.qty_producing = 1
        production = production_form.save()
        production.workorder_ids[0].duration = 15
        production.button_mark_done()
        # It is saved and done, registered in the db. There are now 1 productions of that operation

        # Same production, let's see what the duration_expected is, last prod was 15 minutes for 1 item
        production_form = Form(self.env['mrp.production'])
        production_form.bom_id = self.bom_4
        production = production_form.save()
        self.assertEqual(production.workorder_ids[0].duration_expected, 15.0, "Duration is now 0+0+1*15")
        production.action_confirm()
        production.button_plan()
        # Production planned, time to start, I produce all the 1 product
        # 'invisible': [('state', '=', 'draft')]
        production_form = Form(production)
        production_form.qty_producing = 1
        production = production_form.save()
        production.workorder_ids[0].duration = 10
        production.button_mark_done()
        # It is saved and done, registered in the db. There are now 2 productions of that operation

        # Same production, let's see what the duration_expected is, last prod was 10 minutes for 1 item
        # Total average time would be 12.5 but we compute the duration based on the last 1 item
        production_form = Form(self.env['mrp.production'])
        production_form.bom_id = self.bom_4
        production = production_form.save()
        self.assertNotEqual(production.workorder_ids[0].duration_expected, 12.5, "Duration expected is based on the last 1 production, not last 2")
        self.assertEqual(production.workorder_ids[0].duration_expected, 10.0, "Duration is now 0+0+1*10")

    def test_compute_tracked_time_2_under_capacity(self):
        """
        Test that when tracking the 2 last production, if we make one with under capacity, and one with normal capacity,
        the two are equivalent (1 done with capacity 2 in 10mn = 2 done with capacity 2 in 10mn)
        """
        # Required for `workorder_ids` to be visible in the view
        self.env.user.group_ids += self.env.ref('mrp.group_mrp_routings')
        production_form = Form(self.env['mrp.production'])
        production_form.bom_id = self.bom_5
        production = production_form.save()
        production.action_confirm()
        production.button_plan()

        # Production planned, time to start, I produce all the 1 product
        # 'invisible': [('state', '=', 'draft')]
        production_form = Form(production)
        production_form.qty_producing = 1
        production = production_form.save()
        production.workorder_ids[0].duration = 10
        production.button_mark_done()
        # It is saved and done, registered in the db. There are now 1 productions of that operation

        # Same production, let's see what the duration_expected is, last prod was 10 minutes for 1 item
        production_form = Form(self.env['mrp.production'])
        production_form.bom_id = self.bom_5
        production_form.product_qty = 2  # We want to produce 2 items (the capacity) now
        production = production_form.save()
        self.assertNotEqual(production.workorder_ids[0].duration_expected, 20.0, "We made 1 item with capacity 2 in 10mn -> so 2 items shouldn't be double that")
        self.assertEqual(production.workorder_ids[0].duration_expected, 10.0, "Producing 1 or 2 items with capacity 2 is the same duration")
        production.action_confirm()
        production.button_plan()
        # Production planned, time to start, I produce all the 2 product
        # 'invisible': [('state', '=', 'draft')]
        production_form = Form(production)
        production_form.qty_producing = 2
        production = production_form.save()
        production.workorder_ids[0].duration = 10
        production.button_mark_done()
        # It is saved and done, registered in the db. There are now 2 productions of that operation but they have the same duration

        production_form = Form(self.env['mrp.production'])
        production_form.bom_id = self.bom_5
        production = production_form.save()
        self.assertNotEqual(production.workorder_ids[0].duration_expected, 15, "Producing 1 or 2 in 10mn with capacity 2 take the same amount of time : 10mn")
        self.assertEqual(production.workorder_ids[0].duration_expected, 10.0, "Duration is indeed (10+10)/2")

    def test_capacity_duration_expected(self):
        """
        Test that the duration expected is correctly computed when dealing with below or above capacity
        1 -> 10mn
        2 -> 10mn
        3 -> 20mn
        4 -> 20mn
        5 -> 30mn
        ...
        """
        # Required for `workorder_ids` to be visible in the view
        self.env.user.group_ids += self.env.ref('mrp.group_mrp_routings')
        production_form = Form(self.env['mrp.production'])
        production_form.bom_id = self.bom_6
        production = production_form.save()
        production.action_confirm()
        production.button_plan()

        # Production planned, time to start, I produce all the 1 product
        # 'invisible': [('state', '=', 'draft')]
        production_form = Form(production)
        production_form.qty_producing = 1
        production = production_form.save()
        production.workorder_ids[0].duration = 10
        production.button_mark_done()

        production_form = Form(self.env['mrp.production'])
        production_form.bom_id = self.bom_6
        production = production_form.save()
        # production_form.product_qty = 1 [BY DEFAULT]
        self.assertEqual(production.workorder_ids[0].duration_expected, 10.0, "Produce 1 with capacity 2, expected is 10mn for each run -> 10mn")
        production_form.product_qty = 2
        production = production_form.save()
        self.assertEqual(production.workorder_ids[0].duration_expected, 10.0, "Produce 2 with capacity 2, expected is 10mn for each run -> 10mn")

        production_form.product_qty = 3
        production = production_form.save()
        self.assertEqual(production.workorder_ids[0].duration_expected, 20.0, "Produce 3 with capacity 2, expected is 10mn for each run -> 20mn")

        production_form.product_qty = 4
        production = production_form.save()
        self.assertEqual(production.workorder_ids[0].duration_expected, 20.0, "Produce 4 with capacity 2, expected is 10mn for each run -> 20mn")

        production_form.product_qty = 5
        production = production_form.save()
        self.assertEqual(production.workorder_ids[0].duration_expected, 30.0, "Produce 5 with capacity 2, expected is 10mn for each run -> 30mn")

    def test_workorder_set_duration(self):
        """ Test that manually setting duration correctly creates/updates time_ids """
        mo = Form(self.env['mrp.production'])
        mo.bom_id = self.bom_4
        mo = mo.save()
        mo.action_confirm()

        workorder = mo.workorder_ids[0]
        expected_duration = workorder.duration_expected
        real_duration_under_expected = expected_duration / 2  # first value
        real_duration_increased_above_expected = 2 * expected_duration  # to create next 2 values
        real_duration_decreased = expected_duration * .75  # reduced amount that overlaps the last 2 values

        # update real duration to amount under expected duration
        workorder.duration = real_duration_under_expected
        self.assertEqual(len(workorder.time_ids), 1, "A time tracking value should have been created")
        self.assertEqual(workorder.time_ids[0].loss_type, 'productive', "Total duration < Expected duration => should be productive time")
        self.assertEqual(workorder.time_ids[0].duration, real_duration_under_expected, "Incorrect duration for time tracking value")

        # update real duration to amount above expected duration
        workorder.duration = real_duration_increased_above_expected
        self.assertEqual(len(workorder.time_ids), 3, "Two more time tracking values should have been created")
        self.assertEqual(workorder.time_ids[1].loss_type, 'productive', "Duration amount added under the expected duration should be productive time")
        self.assertEqual(workorder.time_ids[2].loss_type, 'performance', "Duration amount added above expected duration should be performance (i.e. reduced) time")
        self.assertEqual(workorder.time_ids[1].duration, expected_duration - real_duration_under_expected, "Added (productive) time should be expected duration - already existing duration")
        self.assertEqual(workorder.time_ids[2].duration, real_duration_increased_above_expected - expected_duration, "Added (reduced) time should be total duration - expected duration")

        # update real duration to amount below expected duration
        workorder.duration = real_duration_decreased
        # reducing time reverses the time_id order... so we reverse the check
        self.assertEqual(len(workorder.time_ids), 2, "One time tracking values should have been deleted")
        self.assertEqual(workorder.time_ids[1].loss_type, 'productive', "Original time tracking should be unchanged")
        self.assertEqual(workorder.time_ids[1].duration, real_duration_under_expected, "Original time tracking should be unchanged")
        self.assertEqual(workorder.time_ids[0].loss_type, 'productive', "Remaining time tracking should be productive")
        self.assertEqual(workorder.time_ids[0].duration, real_duration_decreased - real_duration_under_expected, "Time tracking duration should have been reduced to reflect new shorter duration")

    def test_duration_handles_overlaps_and_loss_types(self):
        """Duration must merge overlapping intervals by time type."""
        mo = Form(self.env['mrp.production'])
        mo.bom_id = self.bom_4
        mo = mo.save()
        mo.action_confirm()
        workorder = mo.workorder_ids[0]

        base_dt = datetime(2024, 1, 1, 8, 0, 0)
        productive_loss = self.env.ref('mrp.block_reason7')  # productive
        availability_loss = self.env.ref('mrp.block_reason0')  # availability

        self.env['mrp.workcenter.productivity'].create([
            {   # 08:00-09:00 productive (60 min)
                'workorder_id': workorder.id,
                'workcenter_id': workorder.workcenter_id.id,
                'loss_id': productive_loss.id,
                'date_start': base_dt,
                'date_end': base_dt + timedelta(hours=1),
            },
            {   # 08:30-09:30 productive - overlaps previous by 30 min
                'workorder_id': workorder.id,
                'workcenter_id': workorder.workcenter_id.id,
                'loss_id': productive_loss.id,
                'date_start': base_dt + timedelta(minutes=30),
                'date_end': base_dt + timedelta(hours=1, minutes=30),
            },
            {   # 09:00-10:00 availability (60 min) - must NOT be counted in the same interval
                'workorder_id': workorder.id,
                'workcenter_id': workorder.workcenter_id.id,
                'loss_id': availability_loss.id,
                'date_start': base_dt + timedelta(hours=1, minutes=30),
                'date_end': base_dt + timedelta(hours=2, minutes=30),
            },
        ])

        # Merged productive pool: 08:00-09:30 = 90 min (overlap deduplicated)
        # Availability alone = 60 min
        self.assertAlmostEqual(
            workorder.duration, 150.0, places=1,
            msg="Overlapping productive intervals must be merged; availability must be completelly added",
        )

    def test_propagate_quantity_on_backorders(self):
        """Create a MO for a product with several work orders.
        Produce different quantities to test quantity propagation and workorder cancellation.
        """

        # setup test

        work_center_1 = self.env['mrp.workcenter'].create({"name": "WorkCenter 1", "time_start": 11})
        work_center_2 = self.env['mrp.workcenter'].create({"name": "WorkCenter 2", "time_start": 12})
        work_center_3 = self.env['mrp.workcenter'].create({"name": "WorkCenter 3", "time_start": 13})

        product = self.env['product.template'].create({"name": "Finished Product"})
        component_1 = self.env['product.template'].create({"name": "Component 1", "is_storable": True})
        component_2 = self.env['product.template'].create({"name": "Component 2", "is_storable": True})
        component_3 = self.env['product.template'].create({"name": "Component 3", "is_storable": True})

        self.env['stock.quant'].create({
            "product_id": component_1.product_variant_id.id,
            "location_id": self.stock_location.id,
            "quantity": 100
        })
        self.env['stock.quant'].create({
            "product_id": component_2.product_variant_id.id,
            "location_id": self.stock_location.id,
            "quantity": 100
        })
        self.env['stock.quant'].create({
            "product_id": component_3.product_variant_id.id,
            "location_id": self.stock_location.id,
            "quantity": 100
        })

        self.env['mrp.bom'].create({
            "product_tmpl_id": product.id,
            "product_id": False,
            "product_qty": 1,
            "bom_line_ids": [
                [0, 0, {"product_id": component_1.product_variant_id.id, "product_qty": 1}],
                [0, 0, {"product_id": component_2.product_variant_id.id, "product_qty": 1}],
                [0, 0, {"product_id": component_3.product_variant_id.id, "product_qty": 1}]
            ],
            "operation_ids": [
                [0, 0, {"name": "Operation 1", "workcenter_id": work_center_1.id}],
                [0, 0, {"name": "Operation 2", "workcenter_id": work_center_2.id}],
                [0, 0, {"name": "Operation 3", "workcenter_id": work_center_3.id}]
            ]
        })

        # create a manufacturing order for 20 products

        mo_form = Form(self.env['mrp.production'])
        mo_form.product_id = product.product_variant_id
        mo_form.product_qty = 20
        mo = mo_form.save()

        self.assertEqual(mo.state, 'draft')
        mo.action_confirm()

        wo_1, wo_2, wo_3 = mo.workorder_ids
        self.assertEqual(mo.state, 'confirmed')
        self.assertEqual(wo_1.state, 'ready')
        self.assertEqual(wo_1.duration_expected, 11 + 20 * 60)

        # produce 20 / 10 / 5 on workorders, create backorder

        wo_1.button_start()
        wo_1.qty_producing = 20
        self.assertEqual(mo.state, 'progress')
        self.assertEqual(wo_1.duration_expected, 11 + 20 * 60)
        wo_1.button_finish()

        wo_2.button_start()
        wo_2.qty_producing = 10
        self.assertEqual(wo_2.duration_expected, 12 + 20 * 60)
        wo_2.button_finish()

        wo_3.button_start()
        wo_3.qty_producing = 5
        self.assertEqual(wo_3.duration_expected, 13 + 20 * 60)
        wo_3.button_finish()

        self.assertEqual(mo.state, 'to_close')
        mo.button_mark_done()

        bo = self.env['mrp.production.backorder'].create({
            "mrp_production_backorder_line_ids": [
                [0, 0, {"mrp_production_id": mo.id, "to_backorder": True}]
            ]
        })
        bo.action_backorder()

        self.assertEqual(mo.state, 'done')

        mo_2 = mo.production_group_id.production_ids - mo
        wo_5, wo_6, wo_4 = mo_2.workorder_ids

        self.assertEqual(wo_4.state, 'cancel')
        self.assertEqual(wo_5.duration_expected, 12 + 10 * 60)

        # produce 10 / 5, create backorder

        wo_5.button_start()
        wo_5.qty_producing = 10
        self.assertEqual(mo_2.state, 'progress')
        wo_5.button_finish()

        wo_6.button_start()
        wo_6.qty_producing = 5
        wo_6.button_finish()

        self.assertEqual(mo_2.state, 'to_close')
        mo_2.button_mark_done()

        bo = self.env['mrp.production.backorder'].create({
            "mrp_production_backorder_line_ids": [
                [0, 0, {"mrp_production_id": mo_2.id, "to_backorder": True}]
            ]
        })
        bo.action_backorder()

        self.assertEqual(mo_2.state, 'done')

        mo_3 = mo.production_group_id.production_ids - (mo | mo_2)
        wo_9, wo_7, wo_8 = mo_3.workorder_ids

        self.assertEqual(wo_7.state, 'cancel')
        self.assertEqual(wo_8.state, 'cancel')
        self.assertEqual(wo_9.duration_expected, 13 + 10 * 60)

        # produce 10 and finish work

        wo_9.button_start()
        wo_9.qty_producing = 10
        self.assertEqual(mo_3.state, 'progress')
        wo_9.button_finish()

        self.assertEqual(mo_3.state, 'to_close')
        mo_3.button_mark_done()
        self.assertEqual(mo_3.state, 'done')

    def test_planning_workorder(self):
        """
            Check that the fastest work center is used when planning the workorder.
            - create two work centers with similar production capacity
                but the work_center_2 with a longer start and stop time.
            1:/ produce 2 units > work_center_1 faster because
                it does not need much time to start and to finish the production.
            2/ - update the production capacity of the work_center_2 to 4
                - produce 4 units > work_center_2 faster because
                it must do a single cycle while the work_center_1 have to do two cycles.
        """
        workcenter_1 = self.env['mrp.workcenter'].create({
            'name': 'wc1',
            'time_start': 1,
            'time_stop': 1,
            'time_efficiency': 100,
        })

        workcenter_2 = self.env['mrp.workcenter'].create({
            'name': 'wc2',
            'time_start': 10,
            'time_stop': 5,
            'time_efficiency': 100,
            'alternative_workcenter_ids': [workcenter_1.id]
        })

        for workcenter in [workcenter_1, workcenter_2]:
            self.env['mrp.workcenter.capacity'].create({
                'workcenter_id': workcenter.id,
                'uom_id': self.uom_unit.id,
                'capacity': 2,
                'time_start': workcenter.time_start,
                'time_stop': workcenter.time_stop,
            })

        product_to_build = self.env['product.product'].create({
            'name': 'final product',
            'is_storable': True,
        })

        product_to_use = self.env['product.product'].create({
            'name': 'component',
            'is_storable': True,
        })

        bom = self.env['mrp.bom'].create({
            'product_id': product_to_build.id,
            'product_tmpl_id': product_to_build.product_tmpl_id.id,
            'uom_id': self.uom_unit.id,
            'product_qty': 1.0,
            'type': 'normal',
            'operation_ids': [
                Command.create({'name': 'Test', 'workcenter_id': workcenter_2.id, 'time_cycle': 60, 'sequence': 1}),
            ],
            'bom_line_ids': [
                Command.create({'product_id': product_to_use.id, 'product_qty': 1}),
            ]})

        #MO_1
        mo_form = Form(self.env['mrp.production'])
        mo_form.product_id = product_to_build
        mo_form.bom_id = bom
        mo_form.product_qty = 2
        mo = mo_form.save()
        mo.action_confirm()
        mo.button_plan()
        self.assertEqual(mo.workorder_ids[0].workcenter_id.id, workcenter_1.id, 'workcenter_1 is faster than workcenter_2 to manufacture 2 units')
        # Unplan the mo to prevent the first workcenter from being busy
        mo.button_unplan()

        # Update the production capcity
        self.env['mrp.workcenter.capacity'].search([
            ('workcenter_id', '=', workcenter_2.id),
            ('product_id', '=', False),
            ('uom_id', '=', self.uom_unit.id)
        ]).capacity = 4

        #MO_2
        mo_form = Form(self.env['mrp.production'])
        mo_form.product_id = product_to_build
        mo_form.bom_id = bom
        mo_form.product_qty = 4
        mo_2 = mo_form.save()
        mo_2.action_confirm()
        mo_2.button_plan()
        self.assertEqual(mo_2.workorder_ids[0].workcenter_id.id, workcenter_2.id, 'workcenter_2 is faster than workcenter_1 to manufacture 4 units')

    def test_timers_after_cancelling_mo(self):
        """
            Check that the timers in the workorders are stopped after the cancellation of the MO
        """
        self._handle_workorder_compatibility()
        mo_form = Form(self.env['mrp.production'])
        mo_form.bom_id = self.bom_2
        mo_form.product_qty = 1
        mo = mo_form.save()
        mo.action_confirm()
        mo.button_plan()

        wo = mo.workorder_ids
        wo.button_start()
        mo.action_cancel()
        self.assertEqual(mo.state, 'cancel', 'Manufacturing order should be cancelled.')
        self.assertEqual(wo.state, 'cancel', 'Workorders should be cancelled.')
        self.assertTrue(mo.workorder_ids.time_ids.date_end, 'The timers must stop after the cancellation of the MO')

    def test_manual_duration(self):
        production_form = Form(self.env['mrp.production'])
        production_form.product_id = self.bom_4.product_id
        production_form.bom_id = self.bom_4
        production_form.product_qty = 1
        production_form.uom_id = self.bom_4.product_id.uom_id

        production = production_form.save()
        production.action_confirm()

        production_form = Form(production)
        production_form.qty_producing = 1
        production = production_form.save()
        production.button_mark_done()

        self.assertEqual(production.duration, production.workorder_ids.duration_expected)

    def test_starting_wo_twice(self):
        """
            Check that the work order is started only once when clicking the start button several times.
        """
        self._handle_workorder_compatibility()
        # Required for `workorder_ids` to be visible in the view
        self.env.user.group_ids += self.env.ref('mrp.group_mrp_routings')
        production_form = Form(self.env['mrp.production'])
        production_form.bom_id = self.bom_2
        production_form.product_qty = 1
        production = production_form.save()
        production_form = Form(production)
        with production_form.workorder_ids.new() as wo:
            wo.name = 'OP1'
            wo.workcenter_id = self.workcenter_1
            wo.duration_expected = 40
        production = production_form.save()
        production.action_confirm()
        production.button_plan()
        production.workorder_ids[0].button_start()
        production.workorder_ids[0].button_start()
        self.assertEqual(len(production.workorder_ids[0].time_ids.filtered(lambda t: t.date_start and not t.date_end)), 1)

    def test_qty_update_and_method_reservation(self):
        """
        When the reservation method of Manufacturing is 'manual', updating the
        quantity of a confirmed MO shouldn't trigger the reservation of the
        components
        """
        warehouse = self.env['stock.warehouse'].search([('company_id', '=', self.env.company.id)], order='id', limit=1)
        warehouse.manu_type_id.reservation_method = 'manual'

        for product in self.product_1 + self.product_2:
            product.is_storable = True
            self.env['stock.quant']._update_available_quantity(product, warehouse.lot_stock_id, 10)

        mo_form = Form(self.env['mrp.production'])
        mo_form.bom_id = self.bom_1
        mo = mo_form.save()
        mo.action_confirm()

        self.assertFalse(mo.move_raw_ids.move_line_ids)

        wizard = self.env['change.production.qty'].create({
            'mo_id': mo.id,
            'product_qty': 5,
        })
        wizard.change_prod_qty()

        self.assertFalse(mo.move_raw_ids.move_line_ids)

    def test_source_and_child_mo(self):
        """
        Suppose three manufactured products A, B and C. C is a component of B
        and B is a component of A. If B and C have the routes MTO + Manufacture,
        when producing one A, it should generate a MO for B and C. Moreover,
        starting from one of the MOs, we should be able to find the source/child
        MO.
        (The test checks the flow in 1-step, 2-steps and 3-steps manufacturing)
        """
        warehouse = self.env['stock.warehouse'].search([('company_id', '=', self.env.company.id)], limit=1)
        mto_route = warehouse.mto_pull_id.route_id
        manufacture_route = warehouse.manufacture_pull_id.route_id
        mto_route.active = True

        grandparent, parent, child = self.env['product.product'].create([{
            'name': n,
            'is_storable': True,
            'route_ids': [(6, 0, mto_route.ids + manufacture_route.ids)],
        } for n in ['grandparent', 'parent', 'child']])
        component = self.env['product.product'].create({
            'name': 'component',
            'type': 'consu',
        })

        self.env['mrp.bom'].create([{
            'product_tmpl_id': finished_product.product_tmpl_id.id,
            'product_qty': 1,
            'type': 'normal',
            'bom_line_ids': [
                Command.create({'product_id': compo.id, 'product_qty': 1}),
            ],
        } for finished_product, compo in [(grandparent, parent), (parent, child), (child, component)]])
        none_production = self.env['mrp.production']
        for steps, case_description, in [('mrp_one_step', '1-step Manufacturing'), ('pbm', '2-steps Manufacturing'), ('pbm_sam', '3-steps Manufacturing')]:
            warehouse.manufacture_steps = steps
            warehouse.manufacture_mto_pull_id.procure_method = "make_to_order"
            grandparent_production_form = Form(self.env['mrp.production'])
            grandparent_production_form.product_id = grandparent
            grandparent_production = grandparent_production_form.save()
            grandparent_production.action_confirm()

            child_production, parent_production = self.env['mrp.production'].search([('product_id', 'in', (parent + child).ids)], order='id desc', limit=2)

            for source_mo, mo, product, child_mo in [(none_production, grandparent_production, grandparent, parent_production),
                                                     (grandparent_production, parent_production, parent, child_production),
                                                     (parent_production, child_production, child, none_production)]:

                self.assertEqual(mo.product_id, product, '[%s] There should be a MO for product %s' % (case_description, product.display_name))
                self.assertEqual(mo.mrp_production_source_count, len(source_mo), '[%s] Incorrect value for product %s' % (case_description, product.display_name))
                self.assertEqual(mo.mrp_production_child_count, len(child_mo), '[%s] Incorrect value for product %s' % (case_description, product.display_name))

                source_action = mo.action_view_mrp_production_sources()
                child_action = mo.action_view_mrp_production_childs()
                self.assertEqual(source_action.get('res_id', False), source_mo.id, '[%s] Incorrect value for product %s' % (case_description, product.display_name))
                self.assertEqual(child_action.get('res_id', False), child_mo.id, '[%s] Incorrect value for product %s' % (case_description, product.display_name))

    @freeze_time('2022-06-28 08:00')
    def test_replan_workorders01(self):
        """
        Create two MO, each one with one WO. Set the same scheduled start date
        to each WO during the creation of the MO. A warning will be displayed.
        -> The user replans one of the WO: the warnings should disappear and the
        WO should be postponed.
        """
        # Required for `workorder_ids` to be visible in the view
        self.env.user.group_ids += self.env.ref('mrp.group_mrp_routings')
        mos = self.env['mrp.production']
        for _ in range(2):
            mo_form = Form(self.env['mrp.production'])
            mo_form.bom_id = self.bom_4
            mo_form.save()
            with mo_form.workorder_ids.edit(0) as wo_line:
                wo_line.date_start = datetime.now()
            mos += mo_form.save()
        mos.action_confirm()

        mo_01, mo_02 = mos
        wo_01 = mo_01.workorder_ids
        wo_02 = mo_02.workorder_ids

        self.assertTrue(wo_01.has_conflicts)
        self.assertTrue(wo_02.has_conflicts)

        wo_02.action_replan()

        (wo_01 + wo_02).invalidate_recordset(['has_conflicts'])  # missing dependencies on field
        self.assertFalse(wo_01.has_conflicts)
        self.assertFalse(wo_02.has_conflicts)
        self.assertEqual(wo_01.date_finished, wo_02.date_start)

    @freeze_time('2022-06-28 08:00')
    def test_replan_workorders02(self):
        """
        Create two MO, each one with one WO. Set the same scheduled start date
        to each WO after the creation of the MO. A warning will be displayed.
        -> The user replans one of the WO: the warnings should disappear and the
        WO should be postponed.
        """
        # Required for `workorder_ids` to be visible in the view
        self.env.user.group_ids += self.env.ref('mrp.group_mrp_routings')
        mos = self.env['mrp.production']
        for _ in range(2):
            mo_form = Form(self.env['mrp.production'])
            mo_form.bom_id = self.bom_4
            mos += mo_form.save()
        mos.action_confirm()
        mo_01, mo_02 = mos

        for mo in mos:
            with Form(mo) as mo_form:
                with mo_form.workorder_ids.edit(0) as wo_line:
                    wo_line.date_start = datetime.now()

        wo_01 = mo_01.workorder_ids
        wo_02 = mo_02.workorder_ids
        self.assertTrue(wo_01.has_conflicts)
        self.assertTrue(wo_02.has_conflicts)

        wo_02.action_replan()

        (wo_01 + wo_02).invalidate_recordset(['has_conflicts'])  # missing dependencies on field
        self.assertFalse(wo_01.has_conflicts)
        self.assertFalse(wo_02.has_conflicts)
        self.assertEqual(wo_01.date_finished, wo_02.date_start)

    @freeze_time('2022-10-05 12:00')
    def test_replan_mo_without_bom(self):
        """
            Create 2 MOs without BoM
                just set the product and a component

            For first MO :
                Add 2 WO (with different WC)
                Don't schedule first WO
                Schedule second WO
                Confirm => MO is Confirmed and Planned
                Schedule first WO before second WO
                Confirm => MO should Replan without Error

            For second MO :
                Add 1 Scheduled WO
                Confirm => MO is Confirmed and Planned
                Add a second WO scheduled before the other one (with different WC)
                Confirm => MO should Replan without Error
        """

        # Required for `workorder_ids` to be visible in the view
        self.env.user.group_ids += self.env.ref('mrp.group_mrp_routings')

        mos = self.env['mrp.production']
        for _ in range(2):
            mo_form = Form(self.env['mrp.production'])
            mo_form.product_id = self.product_8
            with mo_form.move_raw_ids.new() as component:
                component.product_id = self.product_6
            mos += mo_form.save()
        mo_01, mo_02 = mos

        #First MO
        with Form(mo_01) as mo_01_form:
            with mo_01_form.workorder_ids.new() as workorder:
                workorder.name = "OP1"
                workorder.workcenter_id = self.workcenter_2
            with mo_01_form.workorder_ids.new() as workorder:
                workorder.name = "OP2"
                workorder.workcenter_id = self.workcenter_3
                workorder.date_start = datetime(2022, 10, 23, 12)
            mo_01 = mo_01_form.save()
        mo_01.action_confirm()

        op_1, op_2 = mo_01.workorder_ids.sorted('id')
        self.assertEqual(op_2.date_start, datetime(2022, 10, 23, 12))

        with Form(mo_01) as mo_01_form:
            with mo_01_form.workorder_ids.edit(1) as workorder:
                workorder.date_start = datetime(2022, 10, 18, 12)
            mo_01 = mo_01_form.save()

        self.assertEqual(op_1.date_start, datetime(2022, 10, 18, 12))
        # no auto replan
        self.assertEqual(op_2.date_start, datetime(2022, 10, 23, 12))
        self.assertNotEqual(op_1.date_finished, op_2.date_start)

        # Second MO
        with Form(mo_02) as mo_02_form:
            with mo_02_form.workorder_ids.new() as workorder:
                workorder.name = "OP1"
                workorder.workcenter_id = self.workcenter_2
                workorder.date_start = datetime(2022, 10, 20, 12)
            mo_02 = mo_02_form.save()
        mo_02.action_confirm()
        self.assertFalse(op_1.has_planning_issues)
        self.assertFalse(op_1.has_conflicts)

        with Form(mo_02) as mo_02_form:
            with mo_02_form.workorder_ids.new() as workorder:
                workorder.name = "OP2"
                workorder.workcenter_id = self.workcenter_3
                workorder.date_start = datetime(2022, 10, 18, 12)
            mo_02 = mo_02_form.save()

        op_1, op_2 = mo_02.workorder_ids.sorted('id')
        self.assertEqual(op_1.date_start, datetime(2022, 10, 20, 12))
        self.assertTrue(op_2.has_planning_issues)

    @freeze_time('2025-10-01 08:00')
    def test_replan_mo_after_updating_bom(self):
        """
        This test ensures that when BoM operation's field `time_cycle_manual` is changed,
        clicking Update BoM in MO should update MO workorder planning accordingly.
        """

        self.bom_3.write({'uom_id': self.uom_unit.id})
        self.env.company.sudo().tz = 'UTC'

        # Create an MO.
        mo_form = Form(self.env['mrp.production'])
        mo_form.product_id = self.product_6
        mo_form.bom_id = self.bom_3
        mo = mo_form.save()

        mo.action_confirm()
        mo.button_plan()

        # Initial planning:  Gift Wrap Maching is at 8:00 (90 minutes),
        # then Cutting Machine at 9:30 (90 minutes), then Weld Machine at 11:00.
        self.assertRecordValues(mo.workorder_ids, [
            {'date_start': datetime(2025, 10, 1, 8, 0)},
            {'date_start': datetime(2025, 10, 1, 9, 30)},
            {'date_start': datetime(2025, 10, 1, 11, 0)},
        ])
        # Update BoM: make Cutting Machine operation shorter (20 minutes instead of 90).
        self.bom_3.operation_ids[0].write({'time_cycle_manual': 20})

        # Update BoM in MO.
        mo.action_update_bom()

        # New planning: Gift Wrap Maching is at 8:00 (90 minutes),
        # then Cutting Machine at 9:30 (40 minutes), then Weld Machine at 10:10.
        self.assertRecordValues(mo.workorder_ids.sorted('sequence'), [
            {'date_start': datetime(2025, 10, 1, 8, 0)},
            {'date_start': datetime(2025, 10, 1, 9, 30)},
            {'date_start': datetime(2025, 10, 1, 10, 10)},
        ])

    @freeze_time('2023-03-01 12:00')
    def test_planning_cancelled_workorder(self):
        """Test when plan start time for workorders, cancelled workorders won't be taken into account.
        """
        self.env.company.sudo().tz = 'Europe/Brussels'
        workcenter_1 = self.env['mrp.workcenter'].create({
            'name': 'wc1',
            'time_start': 10,
            'time_stop': 5,
            'time_efficiency': 100,
            'tz': 'Europe/Brussels',
        })
        workcenter_2 = self.env['mrp.workcenter'].create({
            'name': 'wc2',
            'time_start': 10,
            'time_stop': 5,
            'time_efficiency': 100,
            'tz': 'Europe/Brussels',
        })
        workcenter_3 = self.env['mrp.workcenter'].create({
            'name': 'wc3',
            'time_start': 10,
            'time_stop': 5,
            'time_efficiency': 100,
            'tz': 'Europe/Brussels',
        })
        bom = self.env['mrp.bom'].create({
            'product_id': self.product_6.id,
            'product_tmpl_id': self.product_6.product_tmpl_id.id,
            'uom_id': self.uom_unit.id,
            'ready_to_produce': 'asap',
            'product_qty': 1.0,
            'operation_ids': [
                Command.create({
                    'name': 'Cutting Machine',
                    'workcenter_id': workcenter_1.id,
                    'time_cycle_manual': 30,
                    'sequence': 1,
                }),
                Command.create({
                    'name': 'Weld Machine',
                    'workcenter_id': workcenter_2.id,
                    'time_cycle_manual': 30,
                    'sequence': 2,
                }),
                Command.create({
                    'name': 'Gift Wrap Machine',
                    'workcenter_id': workcenter_3.id,
                    'time_cycle_manual': 30,
                    'sequence': 3,
                }),
            ],
            'type': 'normal',
            'continuous': True,
            'bom_line_ids': [
                Command.create({'product_id': self.product_2.id, 'product_qty': 1}),
            ]})

        mo_form = Form(self.env['mrp.production'])
        mo_form.product_id = self.product_6
        mo_form.bom_id = bom
        mo_form.product_qty = 2
        mo = mo_form.save()
        mo.action_confirm()
        mo.button_plan()
        self.assertEqual(mo.workorder_ids[0].date_start, datetime(2023, 3, 1, 12, 0))
        self.assertEqual(mo.workorder_ids[1].date_start, datetime(2023, 3, 1, 13, 15))
        self.assertEqual(mo.workorder_ids[2].date_start, datetime(2023, 3, 1, 14, 30))

        # wo_1 completely finished
        mo_form = Form(mo)
        mo_form.qty_producing = 2
        mo = mo_form.save()
        mo.workorder_ids[0].button_start()
        mo.workorder_ids[0].button_finish()
        # wo_2, wo_3 partially finished
        mo_form.qty_producing = 1
        mo = mo_form.save()
        mo.workorder_ids[1].button_start()
        mo.workorder_ids[1].button_finish()
        mo.workorder_ids[2].button_start()
        mo.workorder_ids[2].button_finish()

        action = mo.button_mark_done()
        backorder = Form(self.env['mrp.production.backorder'].with_context(**action['context']))
        backorder.save().action_backorder()
        mo_backorder = mo.production_group_id.production_ids[-1]
        mo_backorder.button_plan()

        self.assertEqual(mo_backorder.workorder_ids[0].state, 'cancel')
        self.assertEqual(mo_backorder.workorder_ids[1].state, 'ready')
        self.assertEqual(mo_backorder.workorder_ids[2].state, 'blocked')
        self.assertFalse(mo_backorder.workorder_ids[0].date_start)
        self.assertEqual(mo_backorder.workorder_ids[1].date_start, datetime(2023, 3, 1, 12, 0))
        self.assertEqual(mo_backorder.workorder_ids[2].date_start, datetime(2023, 3, 1, 12, 45))

    @freeze_time('2023-03-01 12:00')
    def test_all_workorders_planned(self):
        """
            Test, when writing to a confirmed MO, that all workorders that are expected to be planned are planned.
        """
        self.env.user.group_ids += self.env.ref('mrp.group_mrp_routings')

        mo_form = Form(self.env['mrp.production'])
        mo_form.product_id = self.product_8
        mo = mo_form.save()
        with mo_form.workorder_ids.new() as workorder:
            workorder.name = "OP1"
            workorder.workcenter_id = self.workcenter_2
        with mo_form.workorder_ids.new() as workorder:
            workorder.name = "OP2"
            workorder.workcenter_id = self.workcenter_2
        mo = mo_form.save()
        mo.action_confirm()

        mo.workorder_ids[1].button_start()
        mo.workorder_ids[1].button_finish()

        self.assertTrue(mo.workorder_ids[1].date_start)

        with Form(mo) as mo_form:
            with mo_form.workorder_ids.new() as workorder:
                workorder.name = "OP3"
                workorder.workcenter_id = self.workcenter_2
            mo = mo_form.save()

        self.assertTrue(mo.workorder_ids[0].date_start)
        self.assertFalse(mo.workorder_ids[2].date_start)

        mo.button_plan()
        self.assertTrue(mo.workorder_ids[0].date_start)
        self.assertTrue(mo.workorder_ids[2].date_start)

    def test_compute_product_id(self):
        """
            Tests the creation of a production order automatically sets the product when the bom is provided,
            without the need to put it in the vals of the create nor to call onchanges.
        """
        order = self.env['mrp.production'].create({
            'bom_id': self.bom_1.id,
        })
        self.assertEqual(order.product_id, self.bom_1.product_id)

    def test_compute_uom_id(self):
        """
            Tests the creation of a production order automatically sets the uom when the bom is provided,
            without the need to put it in the vals of the create nor to call onchanges.
        """
        order = self.env['mrp.production'].create({
            'bom_id': self.bom_1.id,
        })
        self.assertEqual(order.uom_id, self.bom_1.uom_id)

    def test_compute_bom_id(self):
        """
            Tests the creation of a production order automatically sets the bom when the product is provided,
            without the need to put it in the vals of the create nor to call onchanges.
        """
        order = self.env['mrp.production'].create({
            'product_id': self.bom_1.product_id.id,
        })
        self.assertEqual(order.bom_id, self.bom_1)

    def test_move_raw_uom_rounding(self):
        """Test that the correct rouding is applied on move_raw in
        manufacturing orders"""

        self.box250 = self.env['uom.uom'].create({
            'name': 'box250',
            'relative_factor': 250.0,
            'relative_uom_id': self.uom_unit.id,
        })
        # Only consider whole units
        self.env['decimal.precision'].sudo().search([('name', '=', 'Product Unit')]).digits = 0

        test_bom = self.env['mrp.bom'].create({
            'product_tmpl_id': self.product_7_template.id,
            'uom_id': self.uom_unit.id,
            'product_qty': 250.0,
            'type': 'normal',
            'bom_line_ids': [
                Command.create({'product_id': self.product_2.id, 'product_qty': 1.0, 'uom_id': self.box250.id}),
            ]
        })
        self.env['stock.quant'].create({
            'location_id': self.stock_location.id,
            'product_id': self.product_2.id,
            'inventory_quantity': 500
        }).action_apply_inventory()

        mo_form = Form(self.env['mrp.production'])
        mo_form.bom_id = test_bom
        mo = mo_form.save()
        mo.action_confirm()

        self.assertEqual(mo.move_raw_ids.product_uom_qty, 1)
        self.assertEqual(mo.move_raw_ids.move_line_ids.quantity, mo.move_raw_ids.product_uom_qty)
        self.assertEqual(mo.move_raw_ids.availability, 250)
        update_quantity_wizard = self.env['change.production.qty'].create({
            'mo_id': mo.id,
            'product_qty': 300,
        })
        update_quantity_wizard.change_prod_qty()

        self.assertEqual(mo.move_raw_ids.product_uom_qty, 2)
        self.assertEqual(mo.move_raw_ids.move_line_ids.quantity, mo.move_raw_ids.product_uom_qty)
        self.assertEqual(mo.move_raw_ids.availability, 0)

    def test_update_qty_to_consume_of_component(self):
        """
        The UoM of the finished product has a rounding precision equal to 1.0
        and the UoM of the component has a decimal one. When the producing qty
        is set, an onchange autocomplete the consumed quantity of the component.
        Then, when updating the 'to consume' quantity of the components, their
        consumed quantity is updated again. The test ensures that this update
        respects the rounding precisions
        """
        self.bom_4.uom_id = self.uom_dozen

        mo_form = Form(self.env['mrp.production'])
        mo_form.bom_id = self.bom_4
        mo = mo_form.save()
        mo.action_confirm()

        mo.action_toggle_is_locked()
        with Form(mo) as mo_form:
            mo_form.qty_producing = 1
            with mo_form.move_raw_ids.edit(0) as raw:
                raw.product_uom_qty = 1.25

        self.assertEqual(mo.move_raw_ids.quantity, 1.25)

    def test_expected_scrap_on_components(self):
        """
        The expected scrap percentage of a BoM line increases the quantity to consume
        of the component (10 units with 20% of scrap -> 12.5 units, of which 2.5 are scrap).
        The expected scrap quantity of the move follows the quantity to produce of the MO, but
        doesn't follow edits of the quantity to consume nor of the consumed quantity.
        """
        finished, component = self.env['product.product'].create([
            {'name': 'Finished', 'is_storable': True},
            {'name': 'Component', 'is_storable': True},
        ])
        bom = self.env['mrp.bom'].create({
            'product_tmpl_id': finished.product_tmpl_id.id,
            'product_qty': 1,
            'bom_line_ids': [Command.create({
                'product_id': component.id,
                'product_qty': 10,
                'expected_scrap_percentage': 20,
            })],
        })
        self.assertEqual(bom.bom_line_ids.gross_product_qty, 12.5)

        mo_form = Form(self.env['mrp.production'])
        mo_form.bom_id = bom
        mo = mo_form.save()
        self.assertTrue(mo.has_scrap)
        self.assertRecordValues(mo.move_raw_ids, [{'product_uom_qty': 12.5, 'scrap_qty': 2.5, 'without_scrap_qty': 10}])

        with Form(mo) as mo_form:
            mo_form.product_qty = 2
        self.assertRecordValues(mo.move_raw_ids, [{'product_uom_qty': 25, 'scrap_qty': 5, 'without_scrap_qty': 20}])

        mo.action_toggle_is_locked()
        with Form(mo) as mo_form:
            with mo_form.move_raw_ids.edit(0) as raw:
                raw.product_uom_qty = 30
        self.assertRecordValues(mo.move_raw_ids, [{'product_uom_qty': 30, 'scrap_qty': 5, 'without_scrap_qty': 25}])

        # In draft, changing the scrap changes the quantity to consume by as much, twice in the same session too
        with Form(mo) as mo_form:
            with mo_form.move_raw_ids.edit(0) as raw:
                raw.scrap_qty = 6
                raw.scrap_qty = 4
        self.assertRecordValues(mo.move_raw_ids, [{'product_uom_qty': 29, 'scrap_qty': 4, 'without_scrap_qty': 25}])

        with Form(mo) as mo_form:
            with mo_form.move_raw_ids.edit(0) as raw:
                raw.quantity = 15
        self.assertRecordValues(mo.move_raw_ids, [{'quantity': 15, 'scrap_qty': 4}])

    def test_scrap_on_confirmed_components(self):
        """
        Once its MO is confirmed, the scrap of a component is the total of its scrap moves, and the quantity to
        consume of the component changes by as much as its scrap. The expected scrap of the BoM is a draft scrap
        move validated with the MO. When the quantity to produce changes, the quantity without scrap and the
        scrap not scrapped yet follow it, the quantity already scrapped doesn't.
        """
        finished, component = self.env['product.product'].create([
            {'name': 'Finished', 'is_storable': True},
            {'name': 'Component', 'is_storable': True},
        ])
        self.env['stock.quant']._update_available_quantity(component, self.stock_location, 500)
        bom = self.env['mrp.bom'].create({
            'product_tmpl_id': finished.product_tmpl_id.id,
            'product_qty': 1,
            'bom_line_ids': [Command.create({
                'product_id': component.id,
                'product_qty': 10,
                'expected_scrap_percentage': 20,
            })],
        })
        mo_form = Form(self.env['mrp.production'])
        mo_form.bom_id = bom
        mo_form.product_qty = 4
        mo = mo_form.save()
        mo.action_confirm()
        raw = mo.move_raw_ids
        expected_scrap = raw.scrap_move_ids
        self.assertRecordValues(raw, [{'product_uom_qty': 50, 'scrap_qty': 10, 'without_scrap_qty': 40}])
        self.assertRecordValues(expected_scrap, [{'is_expected_scrap': True, 'product_uom_qty': 10, 'quantity': 10, 'state': 'draft'}])

        def declare_scrap(quantity):
            return self.env['stock.move'].create(dict(
                raw._prepare_expected_scrap_move_vals(), is_expected_scrap=False, product_uom_qty=quantity, quantity=quantity))

        # A scrap declared and validated right away
        declared_scrap = declare_scrap(2)
        declared_scrap._action_scrap()
        self.assertEqual(declared_scrap.state, 'done')
        self.assertRecordValues(raw, [{'product_uom_qty': 52, 'scrap_qty': 12, 'without_scrap_qty': 40}])

        # Changing the expected scrap move changes the scrap and the quantity to consume
        expected_scrap.write({'product_uom_qty': 12, 'quantity': 12})
        self.assertRecordValues(raw, [{'product_uom_qty': 54, 'scrap_qty': 14, 'without_scrap_qty': 40}])

        # A scrap cancelled before being validated
        cancelled_scrap = declare_scrap(3)
        self.assertRecordValues(raw, [{'product_uom_qty': 57, 'scrap_qty': 17, 'without_scrap_qty': 40}])
        cancelled_scrap._action_cancel()
        self.assertRecordValues(raw, [{'product_uom_qty': 54, 'scrap_qty': 14, 'without_scrap_qty': 40}])

        # A scrap declared, to be validated with the MO
        open_scrap = declare_scrap(4)
        self.assertRecordValues(raw, [{'product_uom_qty': 58, 'scrap_qty': 18, 'without_scrap_qty': 40}])

        # Doubling the quantity to produce doubles the expected scrap, not the other scraps
        self.env['change.production.qty'].create({'mo_id': mo.id, 'product_qty': 8}).change_prod_qty()
        self.assertRecordValues(raw, [{'product_uom_qty': 110, 'scrap_qty': 30, 'without_scrap_qty': 80}])
        self.assertRecordValues(expected_scrap | open_scrap, [
            {'product_uom_qty': 24, 'quantity': 24},
            {'product_uom_qty': 4, 'quantity': 4},
        ])

        # Split 2 + 6: the expected scrap is split, the other scraps stay on the first MO
        mo, backorder = mo._split_productions({mo: [2, 6]})
        self.assertRecordValues(raw, [{'product_uom_qty': 32, 'scrap_qty': 12, 'without_scrap_qty': 20}])
        self.assertRecordValues(raw.scrap_move_ids.sorted('id'), [
            {'id': expected_scrap.id, 'quantity': 6},
            {'id': declared_scrap.id, 'quantity': 2},
            {'id': cancelled_scrap.id, 'quantity': 0},
            {'id': open_scrap.id, 'quantity': 4},
        ])
        self.assertEqual((declared_scrap | cancelled_scrap).mapped('state'), ['done', 'cancel'])
        backorder_raw = backorder.move_raw_ids
        self.assertRecordValues(backorder_raw, [{'product_uom_qty': 78, 'scrap_qty': 18, 'without_scrap_qty': 60}])
        self.assertRecordValues(backorder_raw.scrap_move_ids, [
            {'is_expected_scrap': True, 'product_uom_qty': 18, 'quantity': 18, 'state': 'draft'},
        ])

        # The open scraps are validated with the MO, as they are
        mo_form = Form(mo)
        mo_form.qty_producing = 2
        mo = mo_form.save()
        mo.with_context(skip_consumption=True).button_mark_done()
        self.assertEqual(mo.state, 'done')
        self.assertRecordValues(expected_scrap | open_scrap, [
            {'product_uom_qty': 6, 'quantity': 6, 'state': 'done'},
            {'product_uom_qty': 4, 'quantity': 4, 'state': 'done'},
        ])
        self.assertEqual(len(component.stock_move_ids.filtered(lambda m: m.is_scrap)), 5, "no scrap move should be split")
        self.assertEqual(raw.scrap_qty, 12)

        # Update BoM: the expected scrap follows the new BoM
        bom.bom_line_ids.expected_scrap_percentage = 50
        backorder.action_update_bom()
        self.assertRecordValues(backorder_raw, [{'product_uom_qty': 120, 'scrap_qty': 60, 'without_scrap_qty': 60}])
        self.assertRecordValues(backorder_raw.scrap_move_ids, [{'is_expected_scrap': True, 'quantity': 60, 'state': 'draft'}])

        # Cancelling the MO cancels its scrap, the component keeps it in case it's reset to draft
        backorder.action_cancel()
        self.assertRecordValues(backorder_raw.scrap_move_ids, [{'state': 'cancel'}])
        self.assertRecordValues(backorder_raw, [{'state': 'cancel', 'product_uom_qty': 120, 'scrap_qty': 60}])
        backorder.action_reset_to_draft()
        self.assertFalse(backorder_raw.scrap_move_ids)
        self.assertRecordValues(backorder_raw, [{'state': 'draft', 'product_uom_qty': 120, 'scrap_qty': 60, 'without_scrap_qty': 60}])
        backorder.action_confirm()
        self.assertRecordValues(backorder_raw.scrap_move_ids, [{'is_expected_scrap': True, 'quantity': 60, 'state': 'draft'}])

    def test_clear_finished_move(self):
        """ Test that the finished moves created by the compute are correctly
        erased after changing the finished product"""
        mo_form = Form(self.env['mrp.production'])
        mo_form.product_id = self.product_1
        mo = mo_form.save()
        self.assertEqual(len(mo.move_finished_ids), 1)
        mo.product_id = self.product_2
        self.assertEqual(len(mo.move_finished_ids), 1)
        self.assertFalse(self.env['stock.move'].search([
            ('product_id', '=', self.product_1.id),
            ('state', '=', 'draft'),
        ]))

    def test_component_changes_to_finished_mo(self):
        """Component lines cannot be added or edited through the form of a done MO."""
        with Form(self.env['mrp.production']) as mo_form:
            mo_form.product_id = self.productA
            with mo_form.move_raw_ids.new() as component:
                component.product_id = self.productB
                component.product_uom_qty = 1
            mo = mo_form.save()

        mo.button_mark_done()
        mo.action_toggle_is_locked()

        mo_form = Form(mo)
        with self.assertRaisesRegex(AssertionError, "field 'move_raw_ids' is not editable"):
            mo_form.move_raw_ids.edit(0)
        with self.assertRaisesRegex(AssertionError, "field 'move_raw_ids' is not editable"):
            mo_form.move_raw_ids.new()

    def test_compute_picking_type_id(self):
        """
        Test that the operation type set on the bom is set in the manufacturing order
        when selecting the BoM"""
        self.env.user.group_ids += self.env.ref("stock.group_adv_location")
        # setup: creating a picking type writes ir.sequence via the sequence_code related inverse
        picking_type = self.env['stock.picking.type'].sudo().create({
            'name': 'new_picking_type',
            'code': 'internal',
            'sequence_code': 'NPT',
            'default_location_src_id': self.stock_location.id,
            'default_location_dest_id': self.stock_location_components.id,
            'warehouse_id': self.warehouse_1.id,
        })
        self.bom_1.picking_type_id = picking_type
        mo_form = Form(self.env['mrp.production'])
        mo_form.bom_id = self.bom_1
        mo = mo_form.save()
        self.assertEqual(mo.picking_type_id.id, picking_type.id)
        # MO_2
        self.assertFalse(self.bom_2.picking_type_id)
        mo_form = Form(self.env['mrp.production'])
        mo_form.bom_id = self.bom_2
        mo_2 = mo_form.save()
        picking_type_company = self.env['stock.picking.type'].search_read([
            ('code', '=', 'mrp_operation'),
            ('warehouse_id.company_id', 'in', mo_2.company_id.ids),
        ], ['company_id'], load=False, limit=1)
        self.assertEqual(mo_2.picking_type_id.id, picking_type_company[0]['id'])

    def test_onchange_picking_type_id_and_name(self):
        """
        Test that when changing the operation type, the name of the MO should be changed too
        """
        stock_location_1 = self.stock_location
        stock_location_2 = stock_location_1.copy()
        # setup: creating/copying a picking type writes ir.sequence via the sequence_code related inverse
        picking_type_1 = self.env['stock.picking.type'].sudo().create({
            'name': 'new_picking_type_1',
            'code': 'mrp_operation',
            'sequence_code': 'BWH/PT1/',
            'default_location_src_id': stock_location_1.id,
            'default_location_dest_id': stock_location_1.id,
            'warehouse_id': self.warehouse_1.id,
        })
        picking_type_2 = picking_type_1.copy({
            'name': 'new_picking_type_2',
            'sequence_code': 'BWH/PT2/',
            'default_location_src_id': stock_location_2.id,
            'default_location_dest_id': stock_location_2.id,
        })
        self.env['stock.quant']._update_available_quantity(self.product_2, stock_location_2, 1)
        mo_form = Form(self.env['mrp.production'])
        mo_form.product_id = self.product_4
        mo_form.picking_type_id = picking_type_1
        mo = mo_form.save()
        mo.action_confirm()
        move = mo.move_raw_ids[0]
        self.assertEqual(mo.name, "BWH/PT1/00001")
        self.assertEqual(move.location_id, stock_location_1)
        self.assertEqual(move.quantity, 0.0)
        mo.picking_type_id = picking_type_2
        self.assertEqual(mo.name, "BWH/PT2/00001")
        self.assertEqual(move.location_id, stock_location_2)
        self.assertEqual(move.quantity, 1.0)
        mo.picking_type_id = picking_type_1
        self.assertEqual(mo.name, "BWH/PT1/00002")
        mo.picking_type_id = picking_type_1
        self.assertEqual(mo.name, "BWH/PT1/00002")

    def test_onchange_bom_ids_and_picking_type(self):
        warehouse01 = self.env['stock.warehouse'].search([('company_id', '=', self.env.company.id)], limit=1)
        # setup: creating a warehouse writes res.groups (implied_ids) via _check_multiwarehouse_group
        warehouse02, warehouse03 = self.env['stock.warehouse'].sudo().create([
            {'name': 'Second Warehouse', 'code': 'WH02'},
            {'name': 'Third Warehouse', 'code': 'WH03'},
        ])

        finished_product = self.env['product.product'].create({'name': 'finished product'})
        bom_wh01, bom_wh02 = self.env['mrp.bom'].create([{
            'product_id': finished_product.id,
            'product_tmpl_id': finished_product.product_tmpl_id.id,
            'uom_id': self.uom_unit.id,
            'product_qty': 1.0,
            'bom_line_ids': [Command.create({'product_id': self.product.id, 'product_qty': 1})],
            'picking_type_id': wh.manu_type_id.id,
            'sequence': wh.id,
        } for wh in [warehouse01, warehouse02]])

        # Prioritize BoM of WH02
        bom_wh01.sequence = bom_wh02.sequence + 1

        mo_form = Form(self.env['mrp.production'])
        mo_form.product_id = finished_product
        self.assertEqual(mo_form.bom_id, bom_wh02, 'Should select the first BoM in the list, whatever the picking type is')
        self.assertEqual(mo_form.picking_type_id, warehouse02.manu_type_id)

        mo_form.bom_id = bom_wh01
        self.assertEqual(mo_form.picking_type_id, warehouse01.manu_type_id, 'Should be adapted because of the found BoM')

        mo_form.bom_id = bom_wh02
        self.assertEqual(mo_form.picking_type_id, warehouse02.manu_type_id, 'Should be adapted because of the found BoM')

        mo_form.picking_type_id = warehouse01.manu_type_id
        self.assertEqual(mo_form.bom_id, bom_wh02, 'Should not change')
        self.assertEqual(mo_form.picking_type_id, warehouse01.manu_type_id, 'Should not change')

        mo_form.picking_type_id = warehouse03.manu_type_id
        mo_form.bom_id = bom_wh01
        self.assertEqual(mo_form.picking_type_id, warehouse01.manu_type_id, 'Should be adapted because of the found BoM '
                                                                            '(the selected picking type should be ignored)')

        mo_form = Form(self.env['mrp.production'].sudo().with_context(default_picking_type_id=warehouse03.manu_type_id.id))  # FIXME: remove sudo()
        mo_form.product_id = finished_product
        self.assertFalse(mo_form.bom_id, 'Should not find any BoM, because of the defined picking type')
        self.assertEqual(mo_form.picking_type_id, warehouse03.manu_type_id)

        mo_form = Form(self.env['mrp.production'].sudo().with_context(default_picking_type_id=warehouse01.manu_type_id.id))  # FIXME: remove sudo()
        mo_form.product_id = finished_product
        self.assertEqual(mo_form.bom_id, bom_wh01, 'Should select the BoM that matches the default picking type')
        self.assertEqual(mo_form.picking_type_id, warehouse01.manu_type_id, 'Should be the default one')

        mo_form.bom_id = bom_wh02
        self.assertEqual(mo_form.picking_type_id, warehouse01.manu_type_id, 'Should not change, because of default value')

        mo_form.picking_type_id = warehouse02.manu_type_id
        self.assertEqual(mo_form.bom_id, bom_wh02, 'Should not change')
        self.assertEqual(mo_form.picking_type_id, warehouse02.manu_type_id, 'Should not change')

        mo_form.picking_type_id = warehouse02.manu_type_id
        mo_form.bom_id = bom_wh02
        self.assertEqual(mo_form.picking_type_id, warehouse01.manu_type_id, 'Should be adapted because of the default value')

    def test_change_bom_with_other_operation_type(self):
        """Check that switching a saved draft MO to a BoM of another operation type
        replaces its components."""
        picking_type_manu_2 = self.picking_type_manu.copy()
        bom_2 = self.bom_1.copy()
        bom_2.picking_type_id = picking_type_manu_2
        mo = self.env['mrp.production'].with_user(self.user_mrp_user).create({
            'product_id': self.product_4.id,
            'bom_id': self.bom_1.id,
        })
        self.assertEqual(mo.picking_type_id, self.picking_type_manu)

        with Form(mo) as mo_form:
            mo_form.bom_id = bom_2

        self.assertEqual(mo.picking_type_id, picking_type_manu_2)
        self.assertRecordValues(mo.move_raw_ids, [{'picking_type_id': picking_type_manu_2.id}, {'picking_type_id': picking_type_manu_2.id}])

    def test_workcenter_specific_capacities(self):
        """ Test that the duraction expected is correctly computed when specific capacities are defined on the workcenter.
        """
        # Required for `workorder_ids` to be visible in the view
        self.env.user.group_ids += self.env.ref('mrp.group_mrp_routings')
        self.env['mrp.workcenter.capacity'].search([
            ('workcenter_id', '=', self.workcenter_2.id),
            ('product_id', '=', False),
            ('uom_id', '=', self.product_5.uom_id.id)
        ]).write({
            'time_start': 10,
            'time_stop': 20,
        })
        self.env['mrp.workcenter.capacity'].create({
            'workcenter_id': self.workcenter_2.id,
            'product_id': self.product_4.id,
            'uom_id': self.product_4.uom_id.id,
            'time_start': 5,
            'time_stop': 10,
        })

        production_form = Form(self.env['mrp.production'])
        production_form.product_id = self.product_5
        production = production_form.save()

        with Form(production) as mo_form:
            with mo_form.workorder_ids.new() as wo:
                wo.name = "OP1"
                wo.workcenter_id = self.workcenter_2

        # Since no duration was given, only duration from the workcenter setup/cleanup time should be added in : 10 + 20 = 30
        self.assertEqual(production.workorder_ids[0].duration_expected, 30.0, "Workcenter setup time (10) + workcenter cleanup time (20)")

        # Change the product so that it uses a specific capacity of that workcenter
        with Form(production) as mo_form:
            mo_form.product_id = self.product_4
            with mo_form.workorder_ids.new() as wo:
                wo.name = "OP1"
                wo.workcenter_id = self.workcenter_2

        # Only duration from the workcenter specific capacity setup/cleanup times since there is one defined for this product.
        self.assertEqual(production.workorder_ids[0].duration_expected, 15.0, "Capacity setup time (5) + capacity cleanup time (10)")

    def test_unlink_workorder_with_consumed_operations(self):
        self.bom_3.bom_line_ids[0].operation_id = self.bom_3.operation_ids[0].id
        self.bom_3.bom_line_ids[1].operation_id = self.bom_3.operation_ids[1].id
        mo_form = Form(self.env['mrp.production'])
        mo_form.bom_id = self.bom_3
        mo = mo_form.save()
        mo.workorder_ids[1].unlink()
        mo.action_confirm()
        self.assertEqual(mo.state, 'confirmed')
        self.assertEqual(len(mo.workorder_ids), 2)

    def test_unlink_update_workcenter_productivity(self):
        """ Test that workcenter_productivity entries for deleted work order has end date set
        """
        self._handle_workorder_compatibility()
        mo_form = Form(self.env['mrp.production'])
        mo_form.bom_id = self.bom_3
        mo = mo_form.save()
        mo.workorder_ids[0].button_start()
        time_log = mo.workorder_ids[0].time_ids[0]
        mo.workorder_ids[0].unlink()
        self.assertIsNot(time_log.date_end, False)

    def test_consumption_action_set_qty_and_validate(self):
        """
        Check `To Consume` and `Consumed` qty are correctly updated to match the consumption warning values
        under 4 use cases:
        scenario 1:
        - bom is changed after MO is created => action_set_qty = match BoM
        scenario 2 (combined 3 use cases since they shouldn't affect each other):
        - a component move is deleted before MO is confirmed => action_set_qty = add missing BoM component
        - a component's UoM is changed after MO is created => action_set_qty = match BoM qty, but leave UoM unchanged
        - add a new component not part of the BOM
        """
        mo, bom, p_final, p1, p2 = self.generate_mo(qty_final=10, qty_base_1=12, qty_base_2=20)

        #### scenario 1 - change BoM after MO created ####
        mo_form = Form(mo)
        mo_form.qty_producing = 4
        mo = mo_form.save()
        # mo.move_raw_ids[0] = p2 => 20 qty_base, mo.move_raw_ids[1] = p1 => 12 qty_base
        self.assertEqual(mo.move_raw_ids[0].product_uom_qty, 200, "current MO To Consume qty should match expected qty to produce")
        self.assertEqual(mo.move_raw_ids[0].quantity, 80, "current MO Consumed qty should match expected qty to produce")
        self.assertEqual(mo.move_raw_ids[1].product_uom_qty, 120, "current MO To Consume qty should match expected qty produced")
        self.assertEqual(mo.move_raw_ids[1].quantity, 48, "current MO Consumed qty should match expected qty produced")
        # bom changes won't auto-update MO, it will only show diff in consumption warning
        bom.bom_line_ids[0].product_qty = 10
        self.assertEqual(mo.move_raw_ids[0].product_uom_qty, 200)
        self.assertEqual(mo.move_raw_ids[0].quantity, 80)
        action = mo.button_mark_done()
        warning = Form(self.env['mrp.consumption.warning'].with_context(**action['context']))
        consumption = warning.save()
        self.assertEqual(consumption.mrp_consumption_warning_line_ids.product_consumed_qty_uom, 80, "qty consumed incorrectly passed to wizard")
        self.assertEqual(consumption.mrp_consumption_warning_line_ids.product_expected_qty_uom, 40, "expected qty should match current BoM qty for qty being produced")
        action = consumption.action_set_qty()
        backorder = Form(self.env['mrp.production.backorder'].with_context(**action['context']))
        backorder.save().action_backorder()
        self.assertEqual(mo.move_raw_ids[0].product_uom_qty, 80, "current bom expected qty should remain unchanged")
        self.assertEqual(mo.move_raw_ids[0].quantity, 40, "current bom expected qty was not applied as qty to be done")
        self.assertEqual(mo.move_raw_ids[1].product_uom_qty, 48, "line without consumption issue was incorrectly changed")
        self.assertEqual(mo.move_raw_ids[1].quantity, 48, "line without consumption issue was incorrectly changed")
        self.assertEqual(mo.state, 'done')
        # double check that backorder qtys are also correct
        mo_backorder = mo.production_group_id.production_ids[-1]
        self.assertEqual(mo_backorder.move_raw_ids[0].product_uom_qty, 120, "backorder values are based on original MO, not current bom")
        self.assertEqual(mo_backorder.move_raw_ids[1].product_uom_qty, 72, "backorder values incorrectly calculated")

        #### scenario 2 - that removing a line in the MO + changing the uom of a line + adding a component not on the BOM ####
        mo2_form = Form(self.env['mrp.production'])
        mo2_form.product_id = p_final
        mo2_form.bom_id = bom
        mo2_form.product_qty = 5.0
        with mo2_form.move_raw_ids.new() as move:
            move.product_id = self.product_1
            move.product_uom_qty = 50
        mo2 = mo2_form.save()
        for move in mo2.move_raw_ids:
            if move.product_id == p2:
                move.unlink()
            elif move.product_id == p1:
                # p1 = qty_base_1 = 12 => now 12 dozens instead of units
                move.uom_id = self.uom_dozen
        mo2.action_confirm()
        mo2_form = Form(mo2)
        mo2_form.qty_producing = 4
        mo2 = mo2_form.save()
        self.assertEqual(len(mo2.move_raw_ids), 2, "current MO should still have 1 component from its BoM deleted + 1 additional component")
        self.assertEqual(mo2.move_raw_ids[0].product_uom_qty, 60, "current MO To Consume qty should match manually set expected qty produced")
        self.assertEqual(mo2.move_raw_ids[0].quantity, 48, "current MO Consumed qty should match expected qty to produce based on manually set value")
        self.assertEqual(mo2.move_raw_ids[1].product_uom_qty, 50, "current MO To Consume qty should match manually set expected qty produced")
        self.assertEqual(mo2.move_raw_ids[1].quantity, 40, "current MO Consumed qty should match expected qty to produce based on manually set value")

        action = mo2.button_mark_done()
        warning = Form(self.env['mrp.consumption.warning'].with_context(**action['context']))
        consumption = warning.save()
        self.assertEqual(len(consumption.mrp_consumption_warning_line_ids), 3, "deleted move should also show as an consumption line diff from BoM")
        for line in consumption.mrp_consumption_warning_line_ids:
            if line.product_id == p1:
                self.assertEqual(line.product_consumed_qty_uom, 48, "quantity consumed must be in the same UoM as the move")
                self.assertEqual(line.product_expected_qty_uom, 4, "expected qty should match current BoM qty for qty being produced")
            elif line.product_id == p2:
                self.assertEqual(line.product_consumed_qty_uom, 0, "missing BoM line was not correctly passed to wizard")
                self.assertEqual(line.product_expected_qty_uom, 40, "expected qty should match current BoM qty for qty being produced")
            else:
                self.assertEqual(line.product_consumed_qty_uom, 40, "additional component was not correctly passed to wizard")
                self.assertEqual(line.product_expected_qty_uom, 0, "additional component should have no expected qty")

        action = consumption.action_set_qty()
        backorder2 = Form(self.env['mrp.production.backorder'].with_context(**action['context']))
        backorder2.save().action_backorder()
        # expect 3 moves: 1 for the originally missing product p2 with qty demand/done = 40
        #                 1 for the overused product p1 one with qty demand/done = 48/12 = 4 dozens
        #                 1 for the additional product self.product_1 with demand/done = 40/0
        self.assertEqual(len(mo2.move_raw_ids), 3, "missing line was not correctly added")
        for move in mo2.move_raw_ids:
            if move.product_id == p2:
                self.assertEqual(move.product_uom_qty, 40, "missing line values were not correctly added")
                self.assertEqual(move.quantity, 40, "missing line values were not correctly added")
            elif move.product_id == p1:
                self.assertEqual(move.product_uom_qty, 48, "expected qty should be unchanged")
                self.assertEqual(move.quantity, 4, "expected qty was not applied as qty to be done (UoM was possibly not correctly converted)")
            else:
                self.assertEqual(move.product_uom_qty, 40, "additional component's demand should have carried over")
                self.assertEqual(move.quantity, 0, "additional component should have nothing reserved")
        self.assertEqual(mo2.state, 'done')
        # double check that backorder qtys are also correct
        mo2_backorder = mo2.production_group_id.production_ids[-1]
        self.assertEqual(len(mo2_backorder.move_raw_ids), 2, "missing line should NOT have been added in but additional line should")
        self.assertEqual(mo2_backorder.move_raw_ids.product_id.ids, [p1.id, self.product_1.id])
        self.assertEqual(mo2_backorder.move_raw_ids[0].product_uom_qty, 12, "backorder values are based on original MO, not current bom")

    def test_exceeded_consumed_qty_and_duplicated_lines(self):
        """
        Two components C01, C02. C01 has the MTO route.
        MO with 1 x C01, 1 x C02, 1 x C02.
        Process the MO and set a high consumed qty for C01.
        Ensure that the MO can still be processed and that the consumed quantities
        are correct.
        """
        warehouse = self.env['stock.warehouse'].search([('company_id', '=', self.env.company.id)], limit=1)
        mto_route = warehouse.mto_pull_id.route_id
        manufacture_route = warehouse.manufacture_pull_id.route_id
        mto_route.active = True

        product01, product02, product03 = self.env['product.product'].create([{
            'name': 'Product %s' % (i + 1),
            'is_storable': True,
        } for i in range(3)])

        product02.route_ids = [(6, 0, (mto_route | manufacture_route).ids)]

        mo_form = Form(self.env['mrp.production'])
        mo_form.product_id = product01
        mo_form.product_qty = 1
        for component in (product02, product03, product03):
            with mo_form.move_raw_ids.new() as line:
                line.product_id = component
                line.product_uom_qty = 1
        mo = mo_form.save()
        mo.action_confirm()

        mo_form = Form(mo)
        mo_form.qty_producing = 1.0
        mo = mo_form.save()

        mo.move_raw_ids[0].move_line_ids.quantity = 1.5
        action = mo.button_mark_done()

        warning = Form(self.env['mrp.consumption.warning'].with_context(**action['context'])).save()
        self.assertRecordValues(warning.mrp_consumption_warning_line_ids, [
            {'product_consumed_qty_uom': 1.5, 'product_expected_qty_uom': 1.0},
        ])
        warning.action_confirm()

        self.assertEqual(mo.state, 'done')

        p02_raws = mo.move_raw_ids.filtered(lambda m: m.product_id == product02)
        p03_raws = mo.move_raw_ids.filtered(lambda m: m.product_id == product03)
        self.assertEqual(sum(p02_raws.mapped('quantity')), 1.5)
        self.assertEqual(sum(p03_raws.mapped('quantity')), 2)

    def test_validation_mo_with_tracked_component(self):
        """ check that the verification of SN for tracked component is ignored when the quantity to consume is 0.
        """
        self.product_2.tracking = 'serial'
        bom = self.env["mrp.bom"].create({
            'product_tmpl_id': self.product_6.product_tmpl_id.id,
            'product_qty': 1.0,
            'bom_line_ids': [
                Command.create({
                    'product_id': self.product_2.id,
                    'product_qty': 1.0,
                }),
                Command.create({
                    'product_id': self.product_3.id,
                    'product_qty': 1.0,
                }),
            ]
        })
        # create the MO and confirm it
        mo = self.env['mrp.production'].create({
            'product_id': self.product_6.id,
            'bom_id': bom.id,
            'product_uom_qty': 1.0,
        })
        mo.action_confirm()
        self.assertEqual(mo.state, 'confirmed')
        # set the qty to consume of the tracked product to 0
        mo.move_raw_ids[0].product_uom_qty = 0
        mo.move_raw_ids[0].quantity = 0
        # Set MO Done and create backorder
        action = mo.button_mark_done()
        consumption_warning = Form(self.env['mrp.consumption.warning'].with_context(**action['context'])).save()

        self.assertEqual(len(consumption_warning.mrp_consumption_warning_line_ids), 1)
        self.assertEqual(consumption_warning.mrp_consumption_warning_line_ids[0].product_consumed_qty_uom, 0)
        self.assertEqual(consumption_warning.mrp_consumption_warning_line_ids[0].product_expected_qty_uom, 1)
        # Force the warning
        consumption_warning.action_confirm()
        self.assertEqual(mo.state, 'done')

    def test_cancel_return(self):
        """
        check that the return picking is not created on done state transfer when reducing MO quantity.
        """
        self.warehouse_1.manufacture_steps = 'pbm'

        mo, _bom, _p_final, p1, p2 = self.generate_mo(qty_final=5.0, qty_base_1=1.0, qty_base_2=1.0)
        mo.action_confirm()

        self.env['stock.quant']._update_available_quantity(p1, self.stock_location, 5.0)
        self.env['stock.quant']._update_available_quantity(p2, self.stock_location, 5.0)

        mo.picking_ids.move_ids[0].quantity = 5.0
        mo.picking_ids.move_ids[1].quantity = 5.0
        mo.picking_ids.button_validate()

        update_quantity_wizard = self.env['change.production.qty'].create({
            'mo_id': mo.id,
            'product_qty': 4.0,
        })
        update_quantity_wizard.change_prod_qty()
        new_picking = mo.picking_ids
        self.assertEqual(len(new_picking), 1, "Return picking should not be created in done Transfer")

    def test_manufacture_lead_days(self):
        """Test the lead days computation for manufacturing route.
        """
        self.env.company.sudo().horizon_days = 0
        warehouse = self.warehouse_1
        rule = warehouse.manufacture_pull_id

        self.bom_1.days_to_prepare_mo = 2
        self.bom_1.produce_delay = 3
        delays, _ = rule._get_lead_days(self.bom_1.product_id, bom=self.bom_1)
        self.assertEqual(delays['total_delay'], + self.bom_1.days_to_prepare_mo + self.bom_1.produce_delay)

        # switch to the 3 steps, only pre-production rules delays will be taken into account
        warehouse.manufacture_steps = 'pbm_sam'
        warehouse.pbm_route_id.rule_ids.delay = 100
        delays, _ = rule._get_lead_days(self.bom_1.product_id, bom=self.bom_1)
        self.assertEqual(delays['total_delay'], + self.bom_1.days_to_prepare_mo + self.bom_1.produce_delay + 100 * 2)

    def test_use_kit_as_component_in_production_without_bom(self):
        """
        Test that a MO is not cancelled when a kit is added in a MO without a BoM.
        """
        finished, component, kit = self.env['product.product'].create([{
            'name': 'Product %s' % (i + 1),
            'is_storable': True,
        } for i in range(3)])
        self.env['mrp.bom'].create({
            'product_id': kit.id,
            'product_tmpl_id': kit.product_tmpl_id.id,
            'type': 'phantom',
            'bom_line_ids': [Command.create({
                'product_id': component.id,
                'product_qty': 1,
            })],
        })

        mo_form = Form(self.env['mrp.production'])
        mo_form.product_id = finished
        mo_form.product_qty = 1
        with mo_form.move_raw_ids.new() as line:
            line.product_id = kit
        mo = mo_form.save()
        mo.action_confirm()
        self.assertEqual(mo.state, 'confirmed')
        self.assertEqual(mo.move_raw_ids.product_id, component)

    def test_product_variants_in_mo(self):
        """
        Test that the moves are corrltly removed when the poduct variant is changed
        """
        # Add another attribute line to test efficiency the function bom_line check
        size_attribute_line = self.env['product.template.attribute.line'].create([{
                'product_tmpl_id': self.product_7_template.id,
                 'attribute_id': self.size_attribute.id,
                 'value_ids': [(6, 0, self.size_attribute.value_ids.ids)]
             }])
        c1, c2, c3 = self.env['product.product'].create([{
            'name': i,
            'is_storable': True,
        } for i in range(3)])

        self.env['mrp.bom'].create({
            'product_tmpl_id': self.product_7_template.id,
            'uom_id': self.uom_unit.id,
            'product_qty': 4.0,
            'type': 'normal',
            'bom_line_ids': [
                Command.create({
                    'product_id': c1.id,
                    'product_qty': 1,
                    'bom_product_template_attribute_value_ids': [(4, self.product_7_attr1_v2.id)]}), # Blue color
                Command.create({
                    'product_id': c2.id,
                    'product_qty': 1,
                    'bom_product_template_attribute_value_ids': [
                        (4, self.product_7_attr1_v1.id), # Red color
                        (4, size_attribute_line.product_template_value_ids[2].id) # size L
                    ]}),
                Command.create({
                    'product_id': c3.id,
                    'product_qty': 1,
                    'bom_product_template_attribute_value_ids': [(4, self.product_7_attr1_v1.id)]}), # Red color
            ]
        })

        mo_form = Form(self.env['mrp.production'])
        # select a product with a blue and s size attribute
        mo_form.product_id = self.product_7_template.product_variant_ids[1]
        mo_form.product_qty = 1
        mo = mo_form.save()
        self.assertEqual(mo.move_raw_ids.product_id, c1)
        # select a product with a red and L attribute (the compoent C1 should be removed and C2, C3 added)
        mo_form.product_id = self.product_7_template.product_variant_ids[6]
        mo = mo_form.save()
        self.assertEqual(mo.move_raw_ids.product_id, (c2 | c3))
        # select the product with red and s attribute (C2 and C3 should be removed and C1 added)
        mo_form.product_id = self.product_7_template.product_variant_ids[0]
        mo = mo_form.save()
        self.assertEqual(mo.move_raw_ids.product_id, c3)

    def test_mo_duration_expected(self):
        """
        Test to verify that the 'duration_expected' on a work order in a manufacturing order
        correctly remains as manually set after completion. This test involves creating a product
        with a Bill of Materials (BOM) and an operation with an initial expected duration.
        A manufacturing order is then created for this product, the expected duration of the
        work order is manually changed, and the order is completed. The test checks that
        the expected duration remains as manually set and does not revert to the original value.
        """
        production_form = Form(self.env['mrp.production'])
        production_form.product_id = self.product_6
        production_form.bom_id = self.bom_4
        production_form.product_qty = 1.0
        production = production_form.save()
        production.action_confirm()

        init_duration_expected = production.workorder_ids.duration_expected

        production.workorder_ids.duration_expected = init_duration_expected + 5

        production.button_mark_done()

        self.assertEqual(production.workorder_ids.duration_expected, round(init_duration_expected + 5, 2))

    def test_workorder_duration_recomputed_after_changing_mo_uom(self):
        """Ensure that workorder expected duration is recomputed when changing the MO UoM.
        """
        # Remove the workcenter capacity so _get_capacity() falls back to the default BoM capacity.
        self.workcenter_2.capacity_ids.unlink()
        mo = self.env['mrp.production'].create({
            'bom_id': self.bom_4.id,
        })
        self.assertEqual(mo.workorder_ids.duration_expected, 60, "Initial workorder duration should be 60 minutes.")
        mo.uom_id = self.uom_dozen
        self.assertEqual(mo.workorder_ids.duration_expected, 720, "Workorder duration should be 720 minutes after changing the MO UoM.")

    def test_workorder_duration_with_bom_quantity_in_a_smaller_uom(self):
        """Check that a work order lasts the full number of cycles when the BoM quantity
        is expressed in a smaller unit than the order.
        """
        self.workcenter_2.capacity_ids.unlink()
        mo = self.env['mrp.production'].create({
            'bom_id': self.bom_4.id,
            'uom_id': self.uom_dozen.id,
            'product_qty': 2.0,
        })
        # 2 Dozens is 24 Units, which needs 24 cycles of 1 Unit at 60 minutes each.
        self.assertEqual(mo.workorder_ids.duration_expected, 1440)

    def test_workorder_duration_with_capacity_in_a_smaller_uom(self):
        """Check that a work order lasts the full number of cycles when the work center
        capacity is expressed in a smaller unit than the order.
        """
        self.workcenter_2.capacity_ids.unlink()
        self.env['mrp.workcenter.capacity'].create({
            'workcenter_id': self.workcenter_2.id,
            'uom_id': self.uom_unit.id,
            'capacity': 2.0,
        })
        mo = self.env['mrp.production'].create({
            'bom_id': self.bom_4.id,
            'uom_id': self.uom_dozen.id,
            'product_qty': 10.0,
        })
        # 10 Dozens is 120 Units, which needs 60 cycles of 2 Units at 60 minutes each.
        self.assertEqual(mo.workorder_ids.duration_expected, 3600)

    def test_multi_edit_start_date_wo(self):
        """
        Test setting the start date for multiple workorders, checking if the finish date
        will be set too. As if the finish date is not set the planned workorder will not
        be shown in planning gantt view
        """
        self.env.company.sudo().tz = 'Europe/Brussels'
        (self.workcenter_1 | self.workcenter_2).tz = 'Europe/Brussels'
        mo = self.env['mrp.production'].create({
            'product_id': self.product.id,
            'uom_id': self.bom_1.uom_id.id,
        })

        wos = self.env['mrp.workorder'].create([
            {
                'name': 'Test order',
                'workcenter_id': self.workcenter_1.id,
                'uom_id': self.bom_1.uom_id.id,
                'production_id': mo.id,
                'duration_expected': 1.0
            },
            {
                'name': 'Test order2',
                'workcenter_id': self.workcenter_2.id,
                'uom_id': self.bom_1.uom_id.id,
                'production_id': mo.id,
                'duration_expected': 2.0
            }
        ])
        dt = datetime(2024, 1, 17, 11)
        wos.date_start = dt

        self.assertEqual(wos[0].date_start, dt)
        self.assertEqual(wos[1].date_start, dt)

        self.assertEqual(wos[0].date_finished, dt + timedelta(hours=1, minutes=1))
        self.assertEqual(wos[1].date_finished, dt + timedelta(hours=1, minutes=2))

    @users('hilda')
    def test_update_mo_with_mrp_user(self):
        """
        Create an MO with an MRP user, in Draft status, try to update its quantity.
        """
        mo_form = Form(self.env['mrp.production'])
        mo_form.product_id = self.product
        mo_form.product_qty = 5
        mo = mo_form.save()
        mo_form.product_qty = 10
        mo_form.save()
        self.assertEqual(mo.product_qty, 10)

    @freeze_time('2017-01-01')
    def test_expected_duration_alternative_wc(self):
        """
            Check that the fastest work center is used when planning the workorder.
            - create two work centers with similar production capacity (1)
                but the work_center_1 with a longer prepartion time for finished product.
            1:/ produce 1 units > work_center_2 faster because
                it does not need much time to start and to finish the production.
            2/ - Create a second mo to produce one unit of P1
                - work_center_1 faster because workcenter_2 is busy despite being faster
                in preparation but it will finish later than workcenter 1.
        """

        self.product_1.uom_id = self.uom_unit.id

        workcenter_1 = self.env['mrp.workcenter'].create({
            'name': 'wc1',
            'time_start': 2,
            'time_stop': 2,
            'time_efficiency': 100,
        })
        workcenter_2 = workcenter_1.copy({'name': 'wc2'})

        workcenter_1.alternative_workcenter_ids = workcenter_2
        workcenter_1.capacity_ids = [Command.create({'product_id': self.product_1.id, 'uom_id': self.product_1.uom_id.id, 'capacity': 1, 'time_start': 10})]
        workcenter_2.capacity_ids = [Command.create({'product_id': self.product_1.id, 'uom_id': self.product_1.uom_id.id, 'capacity': 1, 'time_start': 5})]

        bom = self.env['mrp.bom'].create({
            'product_id': self.product_1.id,
            'product_tmpl_id': self.product_1.product_tmpl_id.id,
            'uom_id': self.uom_unit.id,
            'product_qty': 1.0,
            'type': 'normal',
            'operation_ids': [
                Command.create({'name': 'Test', 'workcenter_id': workcenter_1.id, 'time_cycle': 60, 'sequence': 1}),
            ],
        })

        # mo_1
        mo_form = Form(self.env['mrp.production'])
        mo_form.product_id = self.product_1
        mo_form.bom_id = bom
        mo_form.product_qty = 1
        mo = mo_form.save()
        mo.action_confirm()
        mo.button_plan()
        self.assertEqual(mo.workorder_ids[0].workcenter_id.id, workcenter_2.id)
        self.assertEqual(mo.workorder_ids[0].duration_expected, 65)

        # mo_2
        mo_form = Form(self.env['mrp.production'])
        mo_form.product_id = self.product_1
        mo_form.bom_id = bom
        mo_form.product_qty = 1
        mo_2 = mo_form.save()
        mo_2.action_confirm()
        mo_2.button_plan()
        self.assertEqual(mo_2.workorder_ids[0].workcenter_id.id, workcenter_1.id)
        self.assertEqual(mo_2.workorder_ids[0].duration_expected, 70)

    def test_update_workcenter_adapt_finish_date(self):
        """
        Test that changing the workcenter of a workorder will adapt the end date to make
        sure the duration expected is respected
        """
        self.workcenter_4 = self.env['mrp.workcenter'].create({
            'name': 'Test workcenter',
        })

        self.workcenter_5 = self.env['mrp.workcenter'].create({
            'name': 'Test workcenter',
        })

        operation = self.env['mrp.routing.workcenter'].create({
            'name': 'Test order',
            'workcenter_id': self.workcenter_4.id,
            'bom_id': self.bom_1.id,
            'time_cycle_manual': 30,
        })

        mo = self.env['mrp.production'].create({
            'product_id': self.product.id,
            'uom_id': self.bom_1.uom_id.id,
        })

        dt = datetime(2024, 1, 17, 8)
        wo = self.env['mrp.workorder'].create([
            {
                'name': 'Test order',
                'workcenter_id': self.workcenter_4.id,
                'uom_id': self.bom_1.uom_id.id,
                'production_id': mo.id,
                'duration_expected': 30.0,
                'date_start': dt,
                'operation_id': operation.id,
            }
        ])
        self.assertEqual(wo.date_start, dt)
        self.assertEqual(wo.date_finished, dt + timedelta(hours=0, minutes=30))

        # We change the date finished and make sure the duration expected is adapted
        wo.write({
            'date_finished': dt + timedelta(hours=1),
        })
        self.assertEqual(wo.duration_expected, 60.0)

        # We change the workcenter and make sure the duration expected and the date finish
        # is adapted accordingly
        wo.write({
            'workcenter_id': self.workcenter_5.id,
        })
        self.assertEqual(wo.duration_expected, 30.0)
        self.assertEqual(wo.date_start, dt)
        self.assertEqual(wo.date_finished, dt + timedelta(hours=0, minutes=30))

    def test_update_qty_producing_done_MO_with_lot(self):
        """
        Test that increasing the qty producing of a done MO for a product tracked by lot
        will create an additional sml for the final product with the same producing lot.
        And test that removing products from stock, then increasing the qty producing of the MO
        results in the correct qty of tracked products in stock.
        """
        tracked_product = self.env['product.product'].create({
            'name': 'Super Product',
            'tracking': 'lot',
            'is_storable': True,
            'bom_ids': [Command.create({
                'product_qty': 2.0,
                'bom_line_ids': [Command.create({'product_id': self.product_1.id, 'product_qty': 2.0})],
            })],
        })
        mo = self.env['mrp.production'].create({
            'product_id': tracked_product.id,
            'product_uom_qty': 5.0,
        })
        mo.action_confirm()
        mo.action_generate_serial()
        producing_lot = mo.lot_producing_ids[:1]
        mo.button_mark_done()
        self.assertEqual(mo.state, 'done')
        self.assertEqual(mo.move_finished_ids.lot_ids, producing_lot)
        self.assertEqual(mo.move_finished_ids.move_line_ids.mapped('lot_id'), producing_lot)
        mo.qty_producing = 10.0
        self.assertTrue(all(sml.lot_id == producing_lot for sml in mo.move_finished_ids.move_line_ids))
        self.assertEqual(sum(sml.quantity for sml in mo.move_finished_ids.move_line_ids), 10.0)

        self.env['stock.quant']._update_available_quantity(tracked_product, self.stock_location, -3, lot_id=producing_lot)
        mo.qty_producing = 15.0
        quants = tracked_product.stock_quant_ids.filtered(lambda q: q.location_id == self.stock_location)
        self.assertRecordValues(quants, [
            {'quantity': 12.0, 'lot_id': producing_lot.id},
        ])

    def test_mrp_link_new_operations(self):
        """
        Checks that newly created operations are linked with the correct dependencies.
            - Create and confirm an MO with 2 operations: op1 > op2
            - Start op2 and create a new operation op3
            > The new dependency should be op1 > op2 > op3
        """
        mo = self.env['mrp.production'].create({
            'product_id': self.product_1.id,
            'product_qty': 1.0,
        })
        with Form(mo) as mo_form:
            with mo_form.workorder_ids.new() as line_op_1:
                line_op_1.name = "op1"
                line_op_1.workcenter_id = self.workcenter_1
            with mo_form.workorder_ids.new() as line_op_2:
                line_op_2.name = "op2"
                line_op_2.workcenter_id = self.workcenter_1
        op_1, op_2 = mo.workorder_ids
        mo.action_confirm()
        self.assertFalse(op_1.blocked_by_workorder_ids)
        self.assertEqual(op_2.blocked_by_workorder_ids, op_1)
        op_2.button_start()
        with Form(mo) as mo_form:
            with mo_form.workorder_ids.new() as line_op_3:
                line_op_3.name = "op3"
                line_op_3.workcenter_id = self.workcenter_1
        op_3 = mo.workorder_ids - (op_1 | op_2)
        self.assertFalse(op_1.blocked_by_workorder_ids)
        self.assertEqual(op_2.blocked_by_workorder_ids, op_1)
        self.assertEqual(op_3.blocked_by_workorder_ids, op_2)

    def test_update_mo_from_bom_with_kit(self):
        """
        Test updating an MO from BoM when the finished product has a kit as a component.
        """
        # Test that the finished product has a kit as a component
        kit_bom_line = self.bom_3.bom_line_ids.filtered(lambda line: line.product_id.is_kits)
        self.assertEqual(len(kit_bom_line), 1)
        kit_bom = kit_bom_line.product_id.bom_ids
        self.assertEqual(len(kit_bom.bom_line_ids), 2)
        # Check that other components are present in the BoM
        self.assertEqual(len(self.bom_3.bom_line_ids), 3)
        # Create a MO
        mo = self.env['mrp.production'].create({
            'bom_id': self.bom_3.id,
        })
        mo.action_confirm()
        self.assertEqual(mo.state, 'confirmed')
        self.assertEqual(len(mo.move_raw_ids), 4)
        # keep only the kit as component
        (self.bom_3.bom_line_ids - kit_bom_line).unlink()
        self.assertEqual(self.bom_3.bom_line_ids, kit_bom_line)
        mo.action_update_bom()
        self.assertRecordValues(mo.move_raw_ids, [
            {'product_id': kit_bom.bom_line_ids[0].product_id.id, 'product_uom_qty': 4, 'uom_id': kit_bom.bom_line_ids[0].product_id.uom_id.id},
            {'product_id': kit_bom.bom_line_ids[1].product_id.id, 'product_uom_qty': 6, 'uom_id': kit_bom.bom_line_ids[1].product_id.uom_id.id},
        ])
        # Check propagation upon update of the kit quantity
        kit_bom_line.product_qty = 3
        kit_bom.bom_line_ids[0].product_qty = 4
        mo.action_update_bom()
        self.assertRecordValues(mo.move_raw_ids, [
            {'product_id': kit_bom.bom_line_ids[0].product_id.id, 'product_uom_qty': 12, 'uom_id': kit_bom.bom_line_ids[0].product_id.uom_id.id},
            {'product_id': kit_bom.bom_line_ids[1].product_id.id, 'product_uom_qty': 9, 'uom_id': kit_bom.bom_line_ids[1].product_id.uom_id.id},
        ])
        # Check with multiple kits with different UOMs
        with Form(self.bom_3) as main_bom:
            with main_bom.bom_line_ids.new() as bom_line:
                bom_line.product_id = self.product_5
                bom_line.product_qty = 1
                bom_line.uom_id = self.uom_dozen
        mo.action_update_bom()
        self.assertRecordValues(mo.move_raw_ids, [
            {'product_id': kit_bom.bom_line_ids[0].product_id.id, 'product_uom_qty': 60, 'uom_id': kit_bom.bom_line_ids[0].product_id.uom_id.id},
            {'product_id': kit_bom.bom_line_ids[1].product_id.id, 'product_uom_qty': 45, 'uom_id': kit_bom.bom_line_ids[1].product_id.uom_id.id},
        ])

    def test_update_mo_from_bom_with_kit_variants(self):
        """
        Test updating an MO from BoM when the finished product has a kit with variants as a component.
        """
        # Enable variants
        self.env.user.group_ids += self.env.ref('product.group_product_variant')
        # Create an attribute for variants
        color_attribute = self.env['product.attribute'].create({
            'name': 'Variant Color',
            'value_ids': [
                Command.create({'name': 'White'}),
                Command.create({'name': 'Black'}),
            ],
        })
        colors = color_attribute.value_ids
        paint_products = [
            self.env['product.product'].create({'name': f"{color.name} paint"})
            for color in colors
        ]
        # Create kit product
        kit_product = self.env['product.template'].create([
            {'name': 'Painted Stick'},
        ])
        with Form(kit_product) as prod:
            with prod.attribute_line_ids.new() as attr_line:
                attr_line.attribute_id = color_attribute
                attr_line.value_ids = colors
        self.assertEqual(kit_product.product_variant_count, 2)
        kit_product_bom = self.env['mrp.bom'].create({
            'product_tmpl_id': kit_product.id,
            'product_qty': 1.0,
            'type': 'phantom',
            'bom_line_ids': [
                Command.create({'product_id': self.product_4.product_variant_id.id, 'product_qty': 1}),
                Command.create({'product_id': paint_products[0].product_variant_id.id, 'product_qty': 2, 'bom_product_template_attribute_value_ids': kit_product.product_variant_ids[0].product_template_variant_value_ids.ids}),
                Command.create({'product_id': paint_products[1].product_variant_id.id, 'product_qty': 1, 'bom_product_template_attribute_value_ids': kit_product.product_variant_ids[1].product_template_variant_value_ids.ids}),
            ],
        })
        self.assertEqual(len(kit_product_bom.bom_line_ids), 3)
        # Create a MO
        mo = self.env['mrp.production'].create({
            'bom_id': self.bom_4.id,
        })
        mo.action_confirm()
        self.assertEqual(mo.state, 'confirmed')
        self.assertEqual(len(mo.move_raw_ids), 1)
        # Add a variant of the kit to the main BoM
        with Form(self.bom_4) as main_bom:
            with main_bom.bom_line_ids.new() as bom_line:
                bom_line.product_id = kit_product.product_variant_ids[0]
                bom_line.product_qty = 1
        # Update the MO
        mo.action_update_bom()
        self.assertEqual(len(mo.move_raw_ids), 3)
        self.assertRecordValues(mo.move_raw_ids, [
            {'product_id': self.product_1.id, 'product_qty': 1},
            {'product_id': self.product_4.id, 'product_qty': 1},
            {'product_id': paint_products[0].id, 'product_qty': 2},
        ])
        # Add a different variant of the kit to the main BoM
        with Form(self.bom_4) as main_bom:
            with main_bom.bom_line_ids.new() as bom_line:
                bom_line.product_id = kit_product.product_variant_ids[1]
                bom_line.product_qty = 1
        # Update the MO
        mo.action_update_bom()
        self.assertEqual(len(mo.move_raw_ids), 4)
        self.assertRecordValues(mo.move_raw_ids, [
            {'product_id': self.product_1.id, 'product_qty': 1},
            {'product_id': self.product_4.id, 'product_qty': 2},
            {'product_id': paint_products[0].id, 'product_qty': 2},
            {'product_id': paint_products[1].id, 'product_qty': 1},
        ])

    @freeze_time('2024-11-26 9:00')
    def test_workorder_planning_validity_with_workcenters(self):
        # Create a workcenter with no pauses
        week_days = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
        resource_calendar = self.env['resource.calendar'].sudo().create({
            'name': 'Default Calendar',
            'company_id': False,
            'hours_per_day': 24,
            'attendance_ids': [
                Command.create({
                    'dayofweek': str(week_days.index(day)),
                    'hour_from': 0,
                    'hour_to': 24,
                })
                for day in week_days
            ],
        })
        workcenter_5 = self.env['mrp.workcenter'].create({
            'name': 'Workcenter no pause',
            'time_start': 0,
            'time_stop': 0,
            'time_efficiency': 100,
            'resource_calendar_id': resource_calendar.id
        })

        bom = self.env['mrp.bom'].create({
            'product_id': self.product_6.id,
            'product_tmpl_id': self.product_6.product_tmpl_id.id,
            'ready_to_produce': 'asap',
            'product_qty': 1.0,
            'operation_ids': [Command.create({
                'name': 'Cutting Machine',
                'workcenter_id': self.workcenter_2.id,
                'time_cycle': 1,
                'sequence': 1,
                'time_cycle_manual': 360,
            })],
            'type': 'normal'
            })

        production_form = Form(self.env['mrp.production'])
        production_form.bom_id = bom
        production = production_form.save()

        production.action_confirm()
        production.button_plan()

        self.assertEqual(fields.Datetime.now(), production.workorder_ids.date_start)
        self.assertEqual(fields.Datetime.now() + timedelta(hours=7), production.workorder_ids.date_finished, "The time difference should be 7 hours: 6 for the shift and 1 for the lunch pause")

        production.workorder_ids.workcenter_id = workcenter_5
        self.assertEqual(fields.Datetime.now(), production.workorder_ids.date_start)
        self.assertEqual(fields.Datetime.now() + timedelta(hours=6), production.workorder_ids.date_finished, "The time difference should be 6 hours: 6 for the shift and 0 for the lunch pause")

        production.workorder_ids.workcenter_id = self.workcenter_2.id
        workcenter_5.time_efficiency = 50
        self.assertEqual(production.workorder_ids.date_finished, fields.Datetime.now() + timedelta(hours=7), "The time difference should be 7 hours: 6 for the shift and 1 for the lunch pause")
        production.workorder_ids.workcenter_id = workcenter_5
        self.assertEqual(production.workorder_ids.date_finished, fields.Datetime.now() + timedelta(hours=12), "The time difference should be 12 hours: 6 / 0.5 for the shift and 0 for the lunch pause")
        production.workorder_ids.workcenter_id = self.workcenter_2.id
        self.assertEqual(production.workorder_ids.date_finished, fields.Datetime.now() + timedelta(hours=7), "The time difference should be 7 hours: 6 for the shift and 1 for the lunch pause")

    def test_compute_tracked_time_3(self):
        """
        Checks that the expected duration calculation is correct when the BoM has a different UoM than the product.
        """
        # Change the BoM UoM to be Dozens instead of Units
        self.bom_4.uom_id = self.uom_dozen

        self.env.user.group_ids += self.env.ref('mrp.group_mrp_routings')
        production_form = Form(self.env['mrp.production'])
        production_form.bom_id = self.bom_4
        production = production_form.save()
        production.action_confirm()
        production.button_plan()
        production_form = Form(production)
        production_form.qty_producing = 1
        production = production_form.save()
        production.workorder_ids[0].duration = 15
        production.button_mark_done()

        production_form = Form(self.env['mrp.production'])
        production_form.bom_id = self.bom_4
        production = production_form.save()
        self.assertEqual(production.workorder_ids[0].duration_expected, 15)

    def test_mo_without_resource_calendar(self):
        self.workcenter_1.resource_calendar_id = self.env['resource.calendar'].create({
            'name': 'Flexible Calendar',
            'company_id': self.workcenter_1.company_id.id,
            'calendar_type': 'undefined',
            'attendance_ids': [],
        })

        mo = self.env['mrp.production'].create({
            'product_id': self.product_1.id,
            'workorder_ids': [Command.create({
                'name': 'Test Workorder',
                'uom_id': self.product_1.uom_id.id,
                'workcenter_id': self.workcenter_1.id,
            })],
        })

        dt_start = datetime(2024, 12, 12, 8, 30)
        dt_finished = datetime(2024, 12, 13, 8, 30)

        mo.workorder_ids[0].date_start = dt_start
        mo.workorder_ids[0].date_finished = dt_finished
        mo.action_confirm()
        mo.button_mark_done()

        self.assertEqual(mo.state, 'done')
        self.assertEqual(mo.workorder_ids[0].duration_expected, 1440.0)

    def test_additional_transfer_creation_in_progress_state(self):
        """
        Test the creation of additional component transfers for MOs in 'progress' and 'to_close'
        state for both 2-step and 3-step MRP processes:
            - If the picking is not validated, the extra quantity updates the existing move within the picking.
            - If the picking is validated, a new picking is created for that extra quantity.
        """
        self.warehouse_1.manufacture_steps = 'pbm'

        product = self.env['product.product'].create({
            'name': 'Product',
            'is_storable': True,
            'bom_ids': [Command.create({
                'product_qty': 2.0,
                'bom_line_ids': [Command.create({
                    'product_id': self.product_1.id,
                    'product_qty': 2.0,
                })],
            })],
        })

        mo = self.env['mrp.production'].create({
            'product_id': product.id,
            'product_uom_qty': 1.0,
        })
        mo.action_confirm()

        # Verify that initially only one picking is created.
        self.assertEqual(mo.delivery_count, 1.0)
        mo.picking_ids.button_validate()

        # Unlock MO and update the raw material quantity.
        mo.is_locked = False
        mo_form = Form(mo)
        with mo_form.move_raw_ids.edit(0) as move:
            move.product_uom_qty = 3
        mo = mo_form.save()

        # Verify that a new picking is created when mo is in confirmed state.
        self.assertEqual(mo.delivery_count, 2.0)
        mo.picking_ids.filtered(lambda picking: picking.state != "done").button_validate()

        # Start the MO so that mo state is in progress.
        mo.action_start()

        # Update the raw material quantity again.
        mo_form = Form(mo)
        with mo_form.move_raw_ids.edit(0) as move:
            move.product_uom_qty += 2
        mo = mo_form.save()

        # Verify that new picking is also created when mo is in 'progress' state.
        self.assertEqual(mo.delivery_count, 3.0)

        # Update the raw material quantity again but now quantity updates in exiting moves of picking.
        mo_form = Form(mo)
        with mo_form.move_raw_ids.edit(0) as move:
            move.product_uom_qty += 3
        mo = mo_form.save()

        # For that new picking is not created.
        self.assertEqual(mo.delivery_count, 3.0)

        # Now check the latest not-done picking's quantity.
        not_done_picking = mo.picking_ids.filtered(lambda picking: picking.state != "done")
        self.assertEqual(not_done_picking.move_ids.product_uom_qty, 5.0)
        not_done_picking.button_validate()

        # Verify that new picking is also created when mo is in 'to_close' state.
        mo_form = Form(mo)
        mo_form.qty_producing = 1.0
        mo = mo_form.save()

        mo_form = Form(mo)
        with mo_form.move_raw_ids.edit(0) as move:
            move.product_uom_qty += 3
        mo = mo_form.save()

        # Now check the latest not-done picking's quantity.
        self.assertEqual(mo.delivery_count, 4.0)
        not_done_picking = mo.picking_ids.filtered(lambda picking: picking.state != "done")
        self.assertEqual(not_done_picking.move_ids.product_uom_qty, 3.0)

    def test_wo_date_finished_on_done_unplanned_mo(self):
        """
        Checks that the work order's date_finished and leave_id.date_to fields are equal to
        the date_finished field on a done manufacturing order that was not planned.
        """
        production_form = Form(self.env['mrp.production'])
        production_form.bom_id = self.bom_4
        production = production_form.save()

        production.action_confirm()

        self.assertFalse(production.workorder_ids[0].date_finished)
        self.assertFalse(production.workorder_ids[0].leave_id)

        production.button_mark_done()

        self.assertAlmostEqual(production.workorder_ids[0].date_finished, production.date_finished, delta=timedelta(seconds=2))
        self.assertAlmostEqual(production.workorder_ids[0].leave_id.date_to, production.date_finished, delta=timedelta(seconds=2))

    def test_child_mo_after_qty_parent_mo_update(self):
        """
        Test that all child MOs will be found after the parent MO has been updated.
        Suppose three manufactured products A, B and C:
        - Product A (grandparent)-> Bom:
            - Product B (parent)-> Bom:
                - Product C (child) -> Bom:
                    - component
        (B + C) have the routes MTO + Manufacture
        so producing one unit of A -> should generate a MO for B and C
        """
        warehouse = self.env['stock.warehouse'].search([('company_id', '=', self.env.company.id)], limit=1)
        mto_route = warehouse.mto_pull_id.route_id
        manufacture_route = warehouse.manufacture_pull_id.route_id
        mto_route.active = True

        grandparent, parent, child = self.env['product.product'].create([{
            'name': n,
            'is_storable': True,
            'route_ids': [(6, 0, mto_route.ids + manufacture_route.ids)],
        } for n in ['grandparent', 'parent', 'child']])
        component = self.env['product.product'].create({
            'name': 'component',
        })

        self.env['mrp.bom'].create([{
            'product_tmpl_id': finished_product.product_tmpl_id.id,
            'product_qty': 1,
            'type': 'normal',
            'bom_line_ids': [
                Command.create({'product_id': compo.id, 'product_qty': 1}),
            ],
        } for finished_product, compo in [(grandparent, parent), (parent, child), (child, component)]])
        grandparent_production = self.env['mrp.production'].create({
            'bom_id': grandparent.bom_ids.id,
        })
        grandparent_production.action_confirm()
        child_production, parent_production = self.env['mrp.production'].search([('product_id', 'in', (parent + child).ids)], order='id desc', limit=2)
        self.assertTrue(grandparent_production._get_children(), parent_production)
        self.assertTrue(parent_production._get_children(), child_production)
        update_quantity_wizard = self.env['change.production.qty'].create({
            'mo_id': grandparent_production.id,
            'product_qty': 2,
        })
        # Update the quantity to produce of the grandparent to 2, this should update the quantity for both the parent and the child.
        update_quantity_wizard.change_prod_qty()
        self.assertEqual(grandparent_production.move_raw_ids.product_uom_qty, 2)
        self.assertEqual(parent_production.product_qty, 2)
        self.assertEqual(child_production.product_qty, 2)
        # Cancel the grandparent production, this should log a cancellation activity on the parent productions.
        grandparent_production.action_cancel()
        self.assertRegex(
            parent_production.activity_ids[-1:].note,
            fr"Exception\(s\) occurred on the manufacturing order\(s\):[\s\S]*{grandparent_production.name}.*\n\s*2\.0 Units of parent\n\s*cancelled"
        )

    def test_workcenter_with_resource_calendar_from_another_company(self):
        """Test that only the resource calendars from the same
        company as the work center can be set."""
        new_company = self.env['res.company'].sudo().create({'name': "new company"})
        resource_calendar = self.env['resource.calendar'].sudo().create({
            'name': 'Default Calendar',
            'company_id': new_company.id,
            'hours_per_day': 24,
        })
        with self.assertRaises(UserError):
            self.workcenter_1.resource_calendar_id, = resource_calendar

    def test_workorder_without_product(self):
        mo_form = Form(self.env['mrp.production'])
        with self.assertRaises(AssertionError):
            mo_form.save()

        mo_form.product_id = self.product_1
        mo_form.product_qty = 1.0
        mo = mo_form.save()

        self.assertFalse(mo.workorder_ids)

        with mo_form.workorder_ids.new() as wo:
            wo.name = "Cutting"
            wo.workcenter_id = self.workcenter_1
        mo = mo_form.save()

        self.assertTrue(mo.workorder_ids)
        self.assertEqual(len(mo.workorder_ids), 1)
        self.assertEqual(mo.product_id, wo.product_id)

    def test_mo_modify_date_with_manuf_lead_time(self):
        """ A direct write on MrpProduction.date_start should result in that exact date value being
        written to the MO.
        """
        finished_product = self.env['product.product'].create({'name': 'finished product'})
        finished_bom_id = self.env['mrp.bom'].create({
            'produce_delay': 17,
            'product_id': finished_product.id,
            'product_tmpl_id': finished_product.product_tmpl_id.id,
            'uom_id': self.uom_unit.id,
            'product_qty': 1.0,
            'bom_line_ids': [Command.create({'product_id': self.product.id, 'product_qty': 1})],
        })
        mo = self.env['mrp.production'].create({'bom_id': finished_bom_id.id})
        mo.action_confirm()
        original_start_date = mo.date_start
        with Form(mo) as production_form:
            production_form.date_start = fields.Date.today() - timedelta(days=10)
        self.assertEqual(mo.date_start.date(), original_start_date.date() - timedelta(days=10))
        with Form(mo) as production_form:
            production_form.date_start = original_start_date
        self.assertEqual(mo.date_start, original_start_date)

    def test_json_popover_with_workorder_dependence(self):
        """
        Check that json_popover is correctly computed for workorders with dependencies
        """
        bom = self.env['mrp.bom'].create({
            'product_tmpl_id': self.product.product_tmpl_id.id,
            'product_qty': 1,
            'type': 'normal',
            'allow_operation_dependencies': True,
            'operation_ids': [
                Command.create({'name': 'Super op 1', 'workcenter_id': self.workcenter_2.id, 'sequence': 1}),
                Command.create({'name': 'Super op 2', 'workcenter_id': self.workcenter_2.id, 'sequence': 2}),
                Command.create({'name': 'Super op 3', 'workcenter_id': self.workcenter_2.id, 'sequence': 2}),
            ]
        })
        bom.operation_ids[-1].blocked_by_operation_ids = bom.operation_ids[:2]
        mo = self.env['mrp.production'].create({'bom_id': bom.id})
        mo.action_confirm()
        date_start = fields.Date.today()
        date_finished = fields.Date.today() + timedelta(days=5)
        wos_to_set = mo.workorder_ids - mo.workorder_ids[1]
        wos_to_set.write({ 'date_start': date_start, 'date_finished': date_finished })
        self.assertTrue(mo.workorder_ids[-1].has_conflicts)

    def test_final_product_as_component(self):
        """ Test the production of a product with itself as a component """
        self.productA.tracking = 'serial'
        serial_number = self.env['stock.lot'].create({
            'name': 'SAME-SN',
            'product_id': self.productA.id,
        })
        self.env['stock.quant']._update_available_quantity(self.productA, self.stock_location, 1, lot_id=serial_number)

        # Producing the product with another component
        with Form(self.env['mrp.production']) as mo_form:
            mo_form.product_id = self.productA
            mo_form.product_qty = 1
            with mo_form.move_raw_ids.new() as move:
                move.product_id = self.productB
                move.product_uom_qty = 1
            mo = mo_form.save()
        self.assertTrue(mo.show_generate_bom)

        # Change the component to the end product
        with Form(mo) as mo_form:
            with mo_form.move_raw_ids.edit(0) as move:
                move.product_id = self.productA
        self.assertFalse(mo.show_generate_bom)

        mo.action_confirm()
        self.assertEqual(mo.move_raw_ids.lot_ids, serial_number)
        mo.lot_producing_ids = serial_number
        mo.move_raw_ids.picked = True

        mo.button_mark_done()
        self.assertEqual(mo.lot_producing_ids, mo.move_raw_ids.lot_ids)
        qty_final = self.env['stock.quant']._get_available_quantity(
            self.productA, self.stock_location, lot_id=serial_number
        )
        self.assertEqual(qty_final, 1, "We consumed 1 product (-1) and we produced 1 product (+1)")

        # Doing it again so that it becomes a "problematic" id for the `_check_sn_uniqueness`, as the sn was already consumed once
        with Form(self.env['mrp.production']) as mo_form:
            mo_form.product_id = self.productA
            mo_form.product_qty = 1
            with mo_form.move_raw_ids.new() as move:
                move.product_id = self.productA
                move.product_uom_qty = 1
            mo = mo_form.save()
        mo.action_confirm()
        mo.lot_producing_ids = serial_number
        mo.move_raw_ids.picked = True
        mo.button_mark_done()
        self.assertEqual(self.env['stock.quant']._get_available_quantity(self.productA, self.stock_location, lot_id=serial_number), 1)

    def test_product_qty_digits_precision(self):
        self.env['decimal.precision'].sudo().search([('name', '=', 'Product Unit')]).digits = 5
        mo = self.env['mrp.production'].create({
            'bom_id': self.bom_1.id,
            'product_qty': 1.23456,
        })
        mo.action_confirm()
        self.assertEqual(mo.product_qty, 1.23456)
        mo.button_mark_done()
        self.assertEqual(mo.state, 'done')
        # unbuild the MO
        unbuild_form = Form(self.env['mrp.unbuild'])
        unbuild_form.product_id = self.bom_1.product_id
        unbuild_form.product_qty = 1.23456
        unbuild_form.mo_id = mo
        unbuild_order = unbuild_form.save()
        unbuild_order.action_unbuild()
        self.assertEqual(unbuild_order.state, 'done')
        self.assertEqual(unbuild_order.product_qty, 1.23456)

    def test_generate_serial_numbers_wizard(self):
        # Make a first order for a serial product with a quantity of 5
        mo, _bom, p_final, _p1, _p2 = self.generate_mo(tracking_final='serial', qty_final=5)
        res_dict = mo.action_generate_serial()
        self.assertEqual(res_dict.get('res_model'), 'mrp.production.serials')
        serials_wizard = Form.from_action(self.env, res_dict)
        self.assertEqual(serials_wizard.serial_numbers, '')
        serials_wizard.lot_name = 'sn#01'
        serials_wizard.lot_quantity = mo.product_uom_qty
        res_dict = serials_wizard.save().action_generate_serial_numbers()
        serials_wizard = Form.from_action(self.env, res_dict)
        self.assertEqual(serials_wizard.serial_numbers, 'sn#01\nsn#02\nsn#03\nsn#04\nsn#05')
        serials_wizard.save().action_apply()
        # Check the first generated serial numbers
        self.assertEqual(mo.lot_producing_ids.mapped('name'), ['sn#01', 'sn#02', 'sn#03', 'sn#04', 'sn#05'])
        mo.button_mark_done()
        # Make a second one with a quantity of 3 and a custom serial number
        mo_form = Form(self.env['mrp.production'])
        p_final.serial_prefix_format = "customMRPSerial"
        mo_form.product_id = p_final
        mo_form.product_qty = 3
        mo2 = mo_form.save()
        mo2.action_confirm()
        res_dict = mo2.action_generate_serial()
        serials_wizard = Form.from_action(self.env, res_dict)
        self.assertEqual(serials_wizard.lot_name, 'customMRPSerial0000001')
        serials_wizard.lot_quantity = mo2.product_uom_qty
        res_dict = serials_wizard.save().action_generate_serial_numbers()
        serials_wizard = Form.from_action(self.env, res_dict)
        serials_wizard.save().action_apply()
        # Check that the serial numbers follow the sequence
        self.assertEqual(mo2.lot_producing_ids.mapped('name'), ['customMRPSerial0000001', 'customMRPSerial0000002', 'customMRPSerial0000003'])

    def test_copy_operation_excludes_variant(self):
        """Test to ensure that copying an operation clears the product variant field (bom_product_template_attribute_value_ids)
        and does not copy it from the original."""
        bom = self.env['mrp.bom'].create({
            'product_tmpl_id': self.product_7_template.id,
            'operation_ids': [Command.create({
                'name': 'Weld Machine',
                'workcenter_id': self.workcenter_1.id,
                'bom_product_template_attribute_value_ids': [Command.link(self.product_7_attr1_v1.id)],
            })]
        })
        operation = bom.operation_ids
        operation.with_context(bom_id=bom.id).copy_to_bom()
        self.assertEqual(len(bom.operation_ids), 2)
        copied_operation = bom.operation_ids[1]
        self.assertFalse(copied_operation.bom_product_template_attribute_value_ids, "'Apply on Variants' should not be copied to the new operation.")

    def test_mo_split_with_qty_producing(self):
        """Test to ensure that splitting an MO with a quantity producing is working as intended
        i.e Only splitting with a quantity less than the original quantity to produce and more than 0.
        """
        mo = self.env['mrp.production'].create({
            'bom_id': self.bom_1.id,
            'product_qty': 10,
        })
        mo.action_confirm()
        mo.qty_producing = 8
        mo.action_split()
        self.assertEqual(mo.qty_producing, mo.product_qty)  # MO product_qty = 8
        with self.assertRaises(UserError):
            mo.action_split()
        mo.action_start()
        mo.qty_producing = 0
        with self.assertRaises(UserError):
            mo.action_split()

    def test_compute_date_finished_with_workcenter_calendar(self):
        """
        Test that finished date of the production depends properly on the workcenter availability.

        Have two wokcenters: WC1 (op 1) opened 8/5, WC2 opened 24/5 (op 2, 3)

        Check finish date for a production of:
            - 1 unit
            - 10 units (exceeds one day of work for WC1)
        """
        calendars = self.env['resource.calendar'].sudo().create([
            {
                'attendance_ids': [
                    Command.create({
                        'dayofweek': str(weekday),
                        'day_period': period,
                        'hour_from': am_start if period == 'morning' else pm_start,
                        'hour_to': am_end if period == 'morning' else pm_end,
                    })
                    for weekday in range(5)
                    for period in ('morning', 'afternoon')
                ],
                'leave_ids': [Command.create({
                    'date_from': datetime(2024, 1, 8, 0, 0, 0),
                    'date_to': datetime(2024, 1, 9, 0, 0, 0),
                })],
                'name': name,
            }
            for am_start, am_end, pm_start, pm_end, name in [
                (8, 12, 13, 17, 'Test calendar 40h'),
                (0, 12, 12, 24, 'Test full calendar 24h/5d'),
            ]
        ])
        self.company.sudo().tz = 'UTC'
        workcenters = self.env['mrp.workcenter'].create([
            {
                'name': f'Simple Workcenter {i}',
                'time_start': 0,
                'time_stop': 0,
                'time_efficiency': time_efficiency,
                'resource_calendar_id': calendars[i].id,
            }
            for i, time_efficiency in enumerate([50, 100])
        ])
        bom = self.env['mrp.bom'].create({
            'product_tmpl_id': self.product_6.product_tmpl_id.id,
            'product_qty': 1.0,
            'operation_ids': [
                Command.create({'name': 'Op 1', 'workcenter_id': workcenters[0].id,
                        'time_mode_batch': 1, 'time_mode': "auto", 'time_cycle_manual': 18}),
                Command.create({'name': 'Op 2', 'workcenter_id': workcenters[1].id,
                        'time_mode_batch': 1, 'time_mode': "auto", 'time_cycle_manual': 24}),
                Command.create({'name': 'Op 3', 'workcenter_id': workcenters[1].id,
                        'time_mode_batch': 1, 'time_mode': "auto", 'time_cycle_manual': 66}),
            ],
            'type': 'normal',
            'bom_line_ids': [
                Command.create({'product_id': self.product_1.id, 'product_qty': 1}),
            ],
        })
        production = self.env['mrp.production'].create(
            {
                'product_id': self.product_6.id,
                'bom_id': bom.id,
                'product_qty': 1,
                'date_start': datetime(2024, 1, 1, 8, 0, 0),
            },
        )
        production.action_confirm()
        self.assertAlmostEqual(production.date_finished, datetime(2024, 1, 1, 9, 30, 0), delta=timedelta(seconds=2))

        production.write({'date_start': datetime(2024, 1, 1, 10, 0, 0), 'product_qty': 10})
        # First WC finished on the first day, the second one still has 1 hour to do
        self.assertAlmostEqual(production.date_finished, datetime(2024, 1, 2, 1, 0, 0), delta=timedelta(seconds=2))

        production.write({'date_start': datetime(2024, 1, 1, 16, 0, 0)})
        # Start at 16pm, so still 5h to do the next day
        self.assertAlmostEqual(production.date_finished, datetime(2024, 1, 2, 14, 0, 0), delta=timedelta(seconds=2))

        production.write({'date_start': datetime(2024, 1, 5, 16, 0, 0)})
        # The workcenter does not work in the weekend + the monday is a leave
        self.assertAlmostEqual(production.date_finished, datetime(2024, 1, 9, 14, 0, 0), delta=timedelta(seconds=2))

    def test_mark_done_multi_mo_with_different_uom(self):
        """Test marking multiple productions as done with different product UoMs."""
        mo1, mo2 = self.env['mrp.production'].create([
            {'product_id': self.product_1.id},
            {'product_id': self.product_3.id},
        ])
        wo1, wo2 = self.env['mrp.workorder'].create([
            {
                'name': 'Test order1',
                'workcenter_id': self.workcenter_1.id,
                'uom_id': self.product_1.uom_id.id,
                'production_id': mo1.id,
            },
            {
                'name': 'Test order2',
                'workcenter_id': self.workcenter_1.id,
                'uom_id': self.product_3.uom_id.id,
                'production_id': mo2.id,
            }
        ])

        mos = mo1 | mo2
        mos.action_confirm()
        mos.button_mark_done()

        self.assertEqual(mo1.state, 'done')
        self.assertEqual(mo2.state, 'done')
        self.assertNotEqual(mo1.workorder_ids.uom_id, mo2.workorder_ids.uom_id)
        self.assertEqual(mo1.product_qty, mo2.product_qty)
        self.assertEqual(wo1.qty_produced, wo2.qty_produced)

    def test_plan_as_soon_as_possible(self):
        now = datetime.now()
        self.product_1.is_storable = True
        # Receive component in 3 weeks on next monday
        receipt_form = Form(self.env['stock.picking'])
        receipt_form.partner_id = self.partner
        receipt_form.picking_type_id = self.picking_type_in
        receipt_form.scheduled_date = now + timedelta(days=21 + (7 - now.weekday()))
        receipt = receipt_form.save()
        with receipt_form.move_ids.new() as move_line:
            move_line.product_id = self.product_1
            move_line.product_uom_qty = 100
        receipt = receipt_form.save()
        receipt.action_confirm()
        # Make production order
        production_form = Form(self.env['mrp.production'])
        production_form.bom_id = self.bom_4
        production = production_form.save()
        production.action_confirm()
        # Check plan at date : on receipt's date or later
        production.date_start = max(production.move_raw_ids.filtered('forecast_expected_date').mapped('forecast_expected_date'))
        production.button_plan(as_soon_as_possible=False)
        self.assertGreaterEqual(production.date_start, receipt.scheduled_date)
        # Check plan as soon as possible : now or later
        production.button_unplan()
        production.button_plan()
        self.assertGreaterEqual(production.date_start, now)

    def test_update_component_qty_consumption(self):
        """Ensure that when updating the component's quantity to consume,
        the move is not marked as picked allowing the new quantity to be
        correctly reserved."""
        group_unlock_mo = self.env.ref('mrp.group_unlocked_by_default')
        self.env.user.group_ids += group_unlock_mo
        self.bom_1.bom_line_ids.product_id.is_storable = True
        self.env['stock.quant']._update_available_quantity(self.bom_1.bom_line_ids[0].product_id, self.stock_location, 10)
        self.env['stock.quant']._update_available_quantity(self.bom_1.bom_line_ids[1].product_id, self.stock_location, 10)
        mo = self.env['mrp.production'].create({
            'bom_id': self.bom_1.id,
        })
        mo.action_confirm()
        self.assertEqual(mo.move_raw_ids.mapped('product_uom_qty'), [2.0, 4.0])
        self.assertEqual(mo.move_raw_ids.mapped('quantity'), [2.0, 4.0])
        self.assertEqual(mo.move_raw_ids.mapped('picked'), [False, False])
        mo_form = Form(mo)
        with mo_form.move_raw_ids.edit(1) as move:
            move.product_uom_qty = 5
        mo = mo_form.save()
        self.assertEqual(mo.move_raw_ids.mapped('quantity'), [2.0, 5.0])
        self.assertEqual(mo.move_raw_ids.mapped('picked'), [False, False])
        warning = Form.from_action(self.env, mo.button_mark_done()).save()
        self.assertRecordValues(warning.mrp_consumption_warning_line_ids, [
            {'product_consumed_qty_uom': 5.0, 'product_expected_qty_uom': 4.0},
        ])
        warning.action_confirm()
        self.assertEqual(mo.state, 'done')

    def test_change_bom_and_quantity_together(self):
        """Ensure that changing the BoM and the production quantity together before saving
        does not create duplicate work orders for the same operation.
        """
        mo = self.env['mrp.production'].create({
            'product_id': self.bom_2.product_id.id
        })
        self.assertFalse(mo.workorder_ids)
        self.assertEqual(len(self.bom_2.operation_ids), 1)
        mo_form = Form(mo)
        mo_form.bom_id = self.bom_2
        mo_form.product_qty = 10
        mo = mo_form.save()
        self.assertEqual(len(mo.workorder_ids), 1)

    def test_workorder_update_based_on_bom_and_qty_onchanges(self):
        """Test that work orders are updated rather than duplicated when
        switching BoMs and then modifying the quantity in the draft form.
        """
        product = self.env['product.product'].create({
            'name': 'Test Finished Product',
            'is_storable': True,
        })
        workcenter = self.env['mrp.workcenter'].create({'name': 'Assembly Line'})
        operation_vals = [Command.create({
            'name': 'Manual Assembly',
            'workcenter_id': workcenter.id,
            'time_cycle': 60,
            'sequence': 1,
        })]
        bom_empty, bom_with_ops = self.env['mrp.bom'].create([{
            'product_tmpl_id': product.product_tmpl_id.id,
            'product_qty': 1.0,
            'operation_ids': vals,
        } for vals in ([], operation_vals)])

        mo = self.env["mrp.production"].create({
            "product_id": product.id,
            "bom_id": bom_empty.id,
            "product_qty": 1.0,
        })

        with Form(mo) as mo_form:
            mo_form.bom_id = bom_with_ops
            self.assertEqual(len(mo_form.workorder_ids), 1)
            mo_form.product_qty = 10.0
            self.assertEqual(len(mo_form.workorder_ids), 1)
            mo_form.bom_id = bom_empty
            self.assertEqual(len(mo_form.workorder_ids), 0)
            mo_form.bom_id = bom_with_ops
            self.assertEqual(len(mo_form.workorder_ids), 1)
            mo_form.bom_id = self.env['mrp.bom']
            self.assertEqual(len(mo_form.workorder_ids), 0)

    def test_consumption_issue_only_for_compatible_variant(self):
        """A consumption issue should not be triggered for components that are not compatible with the produced variant."""
        self.product_4.product_tmpl_id.attribute_line_ids = [Command.create({
            'attribute_id': self.color_attribute.id,
            'value_ids': [Command.set(self.color_attribute.value_ids[0:2].ids)],
        })]
        product_red, product_blue = self.product_4.product_variant_ids
        # First BoM line applies only to Blue variant
        self.bom_1.bom_line_ids[0].bom_product_template_attribute_value_ids = self.product_4.attribute_line_ids.product_template_value_ids[1]
        # Case 1: Product variant = red
        mo = self.env['mrp.production'].create({
            'bom_id': self.bom_1.id,
            'product_id': product_red.id,
        })
        # The BoM contains 2 lines but only 1 raw move should be created
        self.assertEqual(len(self.bom_1.bom_line_ids), 2)
        self.assertEqual(len(mo.move_raw_ids), 1)
        mo.action_confirm()
        mo.button_mark_done()
        self.assertEqual(mo.state, 'done', "The MO should be completed without any consumption issue since the missing component is not compatible with the variant to produce.")
        # Case 2: Blue variant
        mo_2 = self.env['mrp.production'].create({
            'bom_id': self.bom_1.id,
            'product_id': product_blue.id,
        })
        self.assertEqual(len(mo_2.move_raw_ids), 2)
        mo_2.move_raw_ids[0].unlink()  # Remove one component to simulate missing consumption
        mo_2.action_confirm()
        action = mo_2.button_mark_done()
        self.assertEqual(action['res_model'], 'mrp.consumption.warning', "A consumption issue must be triggered when a component is missing.")

    def test_mo_planning_after_toggling_bom_dependencies(self):
        """
        When a BOM's 'allow_operation_dependencies' field is toggled after an MO is created,
        the old sequence needs to be cleared and replaced when planning the order
        """
        test_bom = self.bom_3.copy()
        test_bom.allow_operation_dependencies = True
        mo_form = Form(self.env['mrp.production'])
        mo_form.bom_id = test_bom
        mo = mo_form.save()
        op_1, op_2, op_3, = mo.workorder_ids[:3]
        op_1.blocked_by_workorder_ids = [Command.link(op_2.id)]
        op_2.blocked_by_workorder_ids = [Command.link(op_3.id)]
        mo.action_confirm()
        test_bom.allow_operation_dependencies = False
        mo.button_plan()
        self.assertTrue(mo.is_planned)

    def test_update_bom_removes_deleted_operation_workorder(self):
        """
        When an operation is deleted from the BOM and action_update_bom is called on a
        confirmed MO, the workorder for the deleted operation must be removed from workorder_ids.
        """
        bom = self.env['mrp.bom'].create({
            'product_tmpl_id': self.product.product_tmpl_id.id,
            'product_qty': 1.0,
            'operation_ids': [
                Command.create({'name': 'Operation 1', 'workcenter_id': self.workcenter_1.id}),
                Command.create({'name': 'Operation 2', 'workcenter_id': self.workcenter_2.id}),
            ],
        })
        operation_to_update, operation_to_delete = bom.operation_ids
        mo = self.env['mrp.production'].create({
            'product_id': self.product.id,
            'bom_id': bom.id,
            'product_qty': 1.0,
        })
        mo.action_confirm()
        self.assertEqual(mo.state, 'confirmed')
        workorder_to_delete = mo.workorder_ids.filtered(lambda wo: wo.operation_id == operation_to_delete)
        self.assertRecordValues(mo.workorder_ids - workorder_to_delete, [{'duration_expected': 90.0}])

        operation_to_update.time_cycle_manual = 40.0
        operation_to_delete.unlink()
        mo.action_update_bom()
        self.assertRecordValues(mo.workorder_ids, [{'operation_id': operation_to_update.id, 'duration_expected': 65.0}])

    def test_update_bom_with_cancelled_workorder_of_deleted_operation(self):
        """
        Check that updating the BoM of a confirmed MO still works when an operation whose
        work order is cancelled has been removed from the BoM.
        """
        bom = self.env['mrp.bom'].create({
            'product_tmpl_id': self.product.product_tmpl_id.id,
            'product_qty': 1.0,
            'operation_ids': [
                Command.create({'name': 'Operation 1', 'workcenter_id': self.workcenter_1.id}),
                Command.create({'name': 'Operation 2', 'workcenter_id': self.workcenter_2.id}),
            ],
        })
        cancelled_operation, remaining_operation = bom.operation_ids
        mo = self.env['mrp.production'].create({
            'product_id': self.product.id,
            'bom_id': bom.id,
            'product_qty': 1.0,
        })
        mo.action_confirm()
        cancelled_workorder = mo.workorder_ids.filtered(lambda wo: wo.operation_id == cancelled_operation)
        cancelled_workorder.action_cancel()
        self.assertEqual(cancelled_workorder.state, 'cancel')
        # the Update BoM button is only shown on a draft or confirmed MO
        self.assertEqual(mo.state, 'confirmed')

        cancelled_operation.unlink()
        mo.action_update_bom()
        self.assertRecordValues(mo.workorder_ids, [
            {'operation_id': False, 'state': 'cancel'},
            {'operation_id': remaining_operation.id, 'state': 'ready'},
        ])

    @freeze_time('2025-10-01 08:00')
    def test_update_bom_keeps_workorder_planning(self):
        """
        Check that updating the BoM of a planned MO after a component change keeps its work
        orders planned at the same time.
        """
        final_product, component = self.product, self.product_1
        bom = self.env['mrp.bom'].create({
            'product_tmpl_id': final_product.product_tmpl_id.id,
            'product_qty': 1.0,
            'bom_line_ids': [Command.create({'product_id': component.id, 'product_qty': 1})],
            'operation_ids': [
                Command.create({'name': 'Operation 1', 'workcenter_id': self.workcenter_1.id}),
                Command.create({'name': 'Operation 2', 'workcenter_id': self.workcenter_2.id}),
            ],
        })
        mo = self.env['mrp.production'].create({
            'product_id': final_product.id,
            'bom_id': bom.id,
            'product_qty': 1.0,
        })
        mo.action_confirm()
        mo.button_plan()
        self.assertTrue(mo.is_planned)
        planned_starts = mo.workorder_ids.sorted('sequence').mapped('date_start')

        bom.write({'bom_line_ids': [Command.update(bom.bom_line_ids.id, {'product_qty': 2})]})
        self.assertTrue(mo.is_outdated_bom)
        mo.action_update_bom()
        self.assertTrue(mo.is_planned)
        self.assertEqual(mo.workorder_ids.sorted('sequence').mapped('date_start'), planned_starts)

    def test_finished_move_line_production_id_link(self):
        """
        Verify that the computed finished_move_line_ids are explicitly
        linked back to the manufacturing order via the production_id field.
        """
        mo, _bom, _final, _comp1, _comp2 = self.generate_mo(
            qty_final=1,
            qty_base_1=1,
            qty_base_2=1
        )
        mo.qty_producing = 1.0
        self.assertEqual(mo.finished_move_line_ids.production_id, mo)

    def test_reset_to_draft_cancelled_mo(self):
        """The test assures resetting a canceled basic MO to draft resets its move_row_ids to draft
        properly and user is able to re-confirm and produce normally.
        """
        mo, __, __, p1, p2 = self.generate_mo(qty_final=1, qty_base_1=2, qty_base_2=3)

        mo.action_cancel()
        self.assertEqual(mo.state, 'cancel')
        self.assertTrue(all(m.state == 'cancel' for m in mo.move_raw_ids))

        mo.action_reset_to_draft()
        self.assertEqual(mo.state, 'draft')
        self.assertEqual(len(mo.move_raw_ids), 2)
        self.assertTrue(all(m.state == 'draft' for m in mo.move_raw_ids))
        self.assertFalse(mo.move_raw_ids.filtered(lambda m: m.state == 'cancel'))

        # Confirm and Produce with no errors
        self.env['stock.quant']._update_available_quantity(p1, self.stock_location, 10)
        self.env['stock.quant']._update_available_quantity(p2, self.stock_location, 10)
        mo.action_confirm()
        mo.action_assign()
        mo.button_mark_done()
        self.assertEqual(mo.state, 'done')
        self.assertTrue(all(m.state == 'done' for m in mo.move_raw_ids))

    def test_reset_to_progress_validated_mo(self):
        """A validated (done) MO is set back to 'in progress'. Its done moves are reset to assigned
        to match the pre-produce state.
        """
        Quant = self.env['stock.quant']
        mo, __, p_final, p1, p2 = self.generate_mo(qty_final=1, qty_base_1=2, qty_base_2=3)
        Quant._update_available_quantity(p1, self.stock_location, 10)
        Quant._update_available_quantity(p2, self.stock_location, 10)
        mo.action_assign()
        mo.button_mark_done()
        self.assertEqual(mo.state, 'done')

        # components consumed, finished product produced.
        self.assertEqual(Quant._get_available_quantity(p1, self.stock_location), 8)
        self.assertEqual(Quant._get_available_quantity(p2, self.stock_location), 7)
        self.assertEqual(Quant._get_available_quantity(p_final, self.stock_location), 1)

        mo.action_reset_to_progress()
        # done MOs are reopened to progress/to_close, depending on the workorders state if exist
        self.assertNotIn(mo.state, ('done', 'draft', 'cancel'))

        # components are returned to stock but re-reserved for the reset MO and the finished product
        # is removed from stock again.
        self.assertEqual(Quant._get_available_quantity(p1, self.stock_location), 8)
        self.assertEqual(Quant._get_available_quantity(p2, self.stock_location), 7)
        self.assertEqual(Quant._get_available_quantity(p_final, self.stock_location), 0)

        self.assertTrue(all(m.state == 'assigned' for m in mo.move_raw_ids))
        self.assertFalse(mo.move_raw_ids.filtered(lambda m: m.state == 'done'))

        # Produce again with no errors
        mo.button_mark_done()
        self.assertEqual(mo.state, 'done')
        self.assertEqual(Quant._get_available_quantity(p1, self.stock_location), 8)
        self.assertEqual(Quant._get_available_quantity(p2, self.stock_location), 7)
        self.assertEqual(Quant._get_available_quantity(p_final, self.stock_location), 1)

    def test_reset_to_progress_reuses_serial(self):
        """After setting a serial-tracked done MO back to progress, re-producing reuses the same
        serial number.
        """
        mo, __, p_final, p1, p2 = self.generate_mo(tracking_final='serial', qty_final=1, qty_base_1=1, qty_base_2=1)
        self.env['stock.quant']._update_available_quantity(p1, self.stock_location, 10)
        self.env['stock.quant']._update_available_quantity(p2, self.stock_location, 10)
        mo.action_assign()
        mo.action_generate_serial()
        sn = mo.lot_producing_ids
        self.assertTrue(sn)
        mo.button_mark_done()
        self.assertEqual(mo.state, 'done')

        mo.action_reset_to_progress()
        self.assertNotIn(mo.state, ('done', 'draft', 'cancel'))
        self.assertEqual(mo.lot_producing_ids, sn, "produced serial should remain attached after reset")

        # Produce again with no blocking, using the same generated lot_producing_ids
        mo.button_mark_done()
        self.assertEqual(mo.state, 'done')
        self.assertEqual(mo.lot_producing_ids, sn, "same serial reused, no new lot generated")
        self.assertEqual(
            self.env['stock.lot'].search_count([('product_id', '=', p_final.id)]), 1,
            "no additional serial should have been created"
        )

    def test_reset_to_progress_reuses_serial_partial(self):
        """After producing 2/3 and setting the done MO back to progress, re-producing reuses the
        same 2 serials on the generating wizard.
        """
        mo, __, __, p1, p2 = self.generate_mo(tracking_final='serial', qty_final=3, qty_base_1=1, qty_base_2=1)
        self.env['stock.quant']._update_available_quantity(p1, self.stock_location, 10)
        self.env['stock.quant']._update_available_quantity(p2, self.stock_location, 10)
        mo.action_assign()
        res = mo.action_generate_serial()
        wizard = Form.from_action(self.env, res)
        wizard.lot_name = 'sn#01'
        wizard.lot_quantity = 2
        res = wizard.save().action_generate_serial_numbers()
        wizard = Form.from_action(self.env, res)
        wizard.save().action_apply()
        sns = mo.lot_producing_ids
        self.assertEqual(sns.mapped('name'), ['sn#01', 'sn#02'])
        self.assertEqual(mo.qty_producing, 2)

        action = mo.button_mark_done()
        # close MO to confirm producing 2/3 with no backorders
        backorder = Form(self.env['mrp.production.backorder'].with_context(**action['context'])).save()
        Form.from_action(self.env, backorder.action_close_mo()).save().action_confirm()
        self.assertEqual(mo.state, 'done')
        self.assertEqual(mo.qty_produced, 2)

        mo.action_reset_to_progress()
        self.assertNotIn(mo.state, ('done', 'draft', 'cancel'))
        self.assertEqual(mo.lot_producing_ids, sns)
        finished = mo.move_finished_ids.filtered(lambda m: m.product_id == mo.product_id)
        self.assertTrue(all(m.state == 'assigned' for m in mo.move_raw_ids))
        self.assertEqual(finished.move_line_ids.lot_id, sns,
            "the reopened finished move keeps its two serials")

        # produce the whole MO (3/3): the wizard defaults to the first existing serial and the full
        # quantity, so it keeps the two already-generated serials and adds a third on its own.
        res = mo.action_generate_serial()
        wizard = Form.from_action(self.env, res)
        res = wizard.save().action_generate_serial_numbers()
        wizard = Form.from_action(self.env, res)
        wizard.save().action_apply()
        self.assertEqual(mo.lot_producing_ids.mapped('name'), ['sn#01', 'sn#02', 'sn#03'])
        self.assertLessEqual(sns, mo.lot_producing_ids, "the two original serials are kept")

        action = mo.button_mark_done()
        Form(self.env['mrp.consumption.warning'].with_context(**action['context'])).save().action_confirm()
        self.assertEqual(mo.state, 'done')
        self.assertEqual(mo.qty_produced, 3)
        self.assertEqual(len(mo.lot_producing_ids), 3)

    def test_reset_to_progress_change_serial(self):
        """Setting to progress a done MO then changing the serial produces a product with the new sn, not the old one."""
        mo, __, __, p1, __ = self.generate_mo(tracking_final='serial', qty_final=1, qty_base_1=1)
        self.env['stock.quant']._update_available_quantity(p1, self.stock_location, 1)
        mo.action_assign()
        mo.action_generate_serial()
        old_sn = mo.lot_producing_ids
        mo.button_mark_done()
        mo.action_reset_to_progress()
        mo.lot_producing_ids = [Command.clear()]
        mo.action_generate_serial()
        new_sn = mo.lot_producing_ids
        self.assertNotEqual(old_sn, new_sn)
        mo.button_mark_done()
        self.assertEqual(mo.move_finished_ids.move_line_ids.lot_id, new_sn)

    def test_nested_kit_component_consumed_in_parent_operation(self):
        """ Check that the components of a kit, including the ones of a kit
        nested in it, are consumed in the operation of the kit line. """
        product, kit, sub_kit, component, component_2 = self.env['product.product'].create([
            {'name': name, 'is_storable': True}
            for name in ('Product', 'Kit', 'Sub-kit', 'Component', 'Component 2')
        ])
        bom = self.env['mrp.bom'].create({
            'product_tmpl_id': product.product_tmpl_id.id,
            'operation_ids': [
                Command.create({'name': 'Operation 1', 'workcenter_id': self.workcenter_1.id}),
                Command.create({'name': 'Operation 2', 'workcenter_id': self.workcenter_1.id}),
            ],
        })
        bom.bom_line_ids = [Command.create({'product_id': kit.id, 'operation_id': bom.operation_ids[0].id})]
        self.env['mrp.bom'].create([{
            'product_tmpl_id': parent.product_tmpl_id.id,
            'type': 'phantom',
            'bom_line_ids': [Command.create({'product_id': child.id}) for child in children],
        } for parent, children in [(kit, sub_kit | component_2), (sub_kit, component)]])

        mo = self.env['mrp.production'].create({'bom_id': bom.id})
        mo.action_confirm()

        self.assertRecordValues(mo.move_raw_ids, [
            {'product_id': component.id, 'operation_id': bom.operation_ids[0].id, 'workorder_id': mo.workorder_ids[0].id},
            {'product_id': component_2.id, 'operation_id': bom.operation_ids[0].id, 'workorder_id': mo.workorder_ids[0].id},
        ])

    def test_finished_product_label_untracked_product_uses_barcode(self):
        """ Labels of a finished product that is not tracked must carry the
        product barcode (one label request for the whole produced quantity). """
        mo, _bom, product, _comp_1, _comp_2 = self.generate_mo(qty_final=3)
        product.sudo().barcode = 'FINISHED-123'
        self.assertFalse(product.tracking)
        mo.button_mark_done()
        self.assertEqual(mo.state, 'done')

        wizard = self.env['mrp.finished.product.label.layout'].create({
            'move_ids': mo.move_finished_ids.ids,
            'move_quantity': 'move',
            'print_format': '4x12',
            'with_price': False,
        })
        requests = wizard._get_label_requests()
        self.assertEqual(len(requests), 1)
        self.assertEqual(requests[0]['barcode_value'], 'FINISHED-123')
        self.assertEqual(requests[0]['secondary_text'], '3 Units')

    def test_reset_to_progress_packages(self):
        """Setting a done MO back to progress returns the component to its package, reserved,
        and takes the finished product out of its package. Producing again reverts both.
        """
        Quant = self.env['stock.quant']
        mo, __, p_final, p1, p2 = self.generate_mo(qty_final=1, qty_base_1=10, qty_base_2=1)
        comp_package = self.env['stock.package'].create({'name': 'Component Package'})
        Quant._update_available_quantity(p1, self.stock_location, 10, package_id=comp_package)
        Quant._update_available_quantity(p2, self.stock_location, 1)
        mo.action_assign()
        mo.move_finished_ids.move_line_ids.action_put_in_pack()
        final_package = mo.move_finished_ids.move_line_ids.result_package_id
        mo.button_mark_done()

        mo.action_reset_to_progress()
        self.assertRecordValues(Quant.search([('product_id', '=', p1.id), ('location_id', '=', self.stock_location.id)]), [
            {'product_id': p1.id, 'package_id': comp_package.id, 'quantity': 10.0, 'reserved_quantity': 10.0},
        ])

        mo.button_mark_done()
        self.assertRecordValues(Quant.search([('product_id', '=', p_final.id), ('location_id', '=', self.stock_location.id)]), [
            {'product_id': p_final.id, 'package_id': final_package.id, 'quantity': 1.0, 'reserved_quantity': 0.0},
        ])

    def test_mo_manual_deadline_kept_on_plan(self):
        """ The deadline set manually on a MO must not be reset to the deadline
        of its finished moves when the MO is rescheduled and planned again. """
        deadline = fields.Datetime.now() + timedelta(days=10)
        mo = self.env['mrp.production'].create({
            'bom_id': self.bom_3.id,
            'date_deadline': deadline - timedelta(days=5),
        })
        mo.action_confirm()
        mo.button_plan()
        with Form(mo) as mo_form:
            mo_form.date_deadline = deadline
            mo_form.date_start = fields.Datetime.now() + timedelta(days=2)
        mo.button_plan()
        self.assertEqual(mo.date_deadline, deadline)


class TestMrpOrderPostInstall(TestMrpCommon):
    _test_user_groups = (
        'product.group_product_manager',  # FIXME: use base.group_user
        'mrp.group_mrp_manager',
        'mrp.group_mrp_routings',  # view visibility (duration/workorder fields) granted to cls.env.user in Common
        'mrp.group_mrp_byproducts',  # view visibility (byproducts) granted to mrp users in Common
        'stock.group_stock_manager',  # setup: warehouse/route/rule/orderpoint/location/picking_type config in test bodies
        'uom.group_uom',  # view visibility (uom_id) granted to cls.env.user in Common
    )

    _test_user_name = 'Test Product Manager'

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.user_mrp_user.group_ids += cls.env.ref('stock.group_production_lot')

    @users('hilda')
    def test_basic_flow_with_minimal_access_rigths(self):
        """
        Test that an mrp user with minimal access rights can process and split an mo
        """
        self.bom_3.product_id.tracking = 'serial'
        mo = self.env['mrp.production'].create({
            'product_qty': 3.0,
            'bom_id': self.bom_3.id,
        })
        mo.action_confirm()
        split_wizard = Form.from_action(self.env, mo.action_split())
        split_wizard.max_batch_size = 20
        split_wizard.save().action_split()
        serials_wizard = Form.from_action(self.env, mo.action_generate_serial())
        serials_wizard.lot_name = 'sn#013'
        serials_wizard = Form.from_action(self.env, serials_wizard.save().action_generate_serial_numbers())
        serials_wizard.save().action_apply()
        self.assertRecordValues(mo.lot_producing_ids.sorted('name'), [
            {'name': f"sn#0{13 + i}"} for i in range(20)
        ])
        mo.button_mark_done()
        self.assertRecordValues(mo.production_group_id.production_ids.sorted('state'), [
            {'state': 'confirmed', 'product_qty': 16.0, 'qty_produced': 0.0},
            {'state': 'done', 'product_qty': 20.0, 'qty_produced': 20.0},
        ])

    def test_mark_done_with_picked_finished_move(self):
        """ Marking the finished move as picked before closing the MO must not cancel it. """
        mo, _bom, product_to_build, product_to_use_1, product_to_use_2 = self.generate_mo(qty_final=5)
        self.env['stock.quant']._update_available_quantity(product_to_use_1, mo.location_src_id, 20)
        self.env['stock.quant']._update_available_quantity(product_to_use_2, mo.location_src_id, 5)
        mo.action_assign()
        with Form(mo) as mo_form:
            mo_form.qty_producing = 5
        mo.move_finished_ids.picked = True
        mo.button_mark_done()

        self.assertEqual(mo.state, 'done')
        self.assertRecordValues(mo.move_finished_ids, [{'state': 'done', 'quantity': 5}])
        self.assertEqual(mo.qty_produced, 5)
        self.assertEqual(product_to_build.qty_available, 5)


class TestTourMrpOrder(HttpCase):
    def test_mrp_order_product_catalog(self):
        product = self.env['product.product'].create({
            'name': 'test1',
            'is_storable': True,
        })
        mo = self.env['mrp.production'].create({
            'product_id': product.id,
            'product_uom_qty': 1.0,
        })
        self.env['product.product'].create({
            'name': 'Component',
            'is_storable': True,
        })
        self.assertEqual(len(mo.move_raw_ids), 0)
        url = f'/odoo/action-mrp.mrp_production_action/{mo.id}'

        self.start_tour(url, 'test_mrp_production_product_catalog', login='admin')
        self.assertEqual(len(mo.move_raw_ids), 1)

    def test_mo_overview_no_byproducts(self):
        """ The MO Overview must render for a production with no byproducts,
        which is the default case since MoOverviewByproductsBlock is always
        instantiated regardless of whether the BoM has byproduct lines. """
        product = self.env['product.product'].create({
            'name': 'MO Overview Test Product',
            'is_storable': True,
        })
        mo = self.env['mrp.production'].create({
            'product_id': product.id,
            'product_uom_qty': 1.0,
        })
        mo.action_confirm()

        url = f'/odoo/action-mrp.mrp_production_action/{mo.id}'
        self.start_tour(url, 'mrp_mo_overview_no_byproducts_tour', login='admin')

    def test_manufacturing_and_byproduct_sm_to_sml_synchronization(self):
        """ Test the synchronization between stock moves and stock move lines within
            the detailed operation modal for manufacturings and by-products.
        """

        self.env['res.config.settings'].create({'group_stock_multi_locations': True}).execute()
        self.env['res.config.settings'].create({'group_mrp_byproducts': True}).execute()

        location = self.env.ref('stock.stock_location_stock')
        product = self.env['product.product']
        product_finish = product.create({
            'name': 'product1',
            'is_storable': True,
        })
        component = product.create({
            'name': 'product2',
            'is_storable': True,
        })
        by_product = product.create({
            'name': 'product2',
            'is_storable': True,
        })

        self.env['stock.quant']._update_available_quantity(component, location, 50)

        bom = self.env['mrp.bom'].create({
            'product_id': product_finish.id,
            'product_tmpl_id': product_finish.product_tmpl_id.id,
            'product_qty': 1,
            'type': 'normal',
            'bom_line_ids': [
                Command.create({'product_id': component.id, 'product_qty': 5}),
            ],
            'byproduct_ids': [
                Command.create({'product_id': by_product.id, 'product_qty': 2, 'uom_id': by_product.uom_id.id}),
            ],
        })

        mo_form = Form(self.env['mrp.production'])
        mo_form.product_id = product_finish
        mo_form.product_qty = 1
        mo_form.bom_id = bom
        mo = mo_form.save()

        action_id = self.env.ref('mrp.menu_mrp_production_action').action
        url = f'/odoo/action-{action_id.id}/{mo.id}'
        self.start_tour(url, "test_manufacturing_and_byproduct_sm_to_sml_synchronization", login="admin", timeout=100)
        self.assertEqual(mo.move_raw_ids.quantity, 7)
        self.assertEqual(mo.move_raw_ids.move_line_ids.quantity, 7)
        self.assertEqual(mo.move_byproduct_ids.quantity, 7)
        self.assertEqual(len(mo.move_byproduct_ids.move_line_ids), 1)

    def test_mrp_multi_step_draft_mo_creates_component_transfer(self):
        '''
        Ensure a transfer to pre-prod is created for components even when the MO
        is in draft.
        '''
        # Enable storage locations
        self.env['res.config.settings'].create({'group_stock_multi_locations': True}).execute()
        # Set WH manufacture to 2-step
        warehouse = self.env.ref('stock.warehouse0')
        warehouse.manufacture_steps = 'pbm'
        component, final_product = self.env['product.product'].create([{
            'name': name,
            'is_storable': True,
        } for name in ['Wooden Leg', 'Table']])
        mo = self.env['mrp.production'].create({
            'product_id': final_product.id,
            'product_uom_qty': 1.0,
            'warehouse_id': warehouse.id,
        })
        self.assertEqual(len(mo.move_raw_ids), 0)
        self.assertEqual(mo.state, 'draft')

        self.authenticate('admin', 'admin')
        self.opener.post(
            url=self.base_url() + '/product/catalog/update_order_line_info',
            json={
                "params": {
                    'res_model': 'mrp.production',
                    'order_id': mo.id,
                    'product_id': component.id,
                    'quantity': 2,
                    'child_field': 'move_raw_ids',
                    'uom_id': component.uom_id.id,
                },
            },
        )
        self.assertEqual(len(mo.move_raw_ids), 1)

        mo.action_confirm()
        component_transfer = self.env['stock.move'].search([
            ('product_id', '=', component.id),
            ('location_dest_id', '=', warehouse.pbm_loc_id.id)
        ])
        self.assertEqual(component_transfer.product_uom_qty, 2)
