from datetime import timedelta

from odoo import Command, fields
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import TransactionCase, tagged, new_test_user


@tagged('post_install', '-at_install')
class TestMaritimeDashboard(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env['res.company'].create({'name': 'MMS Dashboard Fixture Company'})
        cls.operator = new_test_user(cls.env, login='mms_dashboard_operator',
            groups='mg_logistics_core.group_logistics_user', company_id=cls.company.id,
            company_ids=[Command.set(cls.company.ids)])
        cls.other = cls.env['res.company'].create({'name': 'Dashboard Isolated Company'})
        cls.multi = new_test_user(cls.env, login='mms_dashboard_multi',
            groups='mg_logistics_core.group_logistics_user', company_id=cls.company.id,
            company_ids=[Command.set((cls.company | cls.other).ids)])
        cls.today = fields.Date.today()
        cls.vessel_type = cls.env['mg.vessel.type'].create({'name': 'Dashboard Test Type',
            'company_id': cls.company.id, 'block_critical_maintenance': False})
        cls.other_type = cls.env['mg.vessel.type'].with_company(cls.other).create({
            'name': 'Dashboard Other Type', 'company_id': cls.other.id,
            'block_critical_maintenance': False})
        cls.vessel = cls.env['mg.vessel'].create({'name': 'Dashboard Visible Vessel', 'code': 'MMS-DASH-A',
            'company_id': cls.company.id, 'vessel_type_id': cls.vessel_type.id, 'operational_state': 'available'})
        cls.hidden_vessel = cls.env['mg.vessel'].with_company(cls.other).create({
            'name': 'Dashboard Hidden Vessel', 'code': 'MMS-DASH-B', 'company_id': cls.other.id,
            'vessel_type_id': cls.other_type.id, 'operational_state': 'available'})
        cls.cert_type = cls.env['mg.marine.certificate.type'].create({'name': 'Dashboard Test Certificate',
            'code': 'MMS-DASH-CERT', 'company_id': cls.company.id})
        cls.env['mg.vessel.certificate'].create([
            {'vessel_id': cls.vessel.id, 'certificate_type_id': cls.cert_type.id, 'reference': 'MMS-DUE',
             'valid_from': cls.today - timedelta(days=1), 'valid_until': cls.today + timedelta(days=2),
             'company_id': cls.company.id},
            {'vessel_id': cls.vessel.id, 'certificate_type_id': cls.cert_type.id, 'reference': 'MMS-EXPIRED',
             'valid_from': cls.today - timedelta(days=3), 'valid_until': cls.today - timedelta(days=1),
             'company_id': cls.company.id},
        ])

    def _dashboard(self, user=None, companies=None):
        return self.env['mg.maritime.dashboard'].with_user(user or self.operator).with_context(
            allowed_company_ids=(companies or self.company).ids)

    def test_counts_and_drilldowns_use_same_scoped_sources(self):
        snapshot = self._dashboard().get_snapshot()
        self.assertEqual(snapshot['counts']['fleet'], 1)
        self.assertEqual(snapshot['counts']['available'], 1)
        self.assertEqual(snapshot['counts']['due'], 1)
        self.assertEqual(snapshot['counts']['expired'], 1)
        self.assertEqual(snapshot['availability_percent'], 100)
        for metric, count in snapshot['counts'].items():
            action = self._dashboard().get_drilldown_action(metric)
            self.assertEqual(action['views'], [(False, 'list'), (False, 'form')])
            actual = self.env[action['res_model']].with_user(self.operator).with_context(**action['context']).search_count(action['domain'])
            self.assertEqual(actual, count)

    def test_alert_horizon_is_company_specific(self):
        self.company.mg_certificate_alert_days = 0
        self.assertEqual(self._dashboard().get_snapshot()['counts']['due'], 0)
        with self.assertRaises(ValidationError):
            self.company.mg_certificate_alert_days = -1
        with self.assertRaises(AccessError):
            self.company.with_user(self.operator).write({'mg_certificate_alert_days': 15})

    def test_context_cannot_enable_unauthorized_company(self):
        with self.assertRaises(AccessError):
            self._dashboard(companies=self.company | self.other).get_snapshot()
        visible = self._dashboard(self.multi, self.company | self.other).get_snapshot()
        self.assertEqual(visible['counts']['fleet'], 2)
        self.assertEqual(len(visible['companies']), 2)

    def test_record_rules_are_applied_to_aggregates(self):
        self.env['ir.rule'].create({'name': 'Dashboard vessel record restriction',
            'model_id': self.env['ir.model']._get_id('mg.vessel'),
            'domain_force': "[('id', '!=', %s)]" % self.vessel.id})
        snapshot = self._dashboard().get_snapshot()
        self.assertEqual(snapshot['counts']['fleet'], 0)
        self.assertEqual(snapshot['counts']['due'], 0)
        self.assertEqual(snapshot['counts']['expired'], 0)
        self.assertIsNone(snapshot['availability_percent'])

    def test_dashboard_requires_operations_access_and_action_allowlist(self):
        ordinary = new_test_user(self.env, login='mms_dashboard_no_access', groups='base.group_user')
        with self.assertRaises(AccessError):
            self._dashboard(ordinary).get_snapshot()
        with self.assertRaises(AccessError):
            self._dashboard().get_configuration_action()
        with self.assertRaises(ValidationError):
            self._dashboard().get_drilldown_action('account.move')
