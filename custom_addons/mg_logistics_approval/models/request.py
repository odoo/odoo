import hashlib
import json

from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False)


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


class ApprovalRequest(models.Model):
    _name = 'mg.approval.request'
    _inherit = 'mg.company.mixin'
    _description = 'Immutable Approval Submission and Decision History'
    _order = 'id desc'

    name = fields.Char(required=True)
    source_model = fields.Char(required=True, index=True)
    source_id = fields.Integer(required=True, index=True)
    source_vessel_id = fields.Integer(index=True)
    revision = fields.Integer(required=True)
    requested_by_id = fields.Many2one('res.users', required=True, ondelete='restrict')
    beneficiary_id = fields.Many2one('res.partner', ondelete='restrict')
    policy_id = fields.Many2one('mg.approval.policy', required=True, ondelete='restrict', check_company=True)
    policy_revision = fields.Integer()
    snapshot = fields.Json(required=True)
    snapshot_hash = fields.Char(required=True, index=True)
    policy_snapshot = fields.Json(required=True)
    policy_hash = fields.Char(required=True)
    route = fields.Json(required=True)
    quorum = fields.Integer(required=True)
    mode = fields.Selection([('quorum', 'Parallel / Quorum'), ('sequential', 'Sequential'),
                             ('exclusive', 'Exclusive')], required=True)
    amount_company = fields.Monetary(required=True)
    effective_amount = fields.Monetary(required=True, groups='mg_logistics_core.group_logistics_manager')
    deadline = fields.Datetime(required=True)
    escalation_due = fields.Datetime()
    escalated_at = fields.Datetime()
    emergency = fields.Boolean()
    emergency_reason = fields.Text()
    status = fields.Selection([('pending', 'Pending'), ('approved', 'Approved'),
        ('rejected', 'Rejected'), ('invalidated', 'Invalidated'), ('expired', 'Expired')],
        required=True, default='pending', index=True)
    decision_ids = fields.One2many('mg.approval.decision', 'request_id')
    _source_revision_unique = models.Constraint('unique(source_model, source_id, revision)',
                                                 'This approval revision already exists.')

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su:
            raise AccessError(_('Approval submissions are created only by document workflows.'))
        return super().create(vals_list)

    def write(self, vals):
        raise AccessError(_('Approval submissions are immutable.'))

    @api.ondelete(at_uninstall=False)
    def _protect_history(self):
        raise AccessError(_('Approval history cannot be deleted.'))

    @api.model
    def _capture(self, source, values):
        source.ensure_one()
        source.check_access('write')
        # Narrow elevation: typed append only, after parent authorization. The
        # public create/write/delete endpoints never confer this capability.
        record = self.sudo().create(dict(values, company_id=source.company_id.id,
            source_model=source._name, source_id=source.id,
            source_vessel_id=source.vessel_id.id if 'vessel_id' in source._fields else False,
            requested_by_id=self.env.uid, beneficiary_id=source.partner_id.id,
            name=source.name))
        return self.browse(record.id)

    def _source(self, operation='read'):
        self.ensure_one()
        if self.source_model not in self.env:
            raise UserError(_('The approval source model is unavailable.'))
        source = self.env[self.source_model].browse(self.source_id).exists()
        if not source or 'approval_request_id' not in source._fields:
            raise UserError(_('The approval source is unavailable.'))
        source.check_access(operation)
        return source

    def _set_status(self, status):
        self._source('write')
        super(ApprovalRequest, self.sudo()).write({'status': status})

    def _invalidate(self):
        for request in self:
            if request.status in ('pending', 'approved'):
                request._set_status('invalidated')

    def _assert_current(self, source):
        self.ensure_one()
        self.check_access('read')
        if source.approval_request_id != self or source.approval_revision != self.revision:
            raise UserError(_('This approval revision is no longer current.'))
        if self.status not in ('pending', 'approved') or self.deadline < fields.Datetime.now():
            raise UserError(_('This approval is revoked, expired or no longer pending.'))
        if digest(source._approval_material_payload()) != self.snapshot_hash:
            raise UserError(_('Document contents changed. Reset and resubmit for approval.'))
        policy = self.policy_id
        if not policy.active or not source._approval_policy_applies(policy) or digest(source._approval_policy_snapshot(policy)) != self.policy_hash:
            raise UserError(_('The approval policy changed. Reset and resubmit under the current policy.'))

    def _effective_amount(self):
        self._source('write')
        return self.sudo().effective_amount

    def action_open_source(self):
        self.ensure_one()
        source = self._source()
        return {'type': 'ir.actions.act_window', 'res_model': source._name, 'res_id': source.id,
                'view_mode': 'form', 'views': [(False, 'form')], 'target': 'current'}

    def action_escalate(self):
        if not self.env.ref('mg_maritime_governance.group_governance_officer', raise_if_not_found=False) or not self.env.user.has_group('mg_maritime_governance.group_governance_officer'):
            raise AccessError(_('A governance officer must request escalation.'))
        for request in self:
            request._escalate()
        return True

    def _escalate(self):
        self.ensure_one()
        source = self._source('write')
        self.lock_for_update()
        self._assert_current(source)
        if self.status != 'pending' or not self.escalation_due or self.escalation_due > fields.Datetime.now() or self.escalated_at:
            raise UserError(_('This submission is not due for escalation.'))
        users = self.env['res.users'].browse(self.policy_snapshot.get('escalation_user_ids', [])).exists()
        for user in users:
            if user.active and not user.share and source.company_id in user.company_ids:
                source.activity_schedule('mail.mail_activity_data_todo', user_id=user.id,
                    summary=_('Approval escalation'), note=_('Review the overdue approval submission.'))
        super(ApprovalRequest, self.sudo()).write({'escalated_at': fields.Datetime.now()})
        source._log_event('approval_escalated', 'Request %s; approval authority unchanged.' % self.id)

    @api.model
    def _cron_escalate(self):
        expired = self.search([('status', 'in', ['pending', 'approved']), ('deadline', '<', fields.Datetime.now())], limit=100)
        for request in expired:
            request._set_status('expired')
        due = self.search([('status', '=', 'pending'), ('escalated_at', '=', False),
                           ('escalation_due', '<=', fields.Datetime.now()),
                           ('escalation_due', '!=', False)], limit=100)
        for request in due:
            try:
                with self.env.cr.savepoint():
                    request._escalate()
            except (UserError, AccessError):
                # Revoked/expired/restricted sources cannot block other alerts.
                continue


class ApprovalDecision(models.Model):
    _name = 'mg.approval.decision'
    _description = 'Append-only Approval Decision'
    _order = 'id'
    _check_company_auto = True

    request_id = fields.Many2one('mg.approval.request', required=True, ondelete='restrict', index=True)
    company_id = fields.Many2one(related='request_id.company_id', store=True)
    principal_id = fields.Many2one('res.users', required=True, ondelete='restrict')
    actor_id = fields.Many2one('res.users', required=True, ondelete='restrict')
    delegation_id = fields.Integer(help='Original scoped delegation reference; zero for a direct decision.')
    delegation_snapshot = fields.Json()
    decision = fields.Selection([('approve', 'Approve'), ('reject', 'Reject')], required=True)
    _principal_unique = models.Constraint('unique(request_id, principal_id)', 'A principal has already decided.')
    _actor_unique = models.Constraint('unique(request_id, actor_id)', 'One person cannot occupy multiple approval seats.')

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su:
            raise AccessError(_('Decisions can only be appended by authorized document actions.'))
        return super().create(vals_list)

    def write(self, vals):
        raise AccessError(_('Approval decisions cannot be edited.'))

    @api.ondelete(at_uninstall=False)
    def _protect_decision(self):
        raise AccessError(_('Approval decisions cannot be deleted.'))

    @api.model
    def _record(self, source, principal, decision, delegation=None):
        source.check_access('write')
        request = source.approval_request_id
        request._assert_current(source)
        values = {'request_id': request.id, 'principal_id': principal.id,
                  'actor_id': self.env.uid, 'decision': decision,
                  'delegation_id': delegation.id if delegation else False}
        if delegation:
            values['delegation_snapshot'] = {'principal_id': principal.id, 'delegate_id': self.env.uid,
                'grant_id': delegation.id, 'date_start': fields.Datetime.to_string(delegation.date_start),
                'date_end': fields.Datetime.to_string(delegation.date_end)}
        # The caller resolves authority and conflict checks under a document lock.
        return self.browse(self.sudo().create(values).id)
