# Part of Odoo. See LICENSE file for full copyright and licensing details.
from datetime import datetime, timedelta
from freezegun import freeze_time

from odoo import Command
from odoo.addons.mrp.tests.common import TestMrpCommon
from odoo.tests import Form


class TestWorkorder(TestMrpCommon):
    _test_user_groups = (
        'product.group_product_manager',  # FIXME: use base.group_user
        'mrp.group_mrp_manager',
        'mrp.group_mrp_routings',  # view visibility (duration/workorder fields) granted to cls.env.user in Common
        'mrp.group_mrp_byproducts',  # view visibility (byproducts) granted to mrp users in Common
        'stock.group_stock_manager',  # setup: warehouse/route/rule/orderpoint/location/picking_type config in test bodies
        'uom.group_uom',  # view visibility (uom_id) granted to cls.env.user in Common
    )

    _test_user_name = 'Test Product Manager'

    def test_workorder_move_start_preserves_duration(self):
        """Moving only the start date of a planned work order (e.g. through the
        gantt edit dialog) must keep its expected duration and shift the end date,
        rather than recomputing - and drifting - the duration from the new dates.

        Changing the start date triggers _onchange_date_start, which recomputes the
        end date from start + duration. That cascades into _onchange_date_finished,
        which used to recompute the duration from the dates. plan_hours and
        get_work_duration_data are not exact inverses when the stored (UTC) dates do
        not line up with the calendar working hours, so the duration drifted (e.g.
        180 -> 270 minutes). A non-UTC timezone is required to expose the drift: at
        UTC the round trip is exact and the bug does not reproduce.
        """
        self.env.company.sudo().tz = 'Europe/Brussels'  # UTC+2
        # Continuous 8:00-16:00 calendar with no overhead.
        calendar = self.env['resource.calendar'].sudo().create({
            'name': 'Continuous 8-16',
            'attendance_ids': [Command.create({
                'dayofweek': str(day), 'hour_from': 8.0, 'hour_to': 16.0,
            }) for day in range(5)],
        })
        self.workcenter_1.write({
            'time_efficiency': 100, 'time_start': 0, 'time_stop': 0,
            'resource_calendar_id': calendar.id,
            'tz': 'Europe/Brussels',
        })
        self.workcenter_1.capacity_ids.write({'time_start': 0, 'time_stop': 0})
        mo = self.env['mrp.production'].create({
            'product_id': self.bom_2.product_id.id,
            'bom_id': self.bom_2.id,
            'product_qty': 1,
        })
        mo.action_confirm()
        wo = mo.workorder_ids[0]
        wo.duration_expected = 180.0
        wo.with_context(bypass_duration_calculation=True).write({
            'date_start': datetime(2025, 6, 2, 8, 0, 0),  # 10:00 local
            'date_finished': datetime(2025, 6, 2, 11, 0, 0),  # 13:00 local
        })
        # Move the start to a time that is not on the opening hour through the form.
        with Form(wo) as wo_form:
            wo_form.date_start = datetime(2025, 6, 2, 11, 30, 0)  # 13:30 local
        self.assertEqual(wo.duration_expected, 180.0,
                         "Moving the start date should not change the work order duration")
        self.assertEqual(wo.date_finished, datetime(2025, 6, 3, 6, 30, 0),  # 8:30 local
                         "End date should follow the start date for the same duration")

    def test_workorder_operation_assignment(self):
        """Test that moves aren't automatically assigned to the last workorder
        when the quantity to produce (`product_qty`) is changed.
        """
        mo_form = Form(self.env['mrp.production'])
        mo_form.bom_id = self.bom_2
        mo = mo_form.save()
        mo.action_confirm()
        wiz = self.env['change.production.qty'].create({
            'mo_id': mo.id,
            'product_qty': 5
        })
        wiz.change_prod_qty()
        self.assertFalse(mo.workorder_ids[-1].move_raw_ids)

    def test_workorder_in_progress_expected_duration(self):
        """Test that in progress workorder duration are correctly adapted according to the
        quantity to produce (`product_qty`).
        """
        mo_form = Form(self.env['mrp.production'])
        mo_form.bom_id = self.bom_4
        mo = mo_form.save()
        mo.action_confirm()
        wo = mo.workorder_ids[0]
        initial_duration = wo.duration_expected
        wo.button_start()
        wiz = self.env['change.production.qty'].create({
            'mo_id': mo.id,
            'product_qty': 2
        })
        wiz.change_prod_qty()
        self.assertEqual(wo.duration_expected, wiz.product_qty * initial_duration)

    def test_planning_respects_operation_dependencies(self):
        """ Test that each workorder must start after all its blockers when button_plan is called.
            opA
            ├── opB  (leaf)
            └── opC
                └── opD  (leaf)
        """
        bom = self.env['mrp.bom'].create({
            'product_tmpl_id': self.product_6.product_tmpl_id.id,
            'uom_id': self.product_6.uom_id.id,
            'product_qty': 1.0,
            'allow_operation_dependencies': True,
            'operation_ids': [
                Command.create({'name': 'opA', 'workcenter_id': self.workcenter_2.id, 'time_cycle': 60, 'sequence': 1}),
                Command.create({'name': 'opB', 'workcenter_id': self.workcenter_2.id, 'time_cycle': 60, 'sequence': 2}),
                Command.create({'name': 'opC', 'workcenter_id': self.workcenter_2.id, 'time_cycle': 60, 'sequence': 3}),
                Command.create({'name': 'opD', 'workcenter_id': self.workcenter_2.id, 'time_cycle': 60, 'sequence': 4}),
            ],
            'bom_line_ids': [Command.create({'product_id': self.product_1.id, 'product_qty': 1})],
        })
        opA, opB, opC, opD = bom.operation_ids.sorted('sequence')
        opB.blocked_by_operation_ids = [Command.link(opA.id)]
        opC.blocked_by_operation_ids = [Command.link(opA.id)]
        opD.blocked_by_operation_ids = [Command.link(opC.id)]

        mo = self.env['mrp.production'].create({
            'bom_id': bom.id,
        })
        mo.action_confirm()
        mo.button_plan()

        # Ensure workorders are scheduled respecting dependencies by checking
        # the order of workorders when sorted by `date_start`.
        wo_sorted = mo.workorder_ids.sorted('date_start')
        self.assertRecordValues(
            wo_sorted,
            [
                {'operation_id': opA.id},
                {'operation_id': opB.id},
                {'operation_id': opC.id},
                {'operation_id': opD.id},
            ],
            field_names=['operation_id'],
        )

    def test_start_workorder_keeps_mo_planned(self):
        """Starting a work order on a planned MO with several work orders must not
        unplan the MO.
        """
        mo = self.env['mrp.production'].create({'bom_id': self.bom_3.id})
        mo.action_confirm()
        mo.button_plan()
        self.assertTrue(mo.is_planned)

        mo.workorder_ids.sorted('date_start')[0].button_start()
        self.assertTrue(mo.is_planned, "Starting a work order must not unplan the MO")

    def test_duplicate_mo_workorder_name_not_suffixed(self):
        """
        Duplicating a manufacturing order should keep its workorders' names
        as-is: the generic "(copy)" suffix applied by default to 'name'
        fields on copy should not apply to workorders.
        """
        self.bom_1.write({
            'operation_ids': [
                Command.create({'name': 'Cutting Machine', 'workcenter_id': self.workcenter_1.id, 'sequence': 1}),
                Command.create({'name': 'Weld Machine', 'workcenter_id': self.workcenter_1.id, 'sequence': 2}),
            ],
        })
        mo_form = Form(self.env['mrp.production'])
        mo_form.bom_id = self.bom_1
        mo_form.product_qty = 10
        mo = mo_form.save()
        mo.action_confirm()
        original_names = mo.workorder_ids.mapped('name')
        self.assertEqual(original_names, ['Cutting Machine', 'Weld Machine'])

        mo_copy = mo.copy()
        self.assertEqual(mo_copy.workorder_ids.mapped('name'), original_names)

    def test_sequence_after_replanning(self):
        bom = self.env['mrp.bom'].create({
            'product_tmpl_id': self.product_6.product_tmpl_id.id,
            'uom_id': self.product_6.uom_id.id,
            'product_qty': 1.0,
            'allow_operation_dependencies': True,
            'operation_ids': [
                Command.create({'name': 'WO1', 'workcenter_id': self.workcenter_1.id, 'time_cycle': 60, 'sequence': 1}),
                Command.create({'name': 'WO2', 'workcenter_id': self.workcenter_1.id, 'time_cycle': 60, 'sequence': 2}),
                Command.create({'name': 'WO3', 'workcenter_id': self.workcenter_1.id, 'time_cycle': 60, 'sequence': 3}),
            ],
            'bom_line_ids': [Command.create({'product_id': self.product_1.id, 'product_qty': 1})],
        })

        mo = self.env['mrp.production'].create({
            'bom_id': bom.id,
        })
        mo.action_confirm()

        wo1, wo2, wo3 = mo.workorder_ids.sorted('sequence')
        wo2.blocked_by_workorder_ids = [Command.link(wo1.id)]
        wo3.blocked_by_workorder_ids = [Command.link(wo2.id)]

        mo.button_plan()
        self.assertTrue(wo1.date_start < wo2.date_start < wo3.date_start)

        # resequence work orders (imitate kanban reordering)
        swapped_wos = wo3 + wo2
        swapped_wos.web_resequence({'sequence': {}})

        # verify sequence and try to plan and unplan again
        self.assertTrue(wo1.sequence < wo2.sequence < wo3.sequence)
        mo.button_unplan()
        mo.button_plan()

    def test_update_workorder_qty_produced_on_plan_mo(self):
        """Saving a planned MO after updating a work order's produced quantity should not raise a UserError.
        """
        mo = self.env['mrp.production'].create({'bom_id': self.bom_4.id})
        mo.action_confirm()
        mo.button_plan()

        with Form(mo) as mo_form:
            with mo_form.workorder_ids.edit(0) as wo_form:
                wo_form.qty_produced = 1

    @freeze_time('2024-09-03 15:00:00')
    def test_planning_updates_mo_dates_with_operation_dependencies(self):
        """ Test that after planning, the MO's own `date_start`/`date_finished` reflect the
        earliest/latest workorder dates, even when the BOM operation sequence does not match
        the actual (dependency-driven) chronological order.
            - opA (BOM sequence 1) is blocked by opB (sequence 2), so opB actually starts
            and finishes first even though it has a higher BOM sequence.
            - opD is blocked by opB and opC where opB finished after opC, so opD starts at opB finished date
            even if opC is the last `blocked_by_operation_ids` for opD
        """
        bom = self.env['mrp.bom'].create({
            'product_tmpl_id': self.product_6.product_tmpl_id.id,
            'uom_id': self.product_6.uom_id.id,
            'product_qty': 1.0,
            'allow_operation_dependencies': True,
            'operation_ids': [
                Command.create({'name': 'opA', 'workcenter_id': self.workcenter_2.id, 'time_cycle_manual': 60, 'sequence': 1}),
                Command.create({'name': 'opB', 'workcenter_id': self.workcenter_2.id, 'time_cycle_manual': 60, 'sequence': 2}),
                Command.create({'name': 'opC', 'workcenter_id': self.workcenter_3.id, 'time_cycle_manual': 1, 'sequence': 3}),
                Command.create({'name': 'opD', 'workcenter_id': self.workcenter_3.id, 'time_cycle_manual': 10, 'sequence': 4}),
            ],
            'bom_line_ids': [Command.create({'product_id': self.product_1.id, 'product_qty': 1})],
        })
        opA, opB, opC, opD = bom.operation_ids.sorted('sequence')
        opA.blocked_by_operation_ids = [Command.link(opB.id)]
        opD.blocked_by_operation_ids = [Command.link(opB.id), Command.link(opC.id)]

        mo = self.env['mrp.production'].create({
            'bom_id': bom.id,
        })
        mo.action_confirm()
        mo.button_plan()

        woA = mo.workorder_ids.filtered(lambda w: w.operation_id == opA)
        woB = mo.workorder_ids.filtered(lambda w: w.operation_id == opB)
        woC = mo.workorder_ids.filtered(lambda w: w.operation_id == opC)
        woD = mo.workorder_ids.filtered(lambda w: w.operation_id == opD)
        self.assertLess(woB.date_start, woA.date_start)
        self.assertEqual(mo.date_start, datetime(2024, 9, 3, 15, 0, 0))
        self.assertEqual(woA.date_start, datetime(2024, 9, 3, 16, 0, 0))
        self.assertEqual(mo.date_finished, datetime(2024, 9, 3, 17, 0, 0))
        self.assertEqual(woD.date_start, datetime(2024, 9, 3, 16, 0, 0))

        # opC is unblocked: move it before everything else, then check the MO follows it.
        new_start = mo.date_start - timedelta(days=1)
        woC.with_context(bypass_duration_calculation=True).write({
            'date_start': new_start,
            'date_finished': new_start + timedelta(hours=1),
        })
        self.assertEqual(mo.date_start, datetime(2024, 9, 2, 15, 0, 0))

        # Move opC back to a date that is not extreme anymore: the MO should follow opB again.
        new_start = woB.date_start + timedelta(hours=1)
        woC.with_context(bypass_duration_calculation=True).write({
            'date_start': new_start,
            'date_finished': new_start + timedelta(hours=1),
        })
        self.assertEqual(mo.date_start, datetime(2024, 9, 3, 15, 0, 0))

        # move opC to finish after everything else, then check the MO follows it.
        new_finished = mo.date_finished + timedelta(days=1)
        woC.with_context(bypass_duration_calculation=True).write({
            'date_start': new_finished - timedelta(hours=1),
            'date_finished': new_finished,
        })
        self.assertEqual(mo.date_finished, datetime(2024, 9, 4, 17, 0, 0))

        # Move opC back to a date that is not extreme anymore: the MO should follow opA again.
        new_finished = woA.date_finished - timedelta(hours=1)
        woC.with_context(bypass_duration_calculation=True).write({
            'date_start': new_finished - timedelta(hours=1),
            'date_finished': new_finished,
        })
        self.assertEqual(mo.date_finished, datetime(2024, 9, 3, 17, 0, 0))

    @freeze_time('2024-09-03 15:00:00')
    def test_rescheduling_every_operation_at_once_moves_the_order(self):
        """ Check that rescheduling every operation of a manufacturing order in one go
        keeps the order's own planned window aligned on those operations. """
        bom = self.env['mrp.bom'].create({
            'product_tmpl_id': self.product_6.product_tmpl_id.id,
            'uom_id': self.product_6.uom_id.id,
            'product_qty': 1.0,
            'operation_ids': [
                Command.create({'name': 'opA', 'workcenter_id': self.workcenter_2.id, 'time_cycle_manual': 60, 'sequence': 1}),
                Command.create({'name': 'opB', 'workcenter_id': self.workcenter_2.id, 'time_cycle_manual': 60, 'sequence': 2}),
            ],
            'bom_line_ids': [Command.create({'product_id': self.product_1.id, 'product_qty': 1})],
        })
        mo = self.env['mrp.production'].create({'bom_id': bom.id})
        mo.action_confirm()
        mo.button_plan()
        workorders = mo.workorder_ids
        self.assertEqual(mo.date_start, datetime(2024, 9, 3, 15, 0, 0))
        self.assertEqual(mo.date_finished, datetime(2024, 9, 3, 17, 0, 0))

        # Reschedule both operations to two days from now
        in_two_days = datetime(2024, 9, 5, 15, 0, 0)
        workorders.with_context(bypass_duration_calculation=True).write({
            'date_start': in_two_days,
            'date_finished': in_two_days + timedelta(hours=1),
        })
        self.assertEqual(mo.date_start, datetime(2024, 9, 5, 15, 0, 0))
        self.assertEqual(mo.date_finished, datetime(2024, 9, 5, 16, 0, 0))

        tomorrow = datetime(2024, 9, 4, 15, 0, 0)
        workorders.with_context(bypass_duration_calculation=True).write({
            'date_start': tomorrow,
            'date_finished': tomorrow + timedelta(hours=1),
        })
        self.assertEqual(mo.date_start, datetime(2024, 9, 4, 15, 0, 0))
        self.assertEqual(mo.date_finished, datetime(2024, 9, 4, 16, 0, 0))

    def test_plan_draft_mo_does_not_block_workorders(self):
        """ Planning a manufacturing order that is still in draft (not yet confirmed)
        should not mark any of its workorders as "blocked": nothing can be reserved or
        worked on before confirmation, so the usual "blocked until the previous
        workorder is done" gating is meaningless at that point and should only kick in
        once the MO is confirmed.
        """
        bom = self.env['mrp.bom'].create({
            'product_tmpl_id': self.product_6.product_tmpl_id.id,
            'uom_id': self.product_6.uom_id.id,
            'product_qty': 1.0,
            'operation_ids': [
                Command.create({'name': 'op1', 'workcenter_id': self.workcenter_2.id, 'time_cycle': 60, 'sequence': 1}),
                Command.create({'name': 'op2', 'workcenter_id': self.workcenter_2.id, 'time_cycle': 60, 'sequence': 2}),
                Command.create({'name': 'op3', 'workcenter_id': self.workcenter_2.id, 'time_cycle': 60, 'sequence': 3}),
            ],
            'bom_line_ids': [Command.create({'product_id': self.product_1.id, 'product_qty': 1})],
        })
        mo = self.env['mrp.production'].create({'bom_id': bom.id})
        self.assertEqual(mo.state, 'draft')

        mo.button_plan()
        self.assertTrue(mo.is_planned)
        self.assertFalse(
            any(wo.state == 'blocked' for wo in mo.workorder_ids),
            "No workorder should be blocked while the manufacturing order is still in draft state",
        )

        mo.action_confirm()
        wo1, wo2, wo3 = mo.workorder_ids.sorted('id')
        self.assertEqual(wo1.state, 'ready')
        self.assertEqual(wo3.state, 'blocked')
        self.assertEqual(wo2.state, 'blocked')
