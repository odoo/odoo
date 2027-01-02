from base64 import b64encode

from odoo import Command
from odoo.exceptions import AccessError
from odoo.tests import TransactionCase, new_test_user, tagged


ROLE_KEYS = (
    'board', 'ceo', 'cfo', 'commercial_director', 'marine_operations_manager',
    'technical_manager', 'technical_superintendent', 'marine_superintendent',
    'crew_manager', 'procurement_manager', 'accountant', 'treasury_officer',
    'storekeeper', 'vessel_master', 'chief_engineer', 'dpa', 'qhse_officer',
    'internal_auditor', 'system_administrator', 'integration_service_user',
)


@tagged('post_install', '-at_install')
class TestMaritimeGovernance(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.other_company = cls.env['res.company'].create({'name': 'MG security fixture company'})
        cls.title_groups = ','.join('mg_maritime_governance.role_' + name for name in ROLE_KEYS)
        cls.designated = new_test_user(
            cls.env, login='mms_designations_fixture', groups=cls.title_groups,
            company_id=cls.company.id, company_ids=[Command.set(cls.company.ids)])
        cls.operator = new_test_user(
            cls.env, login='mms_operator_fixture',
            groups='mg_maritime_governance.group_maritime_operator,' + cls.title_groups,
            company_id=cls.company.id, company_ids=[Command.set(cls.company.ids)])
        cls.configurator = new_test_user(
            cls.env, login='mms_configurator_fixture',
            groups='mg_maritime_governance.group_maritime_configurator',
            company_id=cls.company.id, company_ids=[Command.set(cls.company.ids)])
        vessel_type = cls.env['mg.vessel.type'].create({'name': 'Security fixture type'})
        cls.vessel = cls.env['mg.vessel'].create({
            'name': 'Security fixture vessel', 'code': 'SEC-MMS-A',
            'vessel_type_id': vessel_type.id, 'company_id': cls.company.id})
        other_type = cls.env['mg.vessel.type'].with_company(cls.other_company).create({
            'name': 'Foreign security fixture type', 'company_id': cls.other_company.id})
        cls.foreign = cls.env['mg.vessel'].with_company(cls.other_company).create({
            'name': 'Foreign security fixture vessel', 'code': 'SEC-MMS-B',
            'vessel_type_id': other_type.id, 'company_id': cls.other_company.id})

    def test_role_catalog_is_exact_and_titles_do_not_grant_authority(self):
        self.assertEqual(len(ROLE_KEYS), 20)
        for key in ROLE_KEYS:
            group = self.env.ref('mg_maritime_governance.role_' + key)
            self.assertEqual(group.implied_ids, self.env.ref('base.group_user'))
        designated = self.designated
        self.assertFalse(designated.has_group('base.group_system'))
        self.assertFalse(designated.has_group('base.group_erp_manager'))
        self.assertFalse(designated.has_group('mg_logistics_core.group_logistics_user'))
        self.assertFalse(self.env['mg.vessel'].with_user(designated).has_access('read'))
        self.assertFalse(self.env['mg.approval.policy'].with_user(designated).has_access('create'))

    def test_accumulated_titles_and_operator_do_not_grant_financial_authority(self):
        self.assertTrue(self.operator.has_group('mg_logistics_core.group_logistics_user'))
        self.assertFalse(self.operator.has_group('mg_logistics_core.group_logistics_manager'))
        self.assertFalse(self.operator.has_group('base.group_system'))
        self.assertFalse(self.operator.has_group('base.group_erp_manager'))
        self.assertTrue(self.env['mg.vessel'].with_user(self.operator).has_access('write'))
        self.assertFalse(self.env['mg.approval.policy'].with_user(self.operator).has_access('write'))
        self.assertFalse(self.env['mg.audit.event'].with_user(self.operator).has_access('create'))
        # Enterprise/Accounting may be absent on a foundation-only installation.
        # Where present, verify the actual composed ACLs as well as implications.
        for model_name in ('account.move', 'account.payment'):
            if model_name in self.env:
                self.assertFalse(self.env[model_name].with_user(self.operator).has_access('create'))
        unsafe_acl = self.env['ir.model.access'].search([
            ('group_id', 'in', self.operator.all_group_ids.ids),
            ('model_id.model', 'in', ['account.move', 'account.payment']),
            '|', ('perm_create', '=', True), ('perm_write', '=', True),
        ])
        self.assertFalse(unsafe_acl)

    def test_configuration_is_separate_from_operational_role(self):
        self.assertTrue(self.env['mg.approval.policy'].with_user(self.configurator).has_access('create'))
        self.assertFalse(self.configurator.has_group('base.group_system'))
        self.assertFalse(self.configurator.has_group('base.group_erp_manager'))
        self.assertFalse(self.env['mg.audit.event'].with_user(self.configurator).has_access('write'))

    def test_accumulated_roles_cannot_cross_company_boundary(self):
        visible = self.env['mg.vessel'].with_user(self.operator).search([
            ('id', 'in', (self.vessel | self.foreign).ids)])
        self.assertEqual(visible, self.vessel)
        with self.assertRaises(AccessError):
            self.foreign.with_user(self.operator).read(['name'])
        with self.assertRaises(AccessError):
            self.foreign.with_user(self.operator).write({'name': 'Unauthorized change'})
        with self.assertRaises(AccessError):
            self.env['mg.vessel'].with_user(self.operator).with_context(
                allowed_company_ids=self.other_company.ids).search([])

    def test_native_attachment_authorization_follows_vessel(self):
        attachment = self.env['ir.attachment'].create({
            'name': 'foreign-vessel-private-fixture.txt', 'datas': b64encode(b'private fixture'),
            'res_model': 'mg.vessel', 'res_id': self.foreign.id,
            'company_id': self.other_company.id, 'public': False})
        with self.assertRaises(AccessError):
            attachment.with_user(self.operator).read(['datas'])
        with self.assertRaises(AccessError):
            attachment.with_user(self.operator).write({'name': 'Unauthorized change'})
        with self.assertRaises(AccessError):
            self.env['ir.attachment'].with_user(self.operator).create({
                'name': 'unauthorized-upload.txt', 'datas': b64encode(b'fixture'),
                'res_model': 'mg.vessel', 'res_id': self.foreign.id,
                'company_id': self.other_company.id, 'public': False})

    def test_existing_technical_identifiers_are_preserved(self):
        self.assertEqual(self.env['mg.vessel']._name, 'mg.vessel')
        self.assertEqual(self.env['mg.voyage']._name, 'mg.voyage')
        self.assertTrue(self.env.ref('mg_vessel.model_mg_vessel'))
        self.assertTrue(self.env.ref('mg_voyage.model_mg_voyage'))
        self.assertTrue(self.env.ref('mg_logistics_core.group_logistics_user'))
