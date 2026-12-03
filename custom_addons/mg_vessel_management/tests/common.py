"""Isolated real-model fixtures for the SP03 agreement vertical slice."""
from datetime import timedelta

from odoo import Command, fields
from odoo.tests import new_test_user


class AgreementFixture:
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env['res.company'].create({'name': 'SP03 contract test company'})
        cls.foreign_company = cls.env['res.company'].create({'name': 'SP03 foreign contract company'})
        cls.user_values = {'company_id': cls.company.id,
                           'company_ids': [Command.set(cls.company.ids)]}
        operator = 'mg_maritime_governance.group_maritime_operator'
        cls.maker = new_test_user(cls.env, login='sp03_agreement_maker', groups=operator, **cls.user_values)
        cls.approver = new_test_user(cls.env, login='sp03_agreement_approver', groups=operator, **cls.user_values)
        cls.manager = new_test_user(cls.env, login='sp03_agreement_manager',
            groups='mg_vessel_management.group_agreement_manager', **cls.user_values)
        cls.owner, cls.payer, cls.customer, cls.operator_partner = cls.env['res.partner'].create([
            {'name': 'SP03 contractual cost bearer', 'company_id': cls.company.id},
            {'name': 'SP03 contractual payer', 'company_id': cls.company.id},
            {'name': 'SP03 contractual customer', 'company_id': cls.company.id},
            {'name': 'SP03 responsible operator', 'company_id': cls.company.id},
        ])
        cls.category = cls.env['mg.reference.type'].create({'name': 'SP03 cost classification',
            'code': 'SP03-COST', 'kind': 'cost', 'company_id': cls.company.id})
        vessel_type = cls.env['mg.vessel.type'].create({'name': 'SP03 agreement vessel type',
            'company_id': cls.company.id, 'block_critical_maintenance': False})
        cls.a, cls.b = cls.env['mg.vessel'].create([
            {'name': 'SP03 agreement vessel A', 'code': 'SP03-AG-A', 'company_id': cls.company.id,
             'vessel_type_id': vessel_type.id},
            {'name': 'SP03 agreement vessel B', 'code': 'SP03-AG-B', 'company_id': cls.company.id,
             'vessel_type_id': vessel_type.id},
        ])
        cls.scoped = new_test_user(cls.env, login='sp03_scoped_agreement_operator',
            groups='mg_maritime_security.group_vessel_restricted,mg_logistics_core.group_logistics_manager,maintenance.group_equipment_manager',
            mg_allowed_vessel_ids=[Command.set(cls.a.ids)], **cls.user_values)
        cls.policy = cls.env['mg.approval.policy'].create({'name': 'SP03 explicit agreement authority',
            'company_id': cls.company.id, 'model_id': cls.env['ir.model']._get_id('mg.vessel.agreement'),
            'minimum_amount': 0, 'approver_ids': [Command.set(cls.approver.ids)], 'quorum': 1})
        cls.start = fields.Date.today() - timedelta(days=30)
        cls.end = fields.Date.today() + timedelta(days=365)

    def _as(self, record, user=None):
        return record.with_user(user or self.maker).with_context(allowed_company_ids=self.company.ids)

    def _agreement(self, vessels=None, user=None, populate=True, context=None, **extra):
        self._agreement_sequence = getattr(self, '_agreement_sequence', 0) + 1
        vessels = self.a if vessels is None else vessels
        values = {'name': 'SP03 agreement fixture',
            'reference': 'SP03-AG-%s' % self._agreement_sequence,
            'company_id': self.company.id, 'partner_id': self.customer.id,
            'currency_id': self.company.currency_id.id, 'amount': 100,
            'agreement_type': 'managed', 'vessel_ids': [Command.set(vessels.ids)],
            'effective_from': self.start, 'effective_until': self.end}
        values.update(extra)
        model = self._as(self.env['mg.vessel.agreement'], user)
        if context:
            model = model.with_context(context)
        agreement = model.create(values)
        if populate:
            for vessel in vessels:
                self._as(self.env['mg.vessel.agreement.party'], user).create({
                    'agreement_id': agreement.id, 'company_id': self.company.id,
                    'vessel_id': vessel.id, 'role': 'legal_owner', 'partner_id': self.owner.id})
                self._as(self.env['mg.vessel.responsibility'], user).create({
                    'agreement_id': agreement.id, 'company_id': self.company.id,
                    'vessel_id': vessel.id, 'cost_category_id': self.category.id,
                    'responsible_partner_id': self.operator_partner.id,
                    'cost_bearer_id': self.owner.id, 'payer_id': self.payer.id,
                    'revenue_beneficiary_id': self.customer.id,
                    'rebillable': False})
        return agreement

    def _approve(self, agreement):
        agreement.action_submit()
        self._as(agreement, self.approver).action_approve()
        self.assertEqual(agreement.state, 'approved')
        return agreement

    def _activate(self, agreement):
        self._approve(agreement)
        self._as(agreement, self.manager).action_activate()
        self.assertEqual(agreement.state, 'active')
        return agreement

    def _amend(self, agreement, effective_from=None, effective_until=None, reason='SP03 test amendment'):
        wizard = self._as(self.env['mg.vessel.agreement.amendment'], self.manager).create({
            'agreement_id': agreement.id, 'effective_from': effective_from or fields.Date.today(),
            'effective_until': effective_until or self.end, 'reason': reason})
        action = wizard.action_create()
        self.assertEqual(action['res_model'], 'mg.vessel.agreement')
        return self._as(self.env['mg.vessel.agreement'].browse(action['res_id']), self.manager)

    def _resolve(self, agreement=None, vessel=None, on_date=None, user=None):
        return self._as(self.env['mg.vessel.responsibility'], user).resolve_for(
            (vessel or self.a).id, self.category.id,
            fields.Date.to_string(on_date or fields.Date.today()),
            agreement_id=agreement.id if agreement else False)
