from datetime import timedelta
from math import isfinite
from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError


class ApprovalPolicy(models.Model):
    _name = 'mg.approval.policy'
    _inherit = ['mg.company.mixin']
    _description = 'Explicit Company Approval Policy'
    _order = 'sequence, id'

    name = fields.Char(required=True)
    active = fields.Boolean(default=True)
    sequence = fields.Integer(default=10)
    model_id = fields.Many2one('ir.model', required=True, ondelete='cascade')
    minimum_amount = fields.Monetary(required=True)
    maximum_amount = fields.Monetary(default=0, help='Zero means no upper bound.')
    approver_ids = fields.Many2many('res.users', string='Authorized Approvers', required=True)
    quorum = fields.Integer(required=True, default=1)
    sequential = fields.Boolean(help='Approvals follow user ID order; all selected approvers are required.')
    valid_days = fields.Integer(required=True, default=7)

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        records._log_event('approval_policy_created')
        return records

    def write(self, vals):
        result = super().write(vals)
        self._log_event('approval_policy_changed', ', '.join(sorted(vals)))
        return result

    @api.constrains('minimum_amount', 'maximum_amount', 'approver_ids', 'quorum', 'valid_days', 'company_id', 'sequential')
    def _check_policy(self):
        for rec in self:
            if not all(isfinite(v) for v in (rec.minimum_amount, rec.maximum_amount)) or rec.minimum_amount < 0 or (rec.maximum_amount and rec.maximum_amount < rec.minimum_amount):
                raise ValidationError(_('Invalid approval amount range.'))
            if not rec.approver_ids or not 1 <= rec.quorum <= len(rec.approver_ids) or rec.valid_days < 1:
                raise ValidationError(_('Select approvers, a valid quorum and positive validity period.'))
            if rec.sequential and rec.quorum != len(rec.approver_ids):
                raise ValidationError(_('Sequential policies require every approver.'))
            for user in rec.approver_ids:
                if user.share or rec.company_id not in user.company_ids or not user.has_group('mg_logistics_core.group_logistics_user'):
                    raise ValidationError(_('Approvers must be internal logistics users authorized for the company.'))


class ApprovalMixin(models.AbstractModel):
    _name = 'mg.approval.mixin'
    _inherit = ['mg.company.mixin', 'mail.thread', 'mail.activity.mixin']
    _description = 'Server-enforced Versioned Approval'

    name = fields.Char(required=True, default='New', copy=False, tracking=True)
    amount = fields.Monetary(tracking=True)
    currency_id = fields.Many2one('res.currency', related=False, required=True,
                                 default=lambda self: self.env.company.currency_id)
    partner_id = fields.Many2one('res.partner', check_company=True, tracking=True)
    state = fields.Selection([('draft', 'Draft'), ('pending', 'Pending Approval'),
        ('approved', 'Approved'), ('rejected', 'Rejected'), ('cancelled', 'Cancelled')],
        default='draft', required=True, copy=False, tracking=True)
    approval_policy_id = fields.Many2one('mg.approval.policy', readonly=True, copy=False,
                                        check_company=True, ondelete='restrict')
    approval_revision = fields.Integer(default=0, readonly=True, copy=False)
    approval_valid = fields.Boolean(default=False, readonly=True, copy=False)
    approval_deadline = fields.Datetime(readonly=True, copy=False)
    approval_approver_ids = fields.Many2many('res.users', string='Approval Route', readonly=True, copy=False)
    approval_vote_user_ids = fields.Json(default=list, readonly=True, copy=False)
    approval_voter_ids = fields.Many2many('res.users', string='Approved By', compute='_compute_approval_voters')

    @api.depends('approval_vote_user_ids')
    def _compute_approval_voters(self):
        for rec in self:
            rec.approval_voter_ids = self.env['res.users'].browse(rec.approval_vote_user_ids or [])
    approval_quorum = fields.Integer(readonly=True, copy=False)
    approval_sequential = fields.Boolean(readonly=True, copy=False)

    @api.constrains('amount')
    def _check_approval_amount(self):
        if any(not isfinite(rec.amount) or rec.amount < 0 for rec in self):
            raise ValidationError(_('Document amount must be finite and nonnegative.'))

    def _approval_protected_fields(self):
        return {'state', 'approval_policy_id', 'approval_revision', 'approval_valid',
                'approval_deadline', 'approval_approver_ids', 'approval_voter_ids', 'approval_vote_user_ids',
                'approval_quorum', 'approval_sequential'}

    def _approval_material_fields(self):
        return {'amount', 'currency_id', 'partner_id', 'company_id'}

    def _approval_submit_states(self):
        return {'draft', 'rejected'}

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if (set(vals) & (self._approval_protected_fields() - {'state'})) or vals.get('state', 'draft') != 'draft':
                raise AccessError(_('Create the document in draft; use workflow actions.'))
            if vals.get('name', 'New') == 'New':
                company = self.env['res.company'].browse(vals.get('company_id') or self.env.company.id)
                vals['name'] = self.env['ir.sequence'].with_company(company).next_by_code('mg.logistics.document') or 'New'
        # Explicit values override untrusted RPC/import context default_* keys.
        for vals in vals_list:
            vals.update({'state': 'draft', 'approval_policy_id': False,
                'approval_revision': 0, 'approval_valid': False,
                'approval_deadline': False, 'approval_approver_ids': [(5, 0, 0)],
                'approval_vote_user_ids': [], 'approval_quorum': 0,
                'approval_sequential': False})
        return super().create(vals_list)

    def write(self, vals):
        if set(vals) & self._approval_protected_fields():
            raise AccessError(_('Workflow and approval fields can only be changed by authorized actions.'))
        if set(vals) & self._approval_material_fields():
            self.check_access('write')
            self.lock_for_update()
            for rec in self:
                if rec.approval_policy_id:
                    super(ApprovalMixin, rec).write({
                        'state': 'draft', 'approval_valid': False,
                        'approval_revision': rec.approval_revision + 1,
                        'approval_policy_id': False, 'approval_vote_user_ids': [],
                        'approval_approver_ids': [(5, 0, 0)], 'approval_deadline': False})
                    rec._log_event('approval_invalidated', 'Material document fields changed.')
        return super().write(vals)

    def _transition(self, new_state, allowed_from):
        self.check_access('write')
        self.lock_for_update()
        for rec in self:
            if rec.state not in allowed_from:
                raise UserError(_('This workflow transition is not allowed from the current state.'))
        values = {'state': new_state}
        if new_state in ('draft', 'cancelled', 'rejected'):
            values['approval_valid'] = False
        result = super().write(values)
        self._log_event('state', new_state)
        return result

    def action_submit(self):
        self.check_access('write')
        self.lock_for_update()
        for rec in self:
            if rec.state not in rec._approval_submit_states() or rec.amount < 0:
                raise UserError(_('Only eligible drafts with a nonnegative amount can be submitted.'))
            converted = rec.currency_id._convert(rec.amount, rec.company_id.currency_id,
                                                  rec.company_id, fields.Date.context_today(rec))
            policies = self.env['mg.approval.policy'].search([
                ('company_id', '=', rec.company_id.id), ('model_id', '=', self.env['ir.model']._get_id(rec._name)),
                ('minimum_amount', '<=', converted), '|', '|',
                ('maximum_amount', '=', False), ('maximum_amount', '=', 0),
                ('maximum_amount', '>=', converted)])
            if len(policies) != 1:
                raise UserError(_('Exactly one explicit approval policy must match this company, document and amount.'))
            policy = policies[0]
            if rec.create_uid in policy.approver_ids and len(policy.approver_ids - rec.create_uid) < policy.quorum:
                raise UserError(_('The policy cannot meet quorum without self-approval. Configure independent approvers.'))
            super(ApprovalMixin, rec).write({
                'state': 'pending', 'approval_policy_id': policy.id,
                'approval_revision': rec.approval_revision + 1,
                'approval_valid': False, 'approval_vote_user_ids': [],
                'approval_approver_ids': [(6, 0, policy.approver_ids.ids)],
                'approval_quorum': policy.quorum, 'approval_sequential': policy.sequential,
                'approval_deadline': fields.Datetime.now() + timedelta(days=policy.valid_days),
            })
            rec._log_event('approval_submitted', 'Revision %s' % rec.approval_revision)
        return True

    def _check_approver(self):
        self.ensure_one()
        self.check_access('write')
        if self.state != 'pending' or not self.approval_deadline or self.approval_deadline < fields.Datetime.now():
            raise UserError(_('There is no unexpired pending approval.'))
        user = self.env.user
        if user == self.create_uid or user.partner_id == self.partner_id:
            raise AccessError(_('Self-approval and beneficiary approval are prohibited.'))
        if user not in self.approval_approver_ids or user in self.approval_voter_ids:
            raise AccessError(_('You are not an eligible remaining approver.'))
        if self.approval_sequential:
            remaining = (self.approval_approver_ids - self.approval_voter_ids).sorted('id')
            if user != remaining[:1]:
                raise AccessError(_('An earlier sequential approval is required.'))

    def action_approve(self):
        self.check_access('write')
        self.lock_for_update()
        for rec in self:
            rec._check_approver()
            votes = rec.approval_voter_ids | self.env.user
            valid = len(votes) >= rec.approval_quorum
            super(ApprovalMixin, rec).write({
                'approval_vote_user_ids': votes.ids, 'approval_valid': valid,
                'state': 'approved' if valid else 'pending'})
            rec._log_event('approval_granted', 'Revision %s; quorum reached: %s' % (rec.approval_revision, valid))
        return True

    def action_reject(self):
        self.check_access('write')
        self.lock_for_update()
        for rec in self:
            rec._check_approver()
            super(ApprovalMixin, rec).write({'state': 'rejected', 'approval_valid': False})
            rec._log_event('approval_rejected', 'Revision %s' % rec.approval_revision)
        return True

    def action_reset_approval(self):
        self._transition('draft', {'pending', 'rejected', 'cancelled'})
        return True

    def action_cancel(self):
        return self._transition('cancelled', {'draft', 'pending', 'approved', 'rejected'})

    def _approval_is_valid(self):
        self.ensure_one()
        return bool(self.state not in ('draft', 'pending', 'rejected', 'cancelled') and
                    self.approval_valid and self.approval_deadline and
                    self.approval_deadline >= fields.Datetime.now())

    def _require_approved(self):
        for rec in self:
            if not rec._approval_is_valid():
                raise UserError(_('A current, independent approval is required.'))

    @api.ondelete(at_uninstall=False)
    def _prevent_approved_delete(self):
        if any(rec.state != 'draft' or rec.approval_revision for rec in self):
            raise UserError(_('Archive operational documents; approval history cannot be deleted.'))
