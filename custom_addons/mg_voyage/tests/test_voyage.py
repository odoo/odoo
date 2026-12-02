from odoo import Command
from odoo.tests.common import TransactionCase, tagged
from odoo.exceptions import AccessError, UserError, ValidationError


@tagged('post_install', '-at_install')
class TestVoyage(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.vessel_type = cls.env['mg.vessel.type'].create({'name': 'Test cargo', 'block_critical_maintenance': False})
        cls.vessel = cls.env['mg.vessel'].create({'name': 'Marine test', 'code': 'VOY-TEST',
            'vessel_type_id': cls.vessel_type.id, 'operational_state': 'available', 'dwt': 100})
        cls.origin = cls.env['mg.location'].create({'name': 'Origin', 'code': 'VOY-ORIG', 'country_id': cls.env.ref('base.my').id})
        cls.destination = cls.env['mg.location'].create({'name': 'Destination', 'code': 'VOY-DEST', 'country_id': cls.env.ref('base.tr').id})
        group = cls.env.ref('mg_logistics_core.group_logistics_user')
        cls.approver = cls.env['res.users'].create({'name': 'Voyage Approver', 'login': 'mg_voyage_test_approver',
            'company_id': cls.env.company.id, 'company_ids': [Command.set(cls.env.company.ids)],
            'group_ids': [Command.set([group.id])]})
        cls.env['mg.approval.policy'].create({'name': 'Explicit test voyage policy',
            'model_id': cls.env['ir.model']._get_id('mg.voyage'), 'minimum_amount': 0,
            'approver_ids': [Command.set(cls.approver.ids)]})

    def _voyage(self, **vals):
        values = {'vessel_id': self.vessel.id, 'origin_id': self.origin.id,
            'destination_id': self.destination.id, 'planned_start': '2026-12-10 12:00:00',
            'planned_end': '2026-12-15 12:00:00'}
        values.update(vals)
        return self.env['mg.voyage'].create(values)

    def test_overlap_rejected_on_reservation(self):
        voyage = self._voyage()
        voyage.action_plan()
        second = self._voyage()
        with self.assertRaises(ValidationError), self.cr.savepoint():
            second.action_plan()
        self.assertEqual(second.state, 'draft')
        adjacent = self._voyage(planned_start='2026-12-15 12:00:00', planned_end='2026-12-20 12:00:00')
        adjacent.action_plan()
        self.assertEqual(adjacent.state, 'planned')

    def test_direct_workflow_write_blocked(self):
        voyage = self._voyage()
        with self.assertRaises(AccessError):
            voyage.write({'state': 'approved'})
        with self.assertRaises(UserError):
            voyage.action_start()

    def test_context_defaults_do_not_forge_execution(self):
        voyage = self.env['mg.voyage'].with_context(default_actual_start='2020-01-01 00:00:00',
            default_financial_reviewer_id=self.env.uid).create({
                'vessel_id': self.vessel.id, 'origin_id': self.origin.id,
                'destination_id': self.destination.id, 'planned_start': '2026-12-10 00:00:00',
                'planned_end': '2026-12-11 00:00:00'})
        self.assertFalse(voyage.actual_start)
        self.assertFalse(voyage.financial_reviewer_id)

    def test_approved_voyage_requires_cargo_and_legs(self):
        voyage = self._voyage()
        voyage.action_plan()
        voyage.action_submit()
        voyage.with_user(self.approver).action_approve()
        self.assertEqual(voyage.state, 'approved')
        with self.assertRaises(UserError):
            voyage.action_ready()
        voyage.action_replan()
        self.assertFalse(voyage.approval_valid)
        self.assertEqual(voyage.state, 'draft')

    def test_approved_cargo_configuration_frozen(self):
        voyage = self._voyage()
        voyage.action_submit()
        voyage.with_user(self.approver).action_approve()
        with self.assertRaises(UserError):
            self.env['mg.voyage.leg'].with_context(default_voyage_id=voyage.id).create({'origin_id': self.origin.id,
                'destination_id': self.destination.id, 'planned_start': voyage.planned_start,
                'planned_end': voyage.planned_end})
        with self.assertRaises(UserError):
            self.env['mg.voyage.leg'].create({'voyage_id': voyage.id, 'origin_id': self.origin.id,
                'destination_id': self.destination.id, 'planned_start': voyage.planned_start,
                'planned_end': voyage.planned_end})
