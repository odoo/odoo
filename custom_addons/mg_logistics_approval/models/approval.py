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
    approval_content_revision = fields.Integer(default=0, readonly=True, copy=False)
    approval_valid = fields.Boolean(default=False, readonly=True, copy=False)
    approval_deadline = fields.Datetime(readonly=True, copy=False)
    approval_approver_ids = fields.Many2many('res.users', string='Approval Route', readonly=True, copy=False)
    approval_vote_user_ids = fields.Json(default=list, readonly=True, copy=False)
    approval_voter_ids = fields.Many2many('res.users', string='Approved By', compute='_compute_approval_voters')
    approval_quorum = fields.Integer(readonly=True, copy=False)
    approval_sequential = fields.Boolean(readonly=True, copy=False)
    approval_request_id = fields.Many2one('mg.approval.request', readonly=True, copy=False,
                                         check_company=True, ondelete='restrict')
    approval_snapshot = fields.Json(readonly=True, copy=False)
    approval_snapshot_hash = fields.Char(readonly=True, copy=False)
    approval_emergency_reason = fields.Text(copy=False)
    approval_resume_state = fields.Char(readonly=True, copy=False)

    @api.depends('approval_vote_user_ids')
    def _compute_approval_voters(self):
        for rec in self:
            rec.approval_voter_ids = self.env['res.users'].browse(rec.approval_vote_user_ids or [])

    @api.constrains('amount')
    def _check_approval_amount(self):
        if any(not isfinite(rec.amount) or rec.amount < 0 for rec in self):
            raise ValidationError(_('Document amount must be finite and nonnegative.'))

    def _approval_protected_fields(self):
        return {'state', 'approval_policy_id', 'approval_revision', 'approval_valid',
                'approval_deadline', 'approval_approver_ids', 'approval_voter_ids', 'approval_vote_user_ids',
                'approval_quorum', 'approval_sequential', 'approval_content_revision',
                'approval_request_id', 'approval_snapshot', 'approval_snapshot_hash', 'approval_resume_state'}

    def _approval_material_fields(self):
        return {'amount', 'currency_id', 'partner_id', 'company_id', 'approval_emergency_reason'}

    def _approval_child_fields(self, field_name):
        return {'name', 'product_id', 'quantity', 'uom_id', 'unit_weight_kg',
                'unit_volume_m3', 'amount', 'price_unit', 'currency_id', 'company_id'}

    def _approval_material_payload(self):
        self.ensure_one()
        self = self.with_context(lang=False)
        def scalar(record, name):
            value = record[name]
            field = record._fields[name]
            if field.type == 'many2one':
                return value.id or False
            if field.type in ('date', 'datetime'):
                return value.isoformat() if value else False
            return value
        result = {}
        for name in sorted(self._approval_material_fields()):
            if name not in self._fields:
                continue
            field = self._fields[name]
            if field.type in ('one2many', 'many2many'):
                children = self[name].sorted('id')
                names = sorted(n for n in self._approval_child_fields(name) if n in children._fields
                               and children._fields[n].type not in ('one2many', 'many2many', 'binary'))
                result[name] = [dict({'id': child.id}, **{n: scalar(child, n) for n in names}) for child in children]
            else:
                result[name] = scalar(self, name)
        return result

    def _approval_submit_states(self):
        return {'draft', 'rejected'}

    def _approval_policy_snapshot(self, policy):
        if hasattr(policy, '_governance_snapshot'):
            return policy._governance_snapshot()
        return {'id': policy.id, 'name': policy.name, 'active': policy.active,
                'company_id': policy.company_id.id, 'model_id': policy.model_id.id,
                'minimum_amount': policy.minimum_amount, 'maximum_amount': policy.maximum_amount,
                'approver_ids': sorted(policy.approver_ids.ids), 'quorum': policy.quorum,
                'mode': 'sequential' if policy.sequential else 'quorum', 'valid_days': policy.valid_days}

    def _approval_policy_applies(self, policy):
        today = fields.Date.today()
        if 'effective_from' in policy._fields and policy.effective_from and policy.effective_from > today:
            return False
        if 'effective_until' in policy._fields and policy.effective_until and policy.effective_until < today:
            return False
        comparisons = {'department_id': 'approval_department_id', 'vessel_id': 'vessel_id',
                       'voyage_id': 'approval_voyage_id', 'budget_reference': 'approval_budget_reference',
                       'risk_level': 'approval_risk_level'}
        for policy_field, source_field in comparisons.items():
            if policy_field not in policy._fields or not policy[policy_field]:
                continue
            wanted = policy[policy_field]
            actual = self[source_field] if source_field in self._fields else False
            if policy_field == 'voyage_id' and self._name == 'mg.voyage':
                actual = self
            if wanted != actual:
                return False
        return True

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if (set(vals) & (self._approval_protected_fields() - {'state'})) or vals.get('state', 'draft') != 'draft':
                raise AccessError(_('Create the document in draft; use workflow actions.'))
            if vals.get('name', 'New') == 'New':
                company = self.env['res.company'].browse(vals.get('company_id') or self.env.company.id)
                vals['name'] = self.env['ir.sequence'].with_company(company).next_by_code('mg.logistics.document') or 'New'
            # Untrusted default_* context cannot initialize approval authority.
            vals.update({'state': 'draft', 'approval_policy_id': False, 'approval_revision': 0,
                'approval_content_revision': 0, 'approval_valid': False, 'approval_deadline': False,
                'approval_approver_ids': [(5, 0, 0)], 'approval_vote_user_ids': [],
                'approval_quorum': 0, 'approval_sequential': False, 'approval_request_id': False,
                'approval_snapshot': False, 'approval_snapshot_hash': False, 'approval_resume_state': False})
        return super().create(vals_list)

    def _invalidate_current_approval(self):
        for rec in self:
            if rec.approval_request_id:
                rec.approval_request_id._invalidate()

    def _approval_touch_content(self):
        self.check_access('write')
        self.lock_for_update()
        for rec in self:
            super(ApprovalMixin, rec).write({'approval_content_revision': rec.approval_content_revision + 1})

    def write(self, vals):
        if set(vals) & self._approval_protected_fields():
            raise AccessError(_('Workflow and approval fields can only be changed by authorized actions.'))
        if set(vals) & self._approval_material_fields():
            self.check_access('write')
            self.lock_for_update()
            for rec in self:
                if rec.approval_policy_id:
                    rec._invalidate_current_approval()
                    super(ApprovalMixin, rec).write({'state': 'draft', 'approval_valid': False,
                        'approval_revision': rec.approval_revision + 1, 'approval_policy_id': False,
                        'approval_vote_user_ids': [], 'approval_approver_ids': [(5, 0, 0)],
                        'approval_deadline': False, 'approval_request_id': False,
                        'approval_snapshot': False, 'approval_snapshot_hash': False, 'approval_resume_state': False})
                    rec._log_event('approval_invalidated', 'Material document fields changed.')
        return super().write(vals)

    def _transition(self, new_state, allowed_from):
        self.check_access('write')
        self.lock_for_update()
        if any(rec.state not in allowed_from for rec in self):
            raise UserError(_('This workflow transition is not allowed from the current state.'))
        values = {'state': new_state}
        if new_state in ('draft', 'cancelled', 'rejected'):
            self._invalidate_current_approval()
            values['approval_valid'] = False
            values['approval_resume_state'] = False
        elif any(rec.approval_resume_state for rec in self):
            # Safety suspension remains available during ongoing reapproval.
            # A later vote must preserve that new operational state.
            if len(self) != 1:
                for rec in self:
                    rec._transition(new_state, allowed_from)
                return True
            values['approval_resume_state'] = new_state
        result = super().write(values)
        self._log_event('state', new_state)
        return result

    def _approval_exposure(self, policies, amount):
        self.ensure_one()
        hours = max([p.anti_split_hours for p in policies if 'anti_split_hours' in p._fields] or [0])
        if not hours:
            return amount
        if not self.partner_id:
            raise UserError(_('A beneficiary is required for the configured anti-splitting policy.'))
        self.company_id._mg_lock_approval_exposure()
        # Private metadata aggregate: company/beneficiary/model are fixed after
        # source authorization; vessel rules must not hide exposure from policy.
        requests = self.env['mg.approval.request'].sudo().search([
            ('company_id', '=', self.company_id.id), ('source_model', '=', self._name),
            ('source_id', '!=', self.id), ('beneficiary_id', '=', self.partner_id.id),
            ('status', 'in', ['pending', 'approved']),
            ('create_date', '>=', fields.Datetime.now() - timedelta(hours=hours))])
        return amount + sum(requests.mapped('amount_company'))

    def _submit_approval(self, emergency=False, revalidation=False):
        from .request import digest
        self.check_access('write')
        self.lock_for_update()
        for rec in self:
            resumable = {'approved', 'ready', 'in_progress', 'suspended', 'completed', 'financial_review', 'closed'}
            allowed = resumable if revalidation else rec._approval_submit_states()
            if rec.state not in allowed or not isfinite(rec.amount) or rec.amount < 0:
                raise UserError(_('Only eligible drafts with a finite nonnegative amount can be submitted.'))
            if emergency and not rec.approval_emergency_reason:
                raise UserError(_('Describe the emergency before requesting the configured emergency route.'))
            amount = rec.currency_id._convert(rec.amount, rec.company_id.currency_id,
                                                rec.company_id, fields.Date.today())
            candidates = self.env['mg.approval.policy'].search([
                ('company_id', '=', rec.company_id.id), ('model_id', '=', self.env['ir.model']._get_id(rec._name))])
            scoped = candidates.filtered(lambda p: rec._approval_policy_applies(p))
            effective = rec._approval_exposure(scoped, amount)
            matching = scoped.filtered(lambda p: p.minimum_amount <= effective and
                                       (not p.maximum_amount or effective <= p.maximum_amount))
            if len(matching) != 1:
                raise UserError(_('Exactly one explicit approval policy must match the company, conditions and aggregate amount.'))
            policy = matching[0]
            policy.lock_for_update()
            config = rec._approval_policy_snapshot(policy)
            route = sorted(policy.approver_ids.ids)
            quorum = policy.quorum
            mode = config.get('mode', 'sequential' if policy.sequential else 'quorum')
            if emergency:
                if not config.get('emergency_enabled'):
                    raise UserError(_('The matching policy has no emergency approval route.'))
                route = config.get('emergency_approver_ids', [])
                quorum = config.get('emergency_quorum', 0)
                mode = 'quorum'
            if mode == 'exclusive':
                quorum = 1
            eligible = self.env['res.users'].browse(route).filtered(lambda u:
                u.active and not u.share and u not in (rec.create_uid | self.env.user) and u.partner_id != rec.partner_id
                and rec.company_id in u.company_ids and u.has_group('mg_logistics_core.group_logistics_user')
                and rec.with_user(u).has_access('write'))
            if quorum < 1 or len(eligible) < quorum or (mode == 'sequential' and len(eligible) != len(route)):
                raise UserError(_('The configured route cannot meet quorum without conflicts or ineligible approvers.'))
            if revalidation:
                rec._invalidate_current_approval()
            snapshot = rec._approval_material_payload()
            deadline = fields.Datetime.now() + timedelta(days=policy.valid_days)
            escalation_hours = config.get('escalation_after_hours', 0)
            values = {'revision': rec.approval_revision + 1, 'policy_id': policy.id,
                'policy_revision': config.get('revision', getattr(policy, 'governance_revision', 0)),
                'snapshot': snapshot, 'snapshot_hash': digest(snapshot), 'policy_snapshot': config,
                'policy_hash': digest(config), 'route': route, 'quorum': quorum, 'mode': mode,
                'amount_company': amount, 'effective_amount': effective, 'deadline': deadline,
                'escalation_due': fields.Datetime.now() + timedelta(hours=escalation_hours) if escalation_hours else False,
                'emergency': emergency, 'emergency_reason': rec.approval_emergency_reason if emergency else False}
            request = self.env['mg.approval.request']._capture(rec, values)
            resume_state = rec.state if revalidation else False
            super(ApprovalMixin, rec).write({'state': resume_state or 'pending', 'approval_resume_state': resume_state, 'approval_policy_id': policy.id,
                'approval_revision': values['revision'], 'approval_valid': False, 'approval_vote_user_ids': [],
                'approval_approver_ids': [(6, 0, route)], 'approval_quorum': quorum,
                'approval_sequential': mode == 'sequential', 'approval_deadline': deadline,
                'approval_request_id': request.id, 'approval_snapshot': snapshot,
                'approval_snapshot_hash': values['snapshot_hash']})
            rec._log_event('approval_submitted', 'Request %s; revision %s' % (request.id, values['revision']))
        return True

    def action_submit(self):
        return self._submit_approval()

    def action_request_reapproval(self):
        group = self.env.ref('mg_maritime_governance.group_governance_officer', raise_if_not_found=False)
        if not group or not self.env.user.has_group('mg_maritime_governance.group_governance_officer'):
            raise AccessError(_('Only an explicit governance officer may request ongoing-transaction reapproval.'))
        return self._submit_approval(revalidation=True)

    def action_submit_emergency(self):
        group = self.env.ref('mg_maritime_governance.group_emergency_requester', raise_if_not_found=False)
        if not group or not self.env.user.has_group('mg_maritime_governance.group_emergency_requester'):
            raise AccessError(_('Emergency submission requires explicitly assigned permission.'))
        return self._submit_approval(emergency=True)

    def _check_approver(self):
        self.ensure_one()
        self.check_access('write')
        request = self.approval_request_id
        if (self.state != 'pending' and not self.approval_resume_state) or not request or request.status != 'pending':
            raise UserError(_('There is no current pending approval submission.'))
        request._assert_current(self)
        user = self.env.user
        if user in (self.create_uid | request.requested_by_id) or user.partner_id == self.partner_id:
            raise AccessError(_('Self-approval and beneficiary approval are prohibited.'))
        if user in request.decision_ids.actor_id:
            raise AccessError(_('One person cannot occupy multiple approval seats.'))
        remaining = self.env['res.users'].browse(request.route) - request.decision_ids.principal_id
        if request.mode == 'sequential':
            remaining = remaining.sorted('id')[:1]
        for principal in remaining.sorted('id'):
            if not principal.active or principal in (self.create_uid | request.requested_by_id) or principal.partner_id == self.partner_id:
                continue
            if self.company_id not in principal.company_ids or not principal.has_group('mg_logistics_core.group_logistics_user'):
                continue
            if not self.with_user(principal).has_access('write'):
                continue
            if principal == user:
                return principal, None
            if 'mg.approval.delegation' in self.env:
                grant = self.env['mg.approval.delegation']._eligible_for(principal, self, request._effective_amount(), request.policy_id)
                if grant:
                    return principal, grant
        raise AccessError(_('You are not an eligible remaining approver or authorized current delegate.'))

    def action_approve(self):
        self.check_access('write')
        self.lock_for_update()
        for rec in self:
            principal, grant = rec._check_approver()
            request = rec.approval_request_id
            self.env['mg.approval.decision']._record(rec, principal, 'approve', grant)
            votes = request.decision_ids.filtered(lambda d: d.decision == 'approve').principal_id
            valid = len(votes) >= request.quorum
            request._set_status('approved' if valid else 'pending')
            super(ApprovalMixin, rec).write({'approval_vote_user_ids': votes.ids,
                'approval_valid': valid,
                'state': rec.approval_resume_state or ('approved' if valid else 'pending'),
                'approval_resume_state': False if valid else rec.approval_resume_state})
            rec._log_event('approval_granted', 'Request %s; principal %s; quorum reached: %s' % (request.id, principal.id, valid))
        return True

    def action_reject(self):
        self.check_access('write')
        self.lock_for_update()
        for rec in self:
            principal, grant = rec._check_approver()
            self.env['mg.approval.decision']._record(rec, principal, 'reject', grant)
            rec.approval_request_id._set_status('rejected')
            super(ApprovalMixin, rec).write({'state': rec.approval_resume_state or 'rejected', 'approval_valid': False, 'approval_resume_state': False})
            rec._log_event('approval_rejected', 'Request %s' % rec.approval_request_id.id)
        return True

    def action_reset_approval(self):
        self._transition('draft', {'pending', 'rejected', 'cancelled'})
        return True

    def action_cancel(self):
        return self._transition('cancelled', {'draft', 'pending', 'approved', 'rejected'})

    def _approval_is_valid(self):
        self.ensure_one()
        if self.state in ('draft', 'pending', 'rejected', 'cancelled') or not self.approval_valid or not self.approval_request_id:
            return False
        try:
            self.approval_request_id._assert_current(self)
        except (UserError, AccessError):
            return False
        return self.approval_request_id.status == 'approved'

    def _require_approved(self):
        for rec in self:
            if not rec._approval_is_valid():
                raise UserError(_('A current independent approval over the unchanged transaction is required.'))

    @api.ondelete(at_uninstall=False)
    def _prevent_approved_delete(self):
        if any(rec.state != 'draft' or rec.approval_revision for rec in self):
            raise UserError(_('Archive operational documents; approval history cannot be deleted.'))
