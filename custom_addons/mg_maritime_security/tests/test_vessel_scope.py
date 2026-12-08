import base64
from datetime import timedelta
from odoo import Command, fields
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import TransactionCase, HttpCase, tagged, new_test_user


class ScopeFixture:
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env['res.company'].create({'name': 'SP02 vessel scope fixture'})
        cls.other = cls.env['res.company'].create({'name': 'SP02 foreign scope fixture'})
        cls.maintenance_team = cls.env['maintenance.team'].create({
            'name': 'SP02 isolated maintenance team', 'company_id': cls.company.id})
        typ = cls.env['mg.vessel.type'].create({'name': 'Scope fixture type', 'company_id': cls.company.id,
                                              'block_critical_maintenance': False})
        cls.a, cls.b = cls.env['mg.vessel'].create([
            {'name': 'Scope allowed ship', 'code': 'SCOPE-A', 'vessel_type_id': typ.id, 'company_id': cls.company.id},
            {'name': 'Scope excluded ship', 'code': 'SCOPE-B', 'vessel_type_id': typ.id, 'company_id': cls.company.id},
        ])
        cls.user = new_test_user(cls.env, login='sp02_scoped_operator',
            groups='mg_maritime_security.group_vessel_restricted,mg_logistics_core.group_logistics_manager,maintenance.group_equipment_manager,hr.group_hr_user',
            company_id=cls.company.id, company_ids=[Command.set(cls.company.ids)],
            mg_allowed_vessel_ids=[Command.set(cls.a.ids)])
        cls.officer = new_test_user(cls.env, login='sp02_scope_officer',
            groups='mg_maritime_governance.group_governance_officer',
            company_id=cls.company.id, company_ids=[Command.set(cls.company.ids)])
        cls.origin, cls.destination = cls.env['mg.location'].create([
            {'name': 'Scope origin', 'code': 'SCOPE-O', 'country_id': cls.env.ref('base.tr').id, 'company_id': cls.company.id},
            {'name': 'Scope destination', 'code': 'SCOPE-D', 'country_id': cls.env.ref('base.tr').id, 'company_id': cls.company.id},
        ])
        start = fields.Datetime.now() + timedelta(days=100)
        cls.voyage = cls.env['mg.voyage'].create({'company_id': cls.company.id, 'vessel_id': cls.b.id,
            'origin_id': cls.origin.id, 'destination_id': cls.destination.id,
            'planned_start': start, 'planned_end': start + timedelta(days=1)})
        cls.attachment = cls.env['ir.attachment'].create({'name': 'Private fixture evidence.txt',
            'datas': base64.b64encode(b'SP02 private test evidence'), 'res_model': 'mg.vessel',
            'res_id': cls.b.id, 'company_id': cls.company.id})

    def _as(self, record, user=None):
        return record.with_user(user or self.user).with_context(allowed_company_ids=self.company.ids)


@tagged('post_install', '-at_install')
class TestVesselScope(ScopeFixture, TransactionCase):
    def test_accumulated_manager_roles_do_not_widen_global_vessel_rule(self):
        self.assertEqual(self._as(self.env['mg.vessel']).search([]), self.a)
        with self.assertRaises(AccessError):
            self._as(self.b).read(['name'])
        with self.assertRaises(AccessError):
            self._as(self.voyage).read(['name'])
        self.assertEqual(self._as(self.env['mg.maritime.dashboard']).get_snapshot()['counts']['fleet'], 1)
        self.assertFalse(self._as(self.env['mg.vessel']).name_search('excluded'))

    def test_sp05_port_calls_obey_vessel_scope(self):
        values = {'voyage_id': self.voyage.id, 'port_id': self.origin.id,
                  'company_id': self.company.id, 'planned_arrival': self.voyage.planned_start,
                  'planned_departure': self.voyage.planned_end}
        call = self.env['mg.voyage.port.call'].create(dict(values))
        with self.assertRaises(AccessError), self.cr.savepoint():
            self._as(call).read(['port_id'])
        self.assertFalse(self._as(self.env['mg.voyage.port.call']).search([('id', '=', call.id)]))
        with self.assertRaises(AccessError), self.cr.savepoint():
            self._as(self.env['mg.voyage.port.call']).create(dict(values, sequence=20))

    def test_sp05_operation_evidence_obeys_vessel_scope(self):
        self.voyage.write({'operation_control_enabled': True})
        evidence = self.voyage._sp05_capture('readiness', 'Synthetic access test', passed=False)
        with self.assertRaises(AccessError), self.cr.savepoint():
            self._as(evidence).read(['note'])
        self.assertFalse(self._as(self.env['mg.voyage.operation.record']).search([('id', '=', evidence.id)]))
        with self.assertRaises(AccessError), self.cr.savepoint():
            self._as(self.env['mg.voyage.operation.record']).create({
                'voyage_id': self.voyage.id, 'record_type': 'forecast', 'note': 'Unauthorized',
                'forecast_start': self.voyage.planned_start, 'forecast_end': self.voyage.planned_end})

    def test_revocation_and_reassignment_clear_cached_domains(self):
        self.assertEqual(self._as(self.env['mg.vessel']).search_count([]), 1)
        self.user.write({'mg_allowed_vessel_ids': [Command.clear()]})
        self.assertEqual(self._as(self.env['mg.vessel']).search_count([]), 0)
        self._as(self.user, self.officer).action_set_maritime_vessels(self.b.ids)
        self.assertEqual(self._as(self.env['mg.vessel']).search([]), self.b)
        self.assertEqual(self._as(self.voyage).read(['id'])[0]['id'], self.voyage.id)

    def test_self_assignment_and_context_forgery_are_denied(self):
        with self.assertRaises(AccessError):
            self._as(self.user).with_context(mg_skip_security=True).write({'mg_allowed_vessel_ids': [Command.set(self.b.ids)]})
        with self.assertRaises(AccessError):
            self._as(self.user).action_set_maritime_vessels(self.b.ids)
        with self.assertRaises(AccessError):
            self._as(self.officer, self.officer).action_set_maritime_vessels(self.a.ids)

    def test_explicit_fleet_scope_still_intersects_company_isolation(self):
        self.user.write({'group_ids': [Command.link(self.env.ref('mg_maritime_security.group_fleet_wide').id)]})
        self.assertEqual(self._as(self.env['mg.vessel']).search_count([]), 2)
        foreign_type = self.env['mg.vessel.type'].create({'name': 'Foreign scope type', 'company_id': self.other.id})
        foreign = self.env['mg.vessel'].create({'name': 'Foreign ship', 'code': 'FOREIGN-SCOPE',
            'company_id': self.other.id, 'vessel_type_id': foreign_type.id})
        with self.assertRaises(AccessError):
            self._as(foreign).read(['name'])
        with self.assertRaises(ValidationError):
            self.user.write({'mg_allowed_vessel_ids': [Command.set(foreign.ids)]})

    def test_evidence_cannot_be_read_published_rebound_or_tokenized(self):
        with self.assertRaises(AccessError):
            self._as(self.attachment).read(['datas'])
        self.assertFalse(self._as(self.env['ir.attachment']).search([('id', '=', self.attachment.id)]))
        for values in ({'public': True}, {'access_token': 'fixture-token'},
                       {'res_model': 'res.partner', 'res_id': self.company.partner_id.id}):
            with self.assertRaises(AccessError):
                self.attachment.write(values)
        with self.assertRaises(AccessError):
            self._as(self.env['ir.binary'])._find_record(res_model='ir.attachment', res_id=self.attachment.id, field='raw')

    def test_child_models_and_maintenance_obey_parent_vessel_scope(self):
        hold = self.env['mg.vessel.hold'].create({'vessel_id': self.b.id, 'code': 'SCOPE-H',
            'name': 'Excluded hold', 'source_reference': 'Fixture plan'})
        equipment = self.env['maintenance.equipment'].create({'name': 'Excluded equipment',
            'company_id': self.company.id, 'mg_vessel_id': self.b.id})
        for record in (hold, equipment):
            with self.assertRaises(AccessError):
                self._as(record).read(['name'])

    def test_destination_vessel_is_authorized_before_certificate_and_crew_rebinding(self):
        typ = self.env['mg.marine.certificate.type'].create({'name': 'Target fixture certificate', 'code': 'TARGET-CERT-TYPE',
            'company_id': self.company.id})
        certificate = self.env['mg.vessel.certificate'].create({'company_id': self.company.id,
            'vessel_id': self.a.id, 'certificate_type_id': typ.id, 'reference': 'TARGET-CERT',
            'valid_from': fields.Date.today(), 'valid_until': fields.Date.today() + timedelta(days=60)})
        rank = self.env['mg.reference.type'].create({'name': 'Target fixture rank', 'code': 'TARGET-RANK',
            'kind': 'rank', 'company_id': self.company.id})
        employee = self.env['hr.employee'].create({'name': 'Target fixture employee', 'company_id': self.company.id})
        assignment = self.env['mg.vessel.crew.assignment'].create({'company_id': self.company.id,
            'vessel_id': self.a.id, 'rank_id': rank.id, 'employee_id': employee.id,
            'date_start': fields.Date.today()})
        for record in (certificate, assignment):
            with self.assertRaises(AccessError):
                self._as(record).write({'vessel_id': self.b.id})
            self.assertEqual(record.vessel_id, self.a)
            self._as(record).write({'vessel_id': self.a.id})

    def test_maintenance_destination_scope_cannot_be_injected_through_write(self):
        allowed, excluded = self.env['maintenance.equipment'].create([
            {'name': 'Target allowed equipment', 'company_id': self.company.id, 'mg_vessel_id': self.a.id},
            {'name': 'Target excluded equipment', 'company_id': self.company.id, 'mg_vessel_id': self.b.id},
        ])
        request = self.env['maintenance.request'].create({'name': 'Target allowed maintenance',
            'company_id': self.company.id, 'equipment_id': allowed.id, 'maintenance_team_id': self.maintenance_team.id})
        with self.assertRaises(AccessError):
            self._as(allowed).write({'mg_vessel_id': self.b.id})
        self.assertEqual(allowed.mg_vessel_id, self.a)
        with self.assertRaises(AccessError):
            self._as(request).write({'equipment_id': excluded.id})
        self.assertEqual(request.equipment_id, allowed)
        self._as(request).write({'equipment_id': allowed.id})
        with self.assertRaises(AccessError):
            self._as(self.env['maintenance.equipment']).with_context(default_mg_vessel_id=self.b.id).create({
                'name': 'Rejected default destination', 'company_id': self.company.id})
        with self.assertRaises(AccessError):
            self._as(self.env['maintenance.request']).create({'name': 'Rejected destination request',
                'company_id': self.company.id, 'equipment_id': excluded.id, 'maintenance_team_id': self.maintenance_team.id})

    def test_plain_native_maintenance_request_needs_no_equipment_write_authority(self):
        user = new_test_user(self.env, login='sp02_plain_equipment_reader', groups='base.group_user',
            company_id=self.company.id, company_ids=[Command.set(self.company.ids)])
        employee = self.env['hr.employee'].create({'name': 'Native equipment owner',
            'company_id': self.company.id, 'user_id': user.id})
        equipment = self.env['maintenance.equipment'].create({'name': 'Ordinary office equipment',
            'company_id': self.company.id, 'equipment_assign_to': 'employee', 'employee_id': employee.id})
        self.assertTrue(self._as(equipment, user).has_access('read'))
        self.assertFalse(self._as(equipment, user).has_access('write'))
        request = self._as(self.env['maintenance.request'], user).create({'name': 'Native maintenance request',
            'company_id': self.company.id, 'equipment_id': equipment.id, 'maintenance_team_id': self.maintenance_team.id})
        self.assertEqual(request.equipment_id, equipment)

    def test_policy_destination_check_precedes_history_changes(self):
        policy = self.env['mg.approval.policy'].create({'name': 'Target scope policy',
            'company_id': self.company.id, 'vessel_id': self.a.id,
            'model_id': self.env['ir.model']._get_id('mg.voyage'), 'minimum_amount': 0,
            'approver_ids': [Command.set(self.officer.ids)], 'quorum': 1})
        revision, version = policy.governance_revision, policy.current_version_id
        for values in ({'vessel_id': self.b.id}, {'voyage_id': self.voyage.id}):
            with self.assertRaises(AccessError):
                self._as(policy).write(values)
            self.assertEqual(policy.governance_revision, revision)
            self.assertEqual(policy.current_version_id, version)
        self._as(policy).write({'vessel_id': self.a.id})

    def test_vessel_scoped_policy_attachments_are_private_and_parent_authorized(self):
        policy = self.env['mg.approval.policy'].create({'name': 'Excluded vessel policy evidence',
            'company_id': self.company.id, 'vessel_id': self.b.id,
            'model_id': self.env['ir.model']._get_id('mg.voyage'), 'minimum_amount': 0,
            'approver_ids': [Command.set(self.officer.ids)], 'quorum': 1})
        attachment = self.env['ir.attachment'].create({'name': 'Private policy evidence.txt',
            'datas': base64.b64encode(b'SP02 private policy evidence'), 'res_model': policy._name,
            'res_id': policy.id, 'company_id': self.company.id})
        with self.assertRaises(AccessError):
            attachment.write({'public': True})
        with self.assertRaises(AccessError):
            self._as(self.env['ir.binary'])._find_record(res_model='ir.attachment', res_id=attachment.id, field='raw')
        self.assertFalse(self._as(self.env['ir.attachment']).search([('id', '=', attachment.id)]))
        with self.assertRaises(AccessError):
            self.env['ir.attachment'].create({'name': 'Rejected public policy evidence',
                'datas': base64.b64encode(b'Fixture'), 'res_model': policy._name,
                'res_id': policy.id, 'public': True})

    def test_delegation_cannot_lend_a_principal_seat_after_vessel_access_revocation(self):
        delegate = new_test_user(self.env, login='sp02_scope_delegate',
            groups='mg_maritime_governance.group_maritime_operator', company_id=self.company.id,
            company_ids=[Command.set(self.company.ids)])
        reviewer = new_test_user(self.env, login='sp02_scope_grant_reviewer',
            groups='mg_maritime_governance.group_governance_officer', company_id=self.company.id,
            company_ids=[Command.set(self.company.ids)])
        policy = self.env['mg.approval.policy'].create({'name': 'Delegated vessel scope authority',
            'company_id': self.company.id, 'vessel_id': self.a.id,
            'model_id': self.env['ir.model']._get_id('mg.voyage'), 'minimum_amount': 0,
            'approver_ids': [Command.set(self.user.ids)], 'quorum': 1})
        grant = self._as(self.env['mg.approval.delegation'], self.officer).create({
            'company_id': self.company.id, 'principal_id': self.user.id, 'delegate_id': delegate.id,
            'date_start': fields.Datetime.now() - timedelta(hours=1),
            'date_end': fields.Datetime.now() + timedelta(hours=1), 'policy_id': policy.id})
        self._as(grant, reviewer).action_activate()
        start = fields.Datetime.now() + timedelta(days=300)
        voyage = self.env['mg.voyage'].create({'company_id': self.company.id, 'vessel_id': self.a.id,
            'origin_id': self.origin.id, 'destination_id': self.destination.id,
            'planned_start': start, 'planned_end': start + timedelta(days=1)})
        self._as(voyage, self.officer).action_submit()
        self.user.write({'mg_allowed_vessel_ids': [Command.clear()]})
        with self.assertRaises(AccessError):
            self._as(voyage, delegate).action_approve()
        self.assertEqual(voyage.approval_request_id.status, 'pending')
        self.assertFalse(voyage.approval_request_id.decision_ids)
        self.user.write({'mg_allowed_vessel_ids': [Command.set(self.a.ids)]})
        self._as(voyage, delegate).action_approve()
        self.assertEqual(voyage.state, 'approved')

    def test_source_and_child_default_destination_cannot_bypass_scope(self):
        start = fields.Datetime.now() + timedelta(days=200)
        voyage = self.env['mg.voyage'].create({'company_id': self.company.id, 'vessel_id': self.a.id,
            'origin_id': self.origin.id, 'destination_id': self.destination.id,
            'planned_start': start, 'planned_end': start + timedelta(days=1)})
        with self.assertRaises(AccessError):
            self._as(voyage).write({'vessel_id': self.b.id})
        self.assertEqual(voyage.vessel_id, self.a)
        self.assertEqual(voyage.approval_revision, 0)
        with self.assertRaises(AccessError):
            self._as(self.env['mg.voyage.event']).with_context(default_voyage_id=self.voyage.id).create({
                'company_id': self.company.id, 'name': 'Rejected event', 'event_type': 'other'})
        with self.assertRaises(AccessError):
            self._as(self.env['mg.vessel.hold']).create([
                {'vessel_id': self.a.id, 'code': 'BATCH-ALLOW', 'name': 'Allowed batch member', 'source_reference': 'Fixture'},
                {'vessel_id': self.b.id, 'code': 'BATCH-DENY', 'name': 'Excluded batch member', 'source_reference': 'Fixture'},
            ])

    def test_native_settings_admin_can_create_plain_user_without_maritime_acl(self):
        admin = new_test_user(self.env, login='sp02_plain_user_admin', groups='base.group_system',
            company_id=self.company.id, company_ids=[Command.set(self.company.ids)])
        self.assertFalse(admin.has_group('mg_logistics_core.group_logistics_user'))
        target = self.env['res.users'].with_user(admin).with_context(no_reset_password=True).create({
            'name': 'Plain native target', 'login': 'sp02_plain_native_target',
            'company_id': self.company.id, 'company_ids': [Command.set(self.company.ids)],
            'group_ids': [Command.set(self.env.ref('base.group_user').ids)]})
        self.assertTrue(target)
        self.assertFalse(target.sudo().mg_allowed_vessel_ids)


@tagged('post_install', '-at_install')
class TestVesselEvidenceHTTP(ScopeFixture, HttpCase):
    def test_hidden_vessel_evidence_download_is_denied(self):
        self.authenticate(self.user.login, self.user.login)
        response = self.url_open('/web/content/%s?download=true' % self.attachment.id)
        self.assertIn(response.status_code, (403, 404))
        self.assertNotIn(b'SP02 private test evidence', response.content)
