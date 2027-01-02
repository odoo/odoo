"""SP04 fixtures use native Sales and an independently activated contract.

Combine this mixin with AccountTestInvoicingCommon so the test company has
native receivable, revenue, expense and journal configuration. These explicit
test policies are never application seed data.
"""
from datetime import timedelta

from odoo import Command, fields
from odoo.tests import new_test_user


class CharterFixture:
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # Native accounting common creates a dedicated accounting fixture user.
        # Give only this test seeder the explicit maritime configuration role;
        # maker/approver/native-only actors below keep their independent grants.
        cls.env.user.group_ids += cls.env.ref('mg_chartering.group_chartering_manager')
        cls.company = cls.env.company
        cls.foreign_company = cls.env['res.company'].create({'name': 'SP04 foreign company'})
        user_values = {'company_id': cls.company.id,
                       'company_ids': [Command.set(cls.company.ids)]}
        cls.maker = new_test_user(cls.env, login='sp04_charter_maker',
            groups='mg_chartering.group_chartering_user', **user_values)
        cls.approver = new_test_user(cls.env, login='sp04_charter_approver',
            groups='mg_chartering.group_chartering_user,sales_team.group_sale_salesman_all_leads',
            **user_values)
        cls.manager = new_test_user(cls.env, login='sp04_charter_manager',
            groups='mg_chartering.group_chartering_manager,mg_vessel_management.group_agreement_manager',
            **user_values)
        cls.native_sales = new_test_user(cls.env, login='sp04_native_sales',
            groups='sales_team.group_sale_salesman_all_leads', **user_values)
        cls.partner = cls.customer = cls.partner_a
        cls.owner, cls.payer, cls.operator_partner = cls.env['res.partner'].create([
            {'name': 'SP04 contractual owner', 'company_id': cls.company.id},
            {'name': 'SP04 contractual payer', 'company_id': cls.company.id},
            {'name': 'SP04 responsible operator', 'company_id': cls.company.id},
        ])
        cls.category = cls.env['mg.reference.type'].create({
            'name': 'SP04 voyage expense', 'code': 'SP04-VOYEX', 'kind': 'cost',
            'company_id': cls.company.id})
        cls.vessel_type = cls.env['mg.vessel.type'].create({
            'name': 'SP04 general cargo', 'company_id': cls.company.id,
            'block_critical_maintenance': False})
        cls.vessel, cls.vessel_b = cls.env['mg.vessel'].create([
            {'name': 'SP04 vessel A', 'code': 'SP04-CHAR-A', 'company_id': cls.company.id,
             'vessel_type_id': cls.vessel_type.id},
            {'name': 'SP04 vessel B', 'code': 'SP04-CHAR-B', 'company_id': cls.company.id,
             'vessel_type_id': cls.vessel_type.id},
        ])
        cls.a, cls.b = cls.vessel, cls.vessel_b
        cls.scoped = new_test_user(cls.env, login='sp04_scoped_charter',
            groups='mg_chartering.group_chartering_manager,mg_maritime_security.group_vessel_restricted',
            mg_allowed_vessel_ids=[Command.set(cls.vessel.ids)], **user_values)
        cls.product = cls.env['product.product'].create({
            'name': 'SP04 native freight service', 'type': 'service',
            'invoice_policy': 'order', 'taxes_id': [Command.clear()],
            'property_account_income_id': cls.company_data['default_account_revenue'].id,
            'property_account_expense_id': cls.company_data['default_account_expense'].id})
        cls.start = fields.Date.today() - timedelta(days=30)
        cls.end = fields.Date.today() + timedelta(days=365)
        cls.laycan_from = fields.Date.today() + timedelta(days=14)
        cls.laycan_to = cls.laycan_from + timedelta(days=3)
        for model, label in (('mg.vessel.agreement', 'agreement'),
                             ('mg.charter.fixture', 'fixture')):
            cls.env['mg.approval.policy'].create({
                'name': 'SP04 explicit test %s authority' % label,
                'company_id': cls.company.id, 'model_id': cls.env['ir.model']._get_id(model),
                'minimum_amount': 0, 'approver_ids': [Command.set(cls.approver.ids)], 'quorum': 1})

    def _as(self, record, user=None):
        return record.with_user(user or self.maker).with_context(allowed_company_ids=self.company.ids)

    def _quote(self, user=None, lead=None, **extra):
        actor = user or self.maker
        values = {'company_id': self.company.id, 'partner_id': self.partner.id,
            'user_id': actor.id, 'order_line': [Command.create({
                'product_id': self.product.id, 'product_uom_qty': 2,
                'price_unit': 100, 'tax_ids': [Command.clear()]})]}
        if lead:
            values['opportunity_id'] = lead.id
        values.update(extra)
        return self._as(self.env['sale.order'], actor).create(values)

    def _lead(self, user=None):
        actor = user or self.maker
        return self._as(self.env['crm.lead'], actor).create({
            'name': 'SP04 real chartering opportunity', 'type': 'opportunity',
            'partner_id': self.partner.id, 'company_id': self.company.id, 'user_id': actor.id})

    def _agreement(self, vessels=None):
        vessels = self.vessel if vessels is None else vessels
        sequence = getattr(self, '_agreement_sequence', 0) + 1
        self._agreement_sequence = sequence
        agreement = self._as(self.env['mg.vessel.agreement']).create({
            'name': 'SP04 activated fixture agreement', 'reference': 'SP04-AG-%s' % sequence,
            'company_id': self.company.id, 'partner_id': self.partner.id,
            'currency_id': self.company.currency_id.id, 'amount': 100,
            'agreement_type': 'managed', 'vessel_ids': [Command.set(vessels.ids)],
            'effective_from': self.start, 'effective_until': self.end})
        for vessel in vessels:
            self._as(self.env['mg.vessel.agreement.party']).create({
                'agreement_id': agreement.id, 'company_id': self.company.id,
                'vessel_id': vessel.id, 'role': 'legal_owner', 'partner_id': self.owner.id})
            self._as(self.env['mg.vessel.responsibility']).create({
                'agreement_id': agreement.id, 'company_id': self.company.id,
                'vessel_id': vessel.id, 'cost_category_id': self.category.id,
                'responsible_partner_id': self.operator_partner.id,
                'cost_bearer_id': self.owner.id, 'payer_id': self.payer.id,
                'revenue_beneficiary_id': self.partner.id, 'rebillable': False})
        agreement.action_submit()
        self._as(agreement, self.approver).action_approve()
        self._as(agreement, self.manager).action_activate()
        self.assertEqual(agreement.state, 'active')
        return agreement

    def _fixture(self, quote=None, vessels=None, agreement=None, user=None, **extra):
        vessels = self.vessel if vessels is None else vessels
        quote = self._quote(user=user) if quote is None else quote
        if agreement is None:
            agreement = self._agreement(vessels)
        values = {'sale_order_id': quote.id, 'vessel_ids': [Command.set(vessels.ids)],
            'agreement_id': agreement.id if agreement else False,
            'laycan_from': self.laycan_from, 'laycan_to': self.laycan_to,
            'cargo_tonnes': 1000, 'cargo_description': 'Test general cargo'}
        values.update(extra)
        return self._as(self.env['mg.charter.fixture'], user).create(values)

    def _approve_fixture(self, fixture):
        fixture.action_submit()
        self._as(fixture, self.approver).action_approve()
        self.assertEqual(fixture.state, 'approved')
        return fixture

    def _fix_fixture(self, fixture):
        if fixture.state != 'approved':
            self._approve_fixture(fixture)
        self._as(fixture, self.manager).action_fix()
        self.assertEqual(fixture.state, 'fixed')
        return fixture
