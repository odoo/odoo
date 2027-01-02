"""Dated, non-transitive approval delegation with independent activation."""
from math import isfinite

from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError


class Company(models.Model):
    _inherit = 'res.company'

    mg_delegation_revision = fields.Integer(default=0, readonly=True, copy=False)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('mg_delegation_revision'):
                raise AccessError(_('Delegation revision is server controlled.'))
            vals['mg_delegation_revision'] = 0
        return super().create(vals_list)

    def write(self, vals):
        if 'mg_delegation_revision' in vals:
            raise AccessError(_('Delegation revision is server controlled.'))
        return super().write(vals)

    def _mg_lock_delegations(self):
        self.check_access('read')
        if not self.env.user.has_group('mg_maritime_governance.group_governance_officer'):
            raise AccessError(_('Governance officer permission is required.'))
        self.lock_for_update()
        for company in self:
            # Narrow technical elevation: officers do not gain general company
            # configuration rights. Only a protected concurrency revision changes.
            super(Company, company.sudo()).write({
                'mg_delegation_revision': company.mg_delegation_revision + 1,
            })
        self.flush_recordset(['mg_delegation_revision'])


class ApprovalDelegation(models.Model):
    _name = 'mg.approval.delegation'
    _description = 'Temporary Approval Delegation'
    _inherit = 'mg.company.mixin'
    _order = 'date_start desc, id desc'

    name = fields.Char(required=True, default=lambda self: _('Temporary Delegation'))
    principal_id = fields.Many2one('res.users', required=True, ondelete='restrict')
    delegate_id = fields.Many2one('res.users', required=True, ondelete='restrict')
    date_start = fields.Datetime(required=True)
    date_end = fields.Datetime(required=True)
    model_id = fields.Many2one('ir.model', ondelete='cascade')
    policy_id = fields.Many2one('mg.approval.policy', check_company=True, ondelete='restrict')
    limit_enabled = fields.Boolean(help='When enabled, the configured limit is in company currency.')
    maximum_amount = fields.Monetary(default=0)
    state = fields.Selection([('draft', 'Draft'), ('active', 'Active'), ('revoked', 'Revoked')],
        default='draft', required=True, readonly=True, copy=False)
    requested_by_id = fields.Many2one('res.users', readonly=True, required=True, copy=False, ondelete='restrict')
    activated_by_id = fields.Many2one('res.users', readonly=True, copy=False, ondelete='restrict')
    activated_at = fields.Datetime(readonly=True, copy=False)
    revoked_by_id = fields.Many2one('res.users', readonly=True, copy=False, ondelete='restrict')
    revoked_at = fields.Datetime(readonly=True, copy=False)

    def _protected_fields(self):
        return {'state', 'requested_by_id', 'activated_by_id', 'activated_at', 'revoked_by_id', 'revoked_at'}

    def _check_officer(self):
        if not self.env.user.has_group('mg_maritime_governance.group_governance_officer'):
            raise AccessError(_('Only governance officers may configure or change delegation.'))

    @api.model_create_multi
    def create(self, vals_list):
        self._check_officer()
        for vals in vals_list:
            if (self._protected_fields() - {'state'}) & vals.keys() or vals.get('state', 'draft') != 'draft':
                raise AccessError(_('Create a draft delegation; activation is an independent workflow.'))
            vals.update(state='draft', requested_by_id=self.env.uid,
                activated_by_id=False, activated_at=False, revoked_by_id=False, revoked_at=False)
        records = super().create(vals_list)
        records._log_event('delegation_created')
        return records

    def write(self, vals):
        self._check_officer()
        if self._protected_fields() & vals.keys():
            raise AccessError(_('Delegation workflow fields are server controlled.'))
        self.check_access('write')
        self.lock_for_update()
        if any(record.state != 'draft' for record in self):
            raise UserError(_('Revoke and create a new delegation to change an activated grant.'))
        if 'company_id' in vals and any(record.company_id.id != vals['company_id'] for record in self):
            raise UserError(_('Create a new delegation instead of transferring its company.'))
        result = super().write(vals)
        self._log_event('delegation_draft_changed', ', '.join(sorted(vals)))
        return result

    @api.constrains('principal_id', 'delegate_id', 'date_start', 'date_end', 'company_id',
                    'limit_enabled', 'maximum_amount', 'model_id', 'policy_id')
    def _check_terms(self):
        for record in self:
            if record.principal_id == record.delegate_id:
                raise ValidationError(_('A user cannot delegate authority to themselves.'))
            if record.date_start >= record.date_end:
                raise ValidationError(_('Delegation end must follow its start.'))
            if not isfinite(record.maximum_amount) or record.maximum_amount < 0:
                raise ValidationError(_('Delegation limit must be finite and nonnegative.'))
            if record.model_id and record.policy_id and record.model_id != record.policy_id.model_id:
                raise ValidationError(_('Delegation model and policy model must agree.'))
            if record.policy_id and record.principal_id not in (record.policy_id.approver_ids | record.policy_id.emergency_approver_ids):
                raise ValidationError(_('The principal must belong to the configured policy route.'))
            for user in record.principal_id | record.delegate_id:
                if user.share or not user.active or record.company_id not in user.company_ids or not user.has_group('mg_logistics_core.group_logistics_user'):
                    raise ValidationError(_('Delegation parties must be active internal operations users authorized for the company.'))

    def _check_active_conflicts(self):
        self.ensure_one()
        others = self.search([
            ('id', '!=', self.id), ('company_id', '=', self.company_id.id), ('state', '=', 'active'),
            ('date_start', '<', self.date_end), ('date_end', '>', self.date_start),
        ])
        for other in others:
            if other.principal_id == self.delegate_id or other.delegate_id == self.principal_id:
                raise ValidationError(_('Delegation chains and cycles are prohibited during overlapping periods.'))
            if other.principal_id == self.principal_id and other.delegate_id == self.delegate_id:
                model_overlap = not (self.model_id and other.model_id and self.model_id != other.model_id)
                policy_overlap = not (self.policy_id and other.policy_id and self.policy_id != other.policy_id)
                if model_overlap and policy_overlap:
                    raise ValidationError(_('An overlapping delegation already grants this authority.'))

    def action_activate(self):
        self._check_officer()
        self.check_access('write')
        self.mapped('company_id')._mg_lock_delegations()
        self.lock_for_update()
        for record in self:
            if record.state != 'draft' or record.date_end <= fields.Datetime.now():
                raise UserError(_('Only a non-expired draft delegation can be activated.'))
            if self.env.user in (record.requested_by_id | record.principal_id | record.delegate_id):
                raise AccessError(_('Activation requires an officer independent of the requester and both delegation parties.'))
            record._check_terms()
            record._check_active_conflicts()
            super(ApprovalDelegation, record).write({
                'state': 'active', 'activated_by_id': self.env.uid, 'activated_at': fields.Datetime.now(),
            })
            record._log_event('delegation_activated')
        return True

    def action_revoke(self):
        self._check_officer()
        self.check_access('write')
        self.mapped('company_id')._mg_lock_delegations()
        self.lock_for_update()
        if any(record.state != 'active' for record in self):
            raise UserError(_('Only an active delegation can be revoked.'))
        result = super().write({'state': 'revoked', 'revoked_by_id': self.env.uid,
                                'revoked_at': fields.Datetime.now()})
        self._log_event('delegation_revoked')
        return result

    def _eligible_for(self, principal, document, effective_amount, policy):
        """Return the current actor's unique live grant; never follow a chain.

        The approval engine supplies an unvoted route principal and amount in
        company currency. Its one-actor/one-principal vote constraints remain
        authoritative; a grant alone does not confer access to the document.
        """
        principal.ensure_one()
        document.ensure_one()
        policy.ensure_one()
        document.check_access('write')
        if not isfinite(effective_amount) or effective_amount < 0:
            raise ValidationError(_('Approval exposure must be finite and nonnegative.'))
        now = fields.Datetime.now()
        grants = self.search([
            ('state', '=', 'active'), ('company_id', '=', document.company_id.id),
            ('principal_id', '=', principal.id), ('delegate_id', '=', self.env.uid),
            ('date_start', '<=', now), ('date_end', '>', now),
            '|', ('model_id', '=', False), ('model_id', '=', self.env['ir.model']._get_id(document._name)),
            '|', ('policy_id', '=', False), ('policy_id', '=', policy.id),
        ])
        if grants:
            grants.lock_for_update()
            grants.invalidate_recordset(['state', 'date_start', 'date_end'])
        eligible = self.browse()
        for grant in grants:
            grant._check_terms()
            if grant.state == 'active' and grant.date_start <= now < grant.date_end:
                if not grant.limit_enabled or effective_amount <= grant.maximum_amount:
                    eligible |= grant
        if len(eligible) > 1:
            raise UserError(_('Delegation authority is ambiguous; independent configuration review is required.'))
        return eligible

    @api.ondelete(at_uninstall=False)
    def _protect_activated_grants(self):
        if any(record.state != 'draft' for record in self):
            raise UserError(_('Activated delegation history cannot be deleted.'))
