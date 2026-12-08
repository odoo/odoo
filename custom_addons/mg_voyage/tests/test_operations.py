from odoo import Command
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import TransactionCase, new_test_user, tagged


@tagged('post_install', '-at_install')
class TestSP05Operations(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        typ = cls.env['mg.vessel.type'].create({'name': 'Controlled voyage type', 'minimum_crew': 0,
            'block_critical_maintenance': False})
        vessel = cls.env['mg.vessel'].create({'name': 'Controlled voyage vessel', 'code': 'SP05-CTRL',
            'vessel_type_id': typ.id, 'operational_state': 'available', 'dwt': 100})
        origin = cls.env['mg.location'].create({'name': 'Control origin', 'code': 'SP05-C-O',
            'country_id': cls.env.ref('base.my').id})
        dest = cls.env['mg.location'].create({'name': 'Control destination', 'code': 'SP05-C-D',
            'country_id': cls.env.ref('base.tr').id})
        cls.voyage = cls.env['mg.voyage'].create({'vessel_id': vessel.id, 'origin_id': origin.id,
            'destination_id': dest.id, 'planned_start': '2026-12-10 00:00:00',
            'planned_end': '2026-12-15 00:00:00', 'operation_control_enabled': True, 'voyage_type': 'ballast'})
        cls.leg = cls.env['mg.voyage.leg'].create({'voyage_id': cls.voyage.id,
            'origin_id': origin.id, 'destination_id': dest.id,
            'planned_start': cls.voyage.planned_start, 'planned_end': cls.voyage.planned_end})
        group = cls.env.ref('mg_logistics_core.group_logistics_user')
        cls.approver = cls.env['res.users'].create({'name': 'Control approver', 'login': 'sp05_control_approver',
            'company_id': cls.env.company.id, 'company_ids': [Command.set(cls.env.company.ids)],
            'group_ids': [Command.set([group.id])]})
        cls.env['mg.approval.policy'].create({'name': 'Controlled voyage policy',
            'model_id': cls.env['ir.model']._get_id('mg.voyage'), 'minimum_amount': 0,
            'approver_ids': [Command.set(cls.approver.ids)]})

    def _start(self):
        self.voyage.action_submit()
        self.voyage.with_user(self.approver).action_approve()
        self.voyage.action_ready()
        self.voyage.action_start()

    def test_ballast_lifecycle_leg_and_completion(self):
        self.assertFalse(self.voyage._readiness_errors())
        self._start()
        self.assertEqual(self.voyage.state, 'in_progress')
        with self.assertRaises(UserError), self.cr.savepoint():
            self.voyage.action_complete()
        self.leg.action_start_leg()
        self.assertEqual(self.leg.leg_state, 'in_progress')
        with self.assertRaises(UserError), self.cr.savepoint():
            self.leg.action_start_leg()
        self.leg.action_complete_leg()
        self.assertEqual(self.leg.leg_state, 'completed')
        self.assertLessEqual(self.leg.actual_departure, self.leg.actual_arrival)
        self.assertTrue(self.voyage._approval_is_valid())
        self.voyage.action_complete()
        self.assertEqual(self.voyage.state, 'completed')
        self.assertIn('complete', self.voyage.operation_record_ids.mapped('record_type'))
        self.voyage.action_financial_review()
        self.assertIn('financial_review', self.voyage.operation_record_ids.mapped('record_type'))

    def test_forecast_is_immutable_and_does_not_change_plan(self):
        self._start()
        end = self.voyage.planned_end
        evidence = self.env['mg.voyage.operation.record'].create({
            'voyage_id': self.voyage.id, 'record_type': 'forecast', 'note': 'Revised timing',
            'leg_id': self.leg.id, 'forecast_start': '2026-12-11 00:00:00',
            'forecast_end': '2026-12-14 00:00:00'})
        self.assertEqual(evidence.actor_id, self.env.user)
        self.assertEqual(self.voyage.planned_end, end)
        self.assertTrue(self.voyage._approval_is_valid())
        with self.assertRaises(AccessError), self.cr.savepoint():
            evidence.write({'note': 'Changed'})
        with self.assertRaises(AccessError), self.cr.savepoint():
            evidence.unlink()

    def test_forged_server_evidence_and_clock_rejected(self):
        for kind in ('readiness', 'leg_start', 'close'):
            with self.assertRaises(AccessError), self.cr.savepoint():
                self.env['mg.voyage.operation.record'].create({
                    'voyage_id': self.voyage.id, 'record_type': kind, 'note': 'Forged'})
        with self.assertRaises(AccessError), self.cr.savepoint():
            self.voyage.write({'operation_revision': 999})
        with self.assertRaises(AccessError), self.cr.savepoint():
            self.leg.write({'actual_arrival': '2026-12-12 00:00:00'})

    def test_readiness_failure_can_be_recorded_without_approval_bypass(self):
        self.voyage.write({'voyage_type': 'commercial'})
        self.voyage.action_submit()
        self.voyage.with_user(self.approver).action_approve()
        self.voyage.action_check_readiness_evidence()
        self.assertFalse(self.voyage.operation_record_ids[0].passed)
        self.assertEqual(self.voyage.state, 'approved')
        with self.assertRaises(UserError), self.cr.savepoint():
            self.voyage.action_ready()

    def test_invalid_forecast_is_rejected(self):
        self._start()
        with self.assertRaises(ValidationError), self.cr.savepoint():
            self.env['mg.voyage.operation.record'].create({'voyage_id': self.voyage.id,
                'record_type': 'forecast', 'note': 'Invalid timing',
                'forecast_start': '2026-12-14 00:00:00', 'forecast_end': '2026-12-12 00:00:00'})


    def test_budget_snapshot_retains_analytic_dimension(self):
        account = self.env['account.analytic.account'].create({
            'name': 'SP05 voyage budget', 'plan_id': self.env['account.analytic.plan'].create({
                'name': 'SP05 voyage budget plan'}).id, 'company_id': self.env.company.id})
        self.voyage.write({'analytic_account_id': account.id})
        values = {'voyage_id': self.voyage.id, 'record_type': 'budget', 'note': 'Planning version',
                  'budget_revenue': 1200, 'budget_cost': 800}
        operator = new_test_user(self.env, login='sp05_budget_operator',
            groups='mg_logistics_core.group_logistics_user')
        with self.assertRaises(AccessError), self.cr.savepoint():
            self.env['mg.voyage.operation.record'].with_user(operator).create(dict(values))
        self.env.user.group_ids += self.env.ref('mg_logistics_core.group_logistics_manager')
        record = self.env['mg.voyage.operation.record'].create(dict(values))
        self.assertEqual(record.analytic_account_id, account)
        self.assertEqual(record.currency_id, self.voyage.currency_id)
        self.assertEqual(record.budget_revenue, 1200)
        self.assertEqual(record.budget_cost, 800)

    def test_close_and_reopen_keep_history(self):
        self._start()
        self.leg.action_start_leg()
        self.leg.action_complete_leg()
        self.voyage.action_complete()
        self.voyage.action_financial_review()
        self.voyage.write({'financial_review_note': 'Administrative review', 'close_note': 'Operational file complete'})
        self.env.user.group_ids += self.env.ref('mg_logistics_core.group_logistics_manager')
        if 'mg_voyage_id' in self.env['account.move']._fields:
            # Legacy mixed installation imposes native posted P&L evidence.
            # The accounting addon exercises successful close/reopen with real GL.
            self.env.user.group_ids += self.env.ref('account.group_account_readonly')
            with self.assertRaisesRegex(UserError, 'posted income or expense'), self.cr.savepoint():
                self.voyage.action_close()
            self.assertEqual(self.voyage.state, 'financial_review')
            self.assertNotIn('close', self.voyage.operation_record_ids.mapped('record_type'))
            return
        self.voyage.action_close()
        self.assertEqual(self.voyage.state, 'closed')
        closed = self.voyage.operation_record_ids.filtered(lambda r: r.record_type == 'close')
        self.assertEqual(len(closed), 1)
        self.assertEqual(closed.actor_id, self.env.user)
        self.voyage.write({'reopen_reason': 'Follow-up review'})
        self.voyage.action_reopen()
        self.assertEqual(self.voyage.state, 'financial_review')
        # A previously-read One2many need not be re-sorted after the append.
        records = self.env['mg.voyage.operation.record'].search([
            ('voyage_id', '=', self.voyage.id),
        ])
        reopened = records.filtered(lambda record: record.record_type == 'reopen')
        self.assertEqual(len(reopened), 1)
        self.assertEqual(records[:1], reopened)
        self.assertGreater(reopened.revision, closed.revision)
        self.assertEqual(reopened.actor_id, self.env.user)
        self.assertEqual(reopened.note, 'Follow-up review')
        self.assertEqual(records.filtered(lambda record: record.record_type == 'close'), closed)

    def test_port_clock_evidence_and_completion_gate(self):
        call = self.env['mg.voyage.port.call'].create({
            'voyage_id': self.voyage.id, 'port_id': self.voyage.destination_id.id,
            'planned_arrival': '2026-12-14 00:00:00', 'planned_departure': '2026-12-15 00:00:00'})
        self._start()
        self.leg.action_start_leg()
        self.leg.action_complete_leg()
        with self.assertRaises(UserError), self.cr.savepoint():
            self.voyage.action_complete()
        call.action_arrive()
        call.action_depart()
        records = self.voyage.operation_record_ids.filtered(lambda r: r.port_call_id == call)
        self.assertEqual(set(records.mapped('record_type')), {'port_arrive', 'port_depart'})
        self.voyage.action_complete()
        self.assertEqual(self.voyage.state, 'completed')
