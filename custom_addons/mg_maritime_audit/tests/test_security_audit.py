import json
from datetime import timedelta

from odoo import Command, fields
from odoo.exceptions import AccessError
from odoo.tests import TransactionCase, new_test_user, tagged


@tagged('post_install', '-at_install')
class TestSecurityAudit(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.second_company = cls.env['res.company'].create({'name': 'Audit fixture other company'})
        cls.admin = new_test_user(cls.env, login='mms_audit_admin_fixture',
            groups='base.group_system', company_id=cls.company.id,
            company_ids=[Command.set((cls.company | cls.second_company).ids)])
        cls.operator = new_test_user(cls.env, login='mms_audit_operator_fixture',
            groups='mg_maritime_governance.group_maritime_operator', company_id=cls.company.id,
            company_ids=[Command.set(cls.company.ids)])
        cls.target = new_test_user(cls.env, login='mms_audit_target_fixture',
            groups='base.group_user', company_id=cls.company.id,
            company_ids=[Command.set(cls.company.ids)])
        cls.auditor = new_test_user(cls.env, login='mms_audit_reader_fixture',
            groups='mg_logistics_core.group_logistics_auditor', company_id=cls.company.id,
            company_ids=[Command.set(cls.company.ids)])

    def _events(self, source, event):
        return self.env['mg.audit.event'].search([
            ('res_model', '=', source._name), ('res_id', '=', source.id), ('event', '=', event)],
            order='id desc')

    def test_native_user_grant_revoke_preserves_actor_and_ids(self):
        group = self.env.ref('mg_logistics_core.group_logistics_user')
        self.target.with_user(self.admin).write({'group_ids': [Command.link(group.id)]})
        granted = self._events(self.target, 'security.user_changed')[:1]
        self.assertEqual(granted.actor_id, self.admin)
        detail = json.loads(granted.detail)
        self.assertIn(group.id, detail['after']['group_ids'])
        self.assertNotIn(group.id, detail['before']['group_ids'])
        self.target.with_user(self.admin).write({'group_ids': [Command.unlink(group.id)]})
        revoked = self._events(self.target, 'security.user_changed')[:1]
        self.assertNotIn(group.id, json.loads(revoked.detail)['after']['group_ids'])
        self.assertEqual(revoked.actor_id, self.admin)

    def test_group_side_and_implied_access_changes_are_audited(self):
        group = self.env['res.groups'].with_user(self.admin).create({'name': 'Audit fixture custom authority'})
        group.write({'user_ids': [Command.link(self.target.id)]})
        member_event = self._events(group, 'security.group_changed')[:1]
        self.assertIn(self.target.id, json.loads(member_event.detail)['after']['user_ids'])
        inherited = self.env.ref('mg_logistics_core.group_logistics_user')
        group.write({'implied_ids': [Command.link(inherited.id)]})
        event = self._events(group, 'security.group_changed')[:1]
        body = json.loads(event.detail)
        self.assertIn('implied_ids', body['changed_fields'])
        self.assertIn(inherited.id, body['after']['implied_ids'])
        self.assertEqual(event.actor_id, self.admin)

    def test_company_membership_emits_metadata_in_affected_companies(self):
        self.target.with_user(self.admin).write({'company_ids': [Command.link(self.second_company.id)]})
        events = self._events(self.target, 'security.user_changed')
        self.assertEqual(set(events.mapped('company_id').ids), set((self.company | self.second_company).ids))
        visible = events.with_user(self.auditor).with_context(allowed_company_ids=self.company.ids).search([
            ('id', 'in', events.ids)])
        self.assertEqual(visible.company_id, self.company)
        foreign = events.filtered(lambda row: row.company_id == self.second_company)
        with self.assertRaises(AccessError):
            foreign.with_user(self.auditor).with_context(allowed_company_ids=self.company.ids).read(['detail'])

    def test_credential_mutation_values_never_enter_audit(self):
        secret = 'Audit-Fixture-Secret-Not-For-Production-73'
        self.target.with_user(self.admin).write({'password': secret})
        events = self._events(self.target, 'security.user_changed')
        self.assertTrue(events)
        for event in events:
            self.assertNotIn(secret, event.detail)
            self.assertNotIn(self.target.login, event.detail)
        detail = json.loads(events[:1].detail)
        self.assertIn('password', detail['changed_fields'])
        self.assertNotIn('password', detail['before'])
        self.assertNotIn('password', detail['after'])

    def test_audit_cannot_be_disabled_created_or_modified_by_context(self):
        group = self.env.ref('mg_logistics_core.group_logistics_user')
        self.target.with_user(self.admin).with_context(mg_skip_audit=True, skip_audit=True).write({
            'group_ids': [Command.link(group.id)]})
        event = self._events(self.target, 'security.user_changed')[:1]
        self.assertTrue(event)
        with self.assertRaises(AccessError):
            event.with_user(self.auditor).write({'detail': '{}'})
        with self.assertRaises(AccessError):
            event.with_user(self.auditor).unlink()
        with self.assertRaises(AccessError):
            self.env['mg.audit.event'].with_user(self.operator).create({
                'company_id': self.company.id, 'res_model': 'res.users', 'res_id': self.target.id,
                'actor_id': self.operator.id, 'event': 'forged'})

    def test_unauthorized_user_mutation_is_not_elevated(self):
        before = self.target.group_ids
        with self.assertRaises(AccessError):
            self.target.with_user(self.operator).write({
                'group_ids': [Command.link(self.env.ref('base.group_system').id)]})
        self.assertEqual(self.target.group_ids, before)
        self.operator.with_user(self.operator).write({'lang': 'en_US'})

    def test_acl_and_rule_edits_log_ids_and_domain_hash_only(self):
        acl = self.env['ir.model.access'].with_user(self.admin).create({
            'name': 'Audit fixture ACL', 'model_id': self.env['ir.model']._get_id('mg.location'),
            'group_id': self.env.ref('mg_logistics_core.group_logistics_user').id,
            'perm_read': True, 'perm_write': False, 'perm_create': False, 'perm_unlink': False})
        acl.write({'perm_write': True})
        self.assertTrue(json.loads(self._events(acl, 'security.acl_changed')[:1].detail)['after']['perm_write'])
        rule = self.env['ir.rule'].with_user(self.admin).create({
            'name': 'Audit fixture rule', 'model_id': self.env['ir.model']._get_id('mg.location'),
            'domain_force': "[('code','!=','PRIVATE-CUSTOMER-MARKER')]",
            'groups': [Command.link(self.env.ref('mg_logistics_core.group_logistics_user').id)]})
        rule.write({'domain_force': "[('code','!=','CHANGED-PRIVATE-MARKER')]"})
        event = self._events(rule, 'security.rule_changed')[:1]
        body = json.loads(event.detail)
        self.assertNotEqual(body['before']['domain_sha256'], body['after']['domain_sha256'])
        self.assertNotIn('PRIVATE', event.detail)
        source_id = rule.id
        rule.unlink()
        self.assertTrue(self.env['mg.audit.event'].search([
            ('res_model', '=', 'ir.rule'), ('res_id', '=', source_id), ('event', '=', 'security.rule_deleted')]))

    def test_api_key_audit_omits_key_name_and_secret(self):
        name = 'Private API fixture description must not be copied'
        keys = self.env['res.users.apikeys'].with_user(self.admin)
        key = keys._generate('rpc', name, fields.Datetime.now() + timedelta(hours=1))
        events = self._events(self.admin, 'security.api_key_generated')
        self.assertTrue(events)
        self.assertEqual(events[:1].actor_id, self.admin)
        self.assertNotIn(key, events[:1].detail)
        self.assertNotIn(name, events[:1].detail)
        row = keys.search([('user_id', '=', self.admin.id), ('name', '=', name)])
        row._remove()
        removed = self._events(row, 'security.api_key_removed')
        self.assertTrue(removed)
        self.assertNotIn(key, removed[:1].detail)
