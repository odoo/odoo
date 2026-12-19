"""Versioned company approval policy; historical snapshots never follow edits."""
from datetime import timedelta
from hashlib import sha256
import json
from math import isfinite

from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError


POLICY_PARAMETERS = (
    'name', 'active', 'sequence', 'company_id', 'model_id', 'minimum_amount',
    'maximum_amount', 'approver_ids', 'quorum', 'sequential', 'valid_days',
    'effective_from', 'effective_until', 'department_id', 'vessel_id', 'voyage_id',
    'budget_reference', 'risk_level', 'approval_mode', 'emergency_enabled',
    'emergency_approver_ids', 'emergency_quorum', 'escalation_after_hours',
    'escalation_user_ids', 'anti_split_hours',
)


class ApprovalPolicy(models.Model):
    _inherit = 'mg.approval.policy'

    governance_revision = fields.Integer(default=1, readonly=True, copy=False)
    current_version_id = fields.Many2one('mg.approval.policy.version', readonly=True,
        copy=False, check_company=True, ondelete='restrict')
    version_ids = fields.One2many('mg.approval.policy.version', 'policy_id',
        readonly=True, copy=False)
    effective_from = fields.Date()
    effective_until = fields.Date()
    department_id = fields.Many2one('hr.department', check_company=True, ondelete='restrict')
    vessel_id = fields.Many2one('mg.vessel', check_company=True, ondelete='restrict')
    voyage_id = fields.Many2one('mg.voyage', check_company=True, ondelete='restrict')
    budget_reference = fields.Char(help='Optional explicit budget scope key; not a budget balance.')
    risk_level = fields.Selection([('low', 'Low'), ('normal', 'Normal'), ('high', 'High')],
        help='Empty means every recorded risk level. Classification must be independently governed.')
    approval_mode = fields.Selection([
        ('quorum', 'Parallel / Quorum'), ('sequential', 'Sequential'),
        ('exclusive', 'Exclusive — One Approver'),
    ], default='quorum', required=True,
        help='The retained Sequential checkbox still enables sequential approval for older policies.')
    emergency_enabled = fields.Boolean()
    emergency_approver_ids = fields.Many2many('res.users', 'mg_policy_emergency_user_rel',
        'policy_id', 'user_id', string='Emergency Route Approvers')
    emergency_quorum = fields.Integer(default=1)
    escalation_after_hours = fields.Float(default=0,
        help='Zero disables escalation. Escalation notifies configured reviewers; it never grants approval.')
    escalation_user_ids = fields.Many2many('res.users', 'mg_policy_escalation_user_rel',
        'policy_id', 'user_id', string='Escalation Reviewers')
    anti_split_hours = fields.Float(default=0,
        help='Configured aggregation window for related beneficiary requests; zero disables it.')

    def _governance_protected_fields(self):
        return {'governance_revision', 'current_version_id', 'version_ids'}

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if self._governance_protected_fields() & vals.keys():
                raise AccessError(_('Policy version fields are server controlled.'))
            # Context default_* keys cannot manufacture a historical revision.
            vals.update(governance_revision=1, current_version_id=False, version_ids=[])
        records = super().create(vals_list)
        for record in records:
            record._record_governance_version()
        return records

    def write(self, vals):
        if self._governance_protected_fields() & vals.keys():
            raise AccessError(_('Policy version fields are server controlled.'))
        self.check_access('write')
        self.lock_for_update()
        if 'company_id' in vals and any(record.company_id.id != vals['company_id'] for record in self):
            raise UserError(_('Create a new policy instead of transferring its company and history.'))
        material = bool(set(POLICY_PARAMETERS) & vals.keys())
        if material:
            # Policies retained from before SP02 get a baseline before first edit.
            for record in self.filtered(lambda rec: not rec.current_version_id):
                record._record_governance_version()
        result = super().write(vals)
        if material:
            for record in self:
                super(ApprovalPolicy, record).write({
                    'governance_revision': (record.governance_revision or 1) + 1,
                })
                record._record_governance_version()
        return result

    def _governance_snapshot(self):
        """Pure read; callers lock the policy before binding it to a request.

        The first SP02 edit backfills older policy revision1. Reading a retained
        policy never requires elevated write access or changes its state.
        """
        self.ensure_one()
        self.check_access('read')
        values = {}
        for name in POLICY_PARAMETERS:
            field = self._fields[name]
            value = self[name]
            if field.type == 'many2one':
                value = value.id or False
            elif field.type in ('one2many', 'many2many'):
                value = sorted(value.ids)
            elif field.type == 'date':
                value = fields.Date.to_string(value) if value else False
            values[name] = value
        values.update({
            'policy_id': self.id,
            'revision': self.governance_revision or 1,
            'currency_id': self.company_id.currency_id.id,
            'mode': 'sequential' if self.sequential else self.approval_mode,
        })
        return values

    def _record_governance_version(self):
        self.ensure_one()
        self.check_access('read')
        snapshot = self._governance_snapshot()
        # Narrow append-only elevation: policy ACLs were checked by the caller;
        # only this policy's normalized parameters and actor ID are persisted.
        version = self.env['mg.approval.policy.version'].sudo()._append({
            'company_id': self.company_id.id, 'policy_id': self.id,
            'revision': self.governance_revision or 1,
            'snapshot': snapshot, 'actor_id': self.env.uid,
            'vessel_id': self.vessel_id.id, 'voyage_id': self.voyage_id.id,
        })
        super(ApprovalPolicy, self).write({'current_version_id': version.id})
        self._log_event('approval_policy_version', 'Revision %s; %s' % (
            self.governance_revision or 1, version.digest))

    @api.constrains('effective_from', 'effective_until', 'department_id', 'vessel_id',
        'voyage_id', 'company_id', 'approval_mode', 'quorum', 'sequential', 'approver_ids',
        'emergency_enabled', 'emergency_approver_ids', 'emergency_quorum',
        'escalation_after_hours', 'escalation_user_ids', 'anti_split_hours', 'valid_days')
    def _check_governance_policy(self):
        for record in self:
            if record.effective_from and record.effective_until and record.effective_until < record.effective_from:
                raise ValidationError(_('Policy effective end cannot precede its start.'))
            if record.voyage_id and record.vessel_id and record.voyage_id.vessel_id != record.vessel_id:
                raise ValidationError(_('Policy voyage must belong to the selected vessel.'))
            if record.department_id.company_id and record.department_id.company_id != record.company_id:
                raise ValidationError(_('Policy department must belong to the policy company.'))
            if not all(isfinite(value) and value >= 0 for value in
                       (record.escalation_after_hours, record.anti_split_hours)):
                raise ValidationError(_('Escalation and aggregation hours must be finite and nonnegative.'))
            try:
                fields.Datetime.now() + timedelta(days=record.valid_days)
                fields.Datetime.now() + timedelta(hours=max(record.escalation_after_hours, record.anti_split_hours))
            except (OverflowError, ValueError) as exc:
                raise ValidationError(_('Policy time settings must produce valid calendar dates.')) from exc
            if record.approval_mode == 'exclusive' and (record.quorum != 1 or record.sequential):
                raise ValidationError(_('Exclusive approval requires quorum1 and cannot be sequential.'))
            if record.approval_mode == 'sequential' and record.quorum != len(record.approver_ids):
                raise ValidationError(_('Sequential approval requires all selected approvers.'))
            if record.emergency_enabled and not 1 <= record.emergency_quorum <= len(record.emergency_approver_ids):
                raise ValidationError(_('An emergency route needs its own approvers and a valid quorum.'))
            if record.escalation_after_hours and not record.escalation_user_ids:
                raise ValidationError(_('Configure reviewers when escalation is enabled.'))
            users = record.approver_ids | record.emergency_approver_ids | record.escalation_user_ids
            for user in users:
                if not user.active or user.share or record.company_id not in user.company_ids or not user.has_group('mg_logistics_core.group_logistics_user'):
                    raise ValidationError(_('Every route/reviewer user must be active, internal, and authorized for this company and operations.'))


class ApprovalPolicyVersion(models.Model):
    _name = 'mg.approval.policy.version'
    _description = 'Immutable Approval Policy Version'
    _inherit = 'mg.company.mixin'
    _order = 'policy_id, revision desc, id desc'
    _rec_name = 'digest'

    policy_id = fields.Many2one('mg.approval.policy', required=True, ondelete='restrict', check_company=True)
    revision = fields.Integer(required=True)
    snapshot = fields.Json(required=True)
    digest = fields.Char(required=True, index=True)
    actor_id = fields.Many2one('res.users', required=True, ondelete='restrict')
    vessel_id = fields.Many2one('mg.vessel', ondelete='restrict', check_company=True)
    voyage_id = fields.Many2one('mg.voyage', ondelete='restrict', check_company=True)
    _revision_unique = models.Constraint('UNIQUE(policy_id, revision)', 'This policy revision already exists.')

    @api.model_create_multi
    def create(self, vals_list):
        raise AccessError(_('Policy versions are appended only by the policy workflow.'))

    def _append(self, vals):
        if not self.env.su:
            raise AccessError(_('Only the server policy workflow may append a version.'))
        vals = dict(vals)
        vals['digest'] = sha256(json.dumps(vals['snapshot'], sort_keys=True,
            separators=(',', ':'), ensure_ascii=False, allow_nan=False).encode()).hexdigest()
        return super().create(vals)

    def write(self, vals):
        raise AccessError(_('Policy versions cannot be changed.'))

    @api.ondelete(at_uninstall=False)
    def _protect_version_history(self):
        raise AccessError(_('Policy versions cannot be deleted.'))
