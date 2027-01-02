"""Native commercial claim milestones; Accounting remains authoritative."""
from odoo import api, Command, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError
from .statement import AUDIT, numeric, digest

MANAGER = 'mg_laytime_claims.group_laytime_manager'
FINANCE = 'mg_laytime_claims.group_claim_finance'
KINDS = [('demurrage', 'Demurrage'), ('despatch', 'Despatch'),
    ('deadfreight', 'Deadfreight'), ('offhire', 'Off-hire'),
    ('cargo_damage', 'Cargo Damage'), ('cargo_shortage', 'Cargo Shortage'),
    ('bunker', 'Bunker'), ('port', 'Port'), ('freight', 'Freight'),
    ('other', 'Commercial Dispute')]
STAGES = [('estimated', 'Estimated'), ('prepared', 'Prepared'),
    ('submitted', 'Submitted'), ('disputed', 'Disputed'), ('agreed', 'Agreed'),
    ('recognized', 'Accounting Recognition'), ('settled', 'Accounting Settled'),
    ('closed', 'Closed')]


def clean_reference(value):
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(_('Record the actual reference or reason.'))
    return value.strip()


def target(env, model, identifier, access='read'):
    if type(identifier) is not int or identifier <= 0:
        raise ValidationError(_('Select an existing authorized source record.'))
    record = env[model].browse(identifier).exists()
    record.check_access(access)
    if not record:
        raise ValidationError(_('Select an existing authorized source record.'))
    return record


def rate_guard(record):
    for rec in record:
        if rec.currency_id != rec.company_id.currency_id and not rec.env['res.currency.rate'].search_count([
                ('currency_id', '=', rec.currency_id.id), ('name', '<=', fields.Date.today()),
                ('company_id', 'in', [False, rec.company_id.root_id.id])], limit=1):
            raise UserError(_('Configure a dated native exchange rate before approval.'))


def role(record, finance=False, independent=False):
    record.ensure_one()
    record.check_access('write')
    if not record.env.user.has_group(FINANCE if finance else MANAGER):
        raise AccessError(_('Use an authorized commercial or financial reviewer.'))
    if record.env.user.partner_id.commercial_partner_id == record.partner_id.commercial_partner_id:
        raise AccessError(_('A counterparty cannot review its own claim.'))
    if independent and record.env.user == record.create_uid:
        raise AccessError(_('Financial review must be independent of the claim preparer.'))


class Claim(models.Model):
    _name = 'mg.maritime.claim'
    _inherit = 'mg.approval.mixin'
    _description = 'Maritime Commercial Claim'
    _check_company_auto = True
    _order = 'id desc'

    active = fields.Boolean(default=True)
    voyage_id = fields.Many2one('mg.voyage', required=True, check_company=True, ondelete='restrict', index=True)
    vessel_id = fields.Many2one('mg.vessel', related='voyage_id.vessel_id', store=True, check_company=True)
    company_id = fields.Many2one('res.company', related='voyage_id.company_id', store=True, default=None, index=True)
    approval_voyage_id = fields.Many2one('mg.voyage', related='voyage_id', store=True, default=None, check_company=True)
    laytime_case_id = fields.Many2one('mg.laytime.case', check_company=True, ondelete='restrict')
    claim_kind = fields.Selection(KINDS, required=True)
    direction = fields.Selection([('receivable', 'Receivable'), ('payable', 'Payable')], required=True)
    contract_reference = fields.Text(required=True)
    basis = fields.Text(required=True, string='Claim Facts and Contractual Basis')
    time_bar_at = fields.Datetime(string='Explicit Contractual Time Bar')
    time_bar_reference = fields.Char()
    time_bar_responsible_id = fields.Many2one('res.users', check_company=True)
    time_bar_alert_days = fields.Integer(string='Configured Alert Lead Days')
    time_bar_notified_at = fields.Datetime(readonly=True, copy=False)
    time_bar_overdue = fields.Boolean(compute='_compute_time_bar')
    stage = fields.Selection(STAGES, default='estimated', required=True, readonly=True, copy=False, index=True)
    sealed = fields.Boolean(readonly=True, copy=False)
    captured_vessel_ids = fields.Many2many('mg.vessel', readonly=True, copy=False, check_company=True)
    laytime_key = fields.Char(readonly=True, copy=False, index=True)
    agreement_ids = fields.One2many('mg.maritime.claim.agreement', 'claim_id', readonly=True)
    agreement_id = fields.Many2one('mg.maritime.claim.agreement', readonly=True, copy=False, check_company=True, ondelete='restrict')
    agreed_amount = fields.Monetary(related='agreement_id.settlement_amount', readonly=True)
    event_ids = fields.One2many('mg.maritime.claim.event', 'claim_id', readonly=True)
    invoice_id = fields.Many2one('account.move', readonly=True, copy=False, check_company=True, ondelete='restrict')
    review_id = fields.Many2one('mg.maritime.claim.review', readonly=True, copy=False, check_company=True, ondelete='restrict')
    current_residual = fields.Monetary(related='invoice_id.amount_residual', compute_sudo=False, readonly=True)
    financial_current = fields.Boolean(compute='_compute_current')
    bank_execution_certified = fields.Boolean(compute='_compute_bank')
    action_reference = fields.Text(copy=False, string='Action Reference / Reason')
    agreement_proposal = fields.Monetary(string='Proposed Agreement Gross Amount')
    invoice_candidate_id = fields.Many2one('account.move', check_company=True, string='Existing Posted Invoice / Bill')

    _laytime_unique = models.Constraint('UNIQUE(laytime_key)', 'One aggregate laytime claim per voyage and kind is allowed; revise the existing claim.')
    _name_unique = models.Constraint('UNIQUE(company_id,name)', 'Claim references must be unique within a legal entity.')

    @api.onchange('voyage_id')
    def _onchange_voyage(self):
        if self.voyage_id and not self.laytime_case_id:
            self.voyage_id.check_access('read')
            self.partner_id = self.voyage_id.fixture_id.partner_id or self.voyage_id.partner_id
            self.currency_id = self.voyage_id.fixture_id.currency_id or self.voyage_id.currency_id

    @api.onchange('laytime_case_id', 'claim_kind')
    def _onchange_laytime(self):
        if self.laytime_case_id and self.claim_kind in ('demurrage', 'despatch'):
            self.laytime_case_id.check_access('read')
            self.voyage_id = self.laytime_case_id.voyage_id
            self.partner_id = self.laytime_case_id.partner_id
            self.currency_id = self.laytime_case_id.currency_id
            self.amount = self.laytime_case_id[self.claim_kind + '_amount']

    def _compute_bank(self):
        for rec in self:
            rec.bank_execution_certified = False

    def _compute_time_bar(self):
        for rec in self:
            rec.time_bar_overdue = bool(rec.time_bar_at and rec.time_bar_at < fields.Datetime.now()
                and rec.stage in ('estimated', 'prepared') and rec.state != 'cancelled')

    def _controls(self):
        return AUDIT | {'vessel_id', 'company_id', 'approval_voyage_id', 'stage', 'sealed',
            'captured_vessel_ids', 'laytime_key', 'agreement_ids', 'agreement_id', 'event_ids',
            'invoice_id', 'review_id', 'agreed_amount', 'current_residual', 'financial_current',
            'bank_execution_certified', 'time_bar_notified_at'}

    def _terms(self):
        return {'amount', 'currency_id', 'partner_id', 'claim_kind', 'direction', 'contract_reference',
            'basis', 'time_bar_at', 'time_bar_reference', 'time_bar_responsible_id', 'time_bar_alert_days',
            'approval_department_id', 'approval_risk_level', 'approval_budget_reference'}

    def _approval_material_fields(self):
        return super()._approval_material_fields() | self._terms() | {'voyage_id', 'laytime_case_id'}

    def _approval_material_payload(self):
        payload = super()._approval_material_payload()
        payload['captured_vessel_ids'] = sorted(self.captured_vessel_ids.ids)
        payload['laytime_result_hash'] = self.laytime_case_id.calculation_id.output_hash or False
        return payload

    @api.model_create_multi
    def create(self, vals_list):
        prepared = []
        for incoming in vals_list:
            if self._controls() & incoming.keys() or any('default_' + k in self.env.context for k in self._controls()):
                raise AccessError(_('Claim history and derived sources are server controlled.'))
            public = self._terms() | {'voyage_id', 'laytime_case_id', 'agreement_proposal', 'invoice_candidate_id'}
            vals = {k: self.env.context['default_' + k] for k in public if 'default_' + k in self.env.context}
            vals.update(incoming)
            numeric(vals, {'amount', 'agreement_proposal'})
            voyage = target(self.env, 'mg.voyage', vals.get('voyage_id'), 'write')
            voyage._mg_touch_operations()
            if voyage.state == 'cancelled':
                raise UserError(_('Use an actual non-cancelled voyage.'))
            key = False
            if vals.get('claim_kind') in ('demurrage', 'despatch'):
                case = target(self.env, 'mg.laytime.case', vals.get('laytime_case_id'))
                if case.voyage_id != voyage or not case.sealed or case.state != 'approved':
                    raise UserError(_('Use an independently reviewed laytime statement for this voyage.'))
                for name, value in [('amount', case[vals['claim_kind'] + '_amount']),
                        ('currency_id', case.currency_id.id), ('partner_id', case.partner_id.id)]:
                    if name in vals and vals[name] != value:
                        raise ValidationError(_('Laytime claim terms come from the reviewed calculation.'))
                    vals[name] = value
                key = str(voyage.id) + ':' + vals['claim_kind']
            elif vals.get('laytime_case_id'):
                raise ValidationError(_('Only demurrage/despatch use a laytime calculation.'))
            partner = target(self.env, 'res.partner', vals.get('partner_id'))
            if partner.company_id and partner.company_id != voyage.company_id:
                raise ValidationError(_('Use the source legal entity.'))
            currency = target(self.env, 'res.currency', vals.get('currency_id'))
            if vals.get('invoice_candidate_id'):
                target(self.env, 'account.move', vals['invoice_candidate_id'])
            if vals.get('name', 'New') not in (False, 'New'):
                raise AccessError(_('Claim references are generated.'))
            vals.update(name=self.env['ir.sequence'].with_company(voyage.company_id).next_by_code(self._name),
                voyage_id=voyage.id, company_id=voyage.company_id.id, approval_voyage_id=voyage.id,
                currency_id=currency.id, laytime_key=key)
            prepared.append(vals)
        records = super().create(prepared)
        for rec in records:
            assets = set(rec.voyage_id._mg_cargo_capture_vessel_ids())
            assets |= set(rec.laytime_case_id.with_context(active_test=False).captured_vessel_ids.ids)
            self.env['mg.vessel'].with_context(active_test=False).browse(sorted(assets)).check_access('read')
            super(Claim, rec).write({'captured_vessel_ids': [Command.set(sorted(assets))]})
        return records

    @api.constrains('contract_reference', 'basis')
    def _check_basis(self):
        for rec in self:
            clean_reference(rec.contract_reference)
            clean_reference(rec.basis)

    @api.constrains('time_bar_at', 'time_bar_reference', 'time_bar_responsible_id', 'time_bar_alert_days')
    def _check_time_bar(self):
        for rec in self:
            if rec.time_bar_alert_days < 0:
                raise ValidationError(_('Use a nonnegative configured alert lead time.'))
            if rec.time_bar_at and (not rec.time_bar_responsible_id or not (rec.time_bar_reference or '').strip()):
                raise ValidationError(_('A time bar needs its clause and an authorized responsible user.'))
            user = rec.time_bar_responsible_id
            if user and (not user.active or user.share or rec.company_id not in user.company_ids
                    or not rec.with_user(user).has_access('read')):
                raise ValidationError(_('The deadline owner must have actual company and claim access.'))

    def write(self, vals):
        self.check_access('write')
        permanent = {'name', 'voyage_id', 'laytime_case_id', 'claim_kind', 'direction', 'amount', 'partner_id', 'currency_id'}
        if (self._controls() | permanent) & vals.keys():
            raise AccessError(_('Claim identities, workflow and history cannot be overwritten.'))
        if self._terms() & vals.keys():
            self.lock_for_update()
            if any(rec.sealed or rec.stage != 'estimated' for rec in self):
                raise UserError(_('Reopen preparation with an auditable reason before changing terms.'))
        numeric(vals, {'agreement_proposal'})
        if {'time_bar_at', 'time_bar_reference', 'time_bar_responsible_id', 'time_bar_alert_days'} & vals.keys():
            super(Claim, self).write({'time_bar_notified_at': False})
        if vals.get('invoice_candidate_id'):
            target(self.env, 'account.move', vals['invoice_candidate_id'])
        return super().write(vals)

    def _check_approver(self):
        role(self)
        principal, grant = super()._check_approver()
        if not principal.has_group(MANAGER) or principal.partner_id.commercial_partner_id == self.partner_id.commercial_partner_id:
            raise AccessError(_('Use an independent authorized commercial principal.'))
        return principal, grant

    def _submit_approval(self, emergency=False, revalidation=False):
        if any(rec.stage != 'estimated' for rec in self):
            raise UserError(_('Reopen preparation before a new preparation review.'))
        rate_guard(self)
        return super()._submit_approval(emergency=emergency, revalidation=revalidation)

    def _event(self, stage, note, payload=None):
        self.ensure_one()
        self.check_access('write')
        self.lock_for_update()
        self._approval_touch_content()
        self.env['mg.maritime.claim.event']._capture(self, stage, clean_reference(note), payload or {})
        super(Claim, self).write({'stage': stage})
        self._log_event('claim_' + stage)
        return True

    def action_evidence_documents(self):
        self.ensure_one()
        self.check_access('read')
        self.env['mg.maritime.document'].check_access('read')
        return {'type': 'ir.actions.act_window', 'name': _('Voyage Supporting Documents'),
            'res_model': 'mg.maritime.document', 'view_mode': 'list,form',
            'domain': [('voyage_id', '=', self.voyage_id.id)], 'context': {'default_voyage_id': self.voyage_id.id}}

    def action_prepare(self):
        self.ensure_one()
        role(self)
        self._require_approved()
        if self.stage != 'estimated':
            raise UserError(_('Prepare only an estimated claim.'))
        super(Claim, self).write({'sealed': True})
        return self._event('prepared', 'Independent preparation approval', {'request_id': self.approval_request_id.id})

    def action_send_claim(self, reference=None):
        self.ensure_one()
        role(self)
        self._require_approved()
        if self.stage != 'prepared':
            raise UserError(_('Submit only a prepared claim.'))
        return self._event('submitted', reference or self.action_reference, {
            'time_bar_at': str(self.time_bar_at) if self.time_bar_at else False,
            'late_submission': bool(self.time_bar_at and self.time_bar_at < fields.Datetime.now())})

    def action_record_dispute(self, reason=None):
        self.ensure_one()
        self.check_access('write')
        if self.stage not in ('submitted', 'disputed'):
            raise UserError(_('Record disputes against submitted claims.'))
        return self._event('disputed', reason or self.action_reference)

    def action_propose_agreement(self, amount=None, reference=None):
        self.ensure_one()
        role(self)
        self.lock_for_update()
        if self.stage not in ('submitted', 'disputed', 'agreed') or self.invoice_id:
            raise UserError(_('Negotiate before accounting recognition.'))
        record = self.env['mg.maritime.claim.agreement'].create({'claim_id': self.id,
            'settlement_amount': self.agreement_proposal if amount is None else amount,
            'reference': reference or self.action_reference,
            'approval_department_id': self.approval_department_id.id,
            'approval_risk_level': self.approval_risk_level,
            'approval_budget_reference': self.approval_budget_reference})
        return {'type': 'ir.actions.act_window', 'res_model': record._name, 'res_id': record.id, 'view_mode': 'form'}

    def action_agree(self, agreement_id=None):
        self.ensure_one()
        role(self)
        self.lock_for_update()
        agreement = target(self.env, 'mg.maritime.claim.agreement', agreement_id)
        if self.stage not in ('submitted', 'disputed', 'agreed') or agreement.claim_id != self or self.invoice_id:
            raise UserError(_('Use an approved same-claim agreement before recognition.'))
        agreement._require_approved()
        if not agreement.sealed:
            raise UserError(_('Use a sealed independent agreement.'))
        super(Claim, self).write({'agreement_id': agreement.id})
        return self._event('agreed', agreement.reference,
            {'agreement_id': agreement.id, 'request_id': agreement.approval_request_id.id})

    def _invoice_payload(self, invoice):
        self.ensure_one()
        invoice.check_access('read')
        expected = 'out_invoice' if self.direction == 'receivable' else 'in_invoice'
        if (invoice.state != 'posted' or invoice.move_type != expected or invoice.company_id != self.company_id
                or invoice.currency_id != self.currency_id or invoice.commercial_partner_id != self.partner_id.commercial_partner_id
                or self.currency_id.compare_amounts(invoice.amount_total, self.agreed_amount) or invoice.amount_total <= 0):
            raise ValidationError(_('Select a matching posted whole native invoice/bill for the agreed gross, entity, party and currency.'))
        lines = invoice.line_ids
        lines.check_access('read')
        return {'invoice_id': invoice.id, 'state': invoice.state, 'company_id': invoice.company_id.id,
            'currency_id': invoice.currency_id.id, 'partner_id': invoice.partner_id.id,
            'commercial_partner_id': invoice.commercial_partner_id.id, 'move_type': invoice.move_type,
            'name': invoice.name, 'ref': invoice.ref, 'date': str(invoice.date),
            'invoice_date': str(invoice.invoice_date), 'due_date': str(invoice.invoice_date_due),
            'payment_term_id': invoice.invoice_payment_term_id.id, 'bank_id': invoice.partner_bank_id.id,
            'payment_reference': invoice.payment_reference, 'fiscal_position_id': invoice.fiscal_position_id.id,
            'amount_total': invoice.amount_total,
            'lines': [{'id': line.id, 'account_id': line.account_id.id, 'balance': line.balance,
                'amount_currency': line.amount_currency, 'currency_id': line.currency_id.id,
                'analytic_distribution': line.analytic_distribution, 'date_maturity': str(line.date_maturity)}
                for line in lines.sorted('id')]}

    def _refresh_native_amounts(self, invoice):
        # Refresh stored computed caches using Odoo's own reconciliation and
        # amount algorithms. An imported cached zero is not native clearing.
        invoice.check_access('write')
        lines = invoice.line_ids
        lines.check_access('read')
        lines.env.add_to_compute(lines._fields['amount_residual'], lines)
        lines._recompute_recordset(['amount_residual', 'amount_residual_currency', 'reconciled'])
        invoice.env.add_to_compute(invoice._fields['amount_total'], invoice)
        invoice._recompute_recordset(['amount_total', 'amount_residual'])

    def action_recognize(self, invoice_id=None, reference=None):
        self.ensure_one()
        role(self, finance=True, independent=True)
        self.lock_for_update()
        if self.stage != 'agreed':
            raise UserError(_('Recognize only an agreed claim.'))
        self.agreement_id._require_approved()
        invoice = target(self.env, 'account.move', invoice_id or self.invoice_candidate_id.id)
        invoice._mg_claim_touch()
        self._refresh_native_amounts(invoice)
        if self.invoice_id and self.invoice_id != invoice:
            raise UserError(_('Original invoice identity is permanent; replacement/credit allocation needs a separate reviewed workflow.'))
        payload = self._invoice_payload(invoice)
        note = clean_reference(reference or self.action_reference)
        review = self.env['mg.maritime.claim.review']._capture(self, invoice, payload, note)
        super(Claim, self).write({'invoice_id': invoice.id, 'review_id': review.id})
        return self._event('recognized', note, {'review_id': review.id, 'invoice_id': invoice.id})

    @api.depends('review_id.snapshot_hash', 'invoice_id.state', 'invoice_id.amount_total', 'invoice_id.partner_id',
        'invoice_id.currency_id', 'invoice_id.date', 'invoice_id.line_ids.balance', 'invoice_id.line_ids.account_id',
        'invoice_id.line_ids.amount_currency', 'invoice_id.line_ids.analytic_distribution',
        'invoice_id.line_ids.date_maturity', 'agreement_id.settlement_amount')
    def _compute_current(self):
        for rec in self:
            try:
                rec.financial_current = bool(rec.review_id and digest(rec._invoice_payload(rec.invoice_id)) == rec.review_id.snapshot_hash)
            except (AccessError, ValidationError):
                rec.financial_current = False

    def _check_financial(self, settled=False):
        self.ensure_one()
        if not self.review_id or digest(self._invoice_payload(self.invoice_id)) != self.review_id.snapshot_hash:
            raise UserError(_('Review current native accounting facts before continuing.'))
        if settled and not self.currency_id.is_zero(self.invoice_id.amount_residual):
            raise UserError(_('Native receivable/payable reconciliation is still outstanding.'))

    def action_settle(self, reference=None):
        self.ensure_one()
        role(self, finance=True, independent=True)
        self.lock_for_update()
        if self.stage != 'recognized':
            raise UserError(_('Settle only a recognized claim.'))
        self.invoice_id._mg_claim_touch()
        self._refresh_native_amounts(self.invoice_id)
        self._check_financial(settled=True)
        return self._event('settled', reference or self.action_reference,
            {'invoice_id': self.invoice_id.id, 'native_residual': self.invoice_id.amount_residual,
             'bank_execution_certified': False})

    def action_close_claim(self, reference=None):
        self.ensure_one()
        role(self, finance=True, independent=True)
        self.lock_for_update()
        if self.stage != 'settled':
            raise UserError(_('Close only an accounting-settled claim.'))
        self.invoice_id._mg_claim_touch()
        self._refresh_native_amounts(self.invoice_id)
        self._check_financial(settled=True)
        return self._event('closed', reference or self.action_reference)

    def action_reopen_accounting(self, reason=None):
        self.ensure_one()
        role(self, finance=True, independent=True)
        self.lock_for_update()
        if self.stage not in ('recognized', 'settled', 'closed'):
            raise UserError(_('Reopen recognized accounting history only.'))
        self.invoice_id._mg_claim_touch()
        return self._event('agreed', reason or self.action_reference, {'reopened_review_id': self.review_id.id})

    def action_close_waiver(self, reference=None):
        self.ensure_one()
        role(self, finance=True, independent=True)
        self.lock_for_update()
        if self.stage != 'agreed' or self.invoice_id or self.agreed_amount != 0:
            raise UserError(_('Use an independently approved zero agreement without recognized accounting.'))
        self.agreement_id._require_approved()
        return self._event('closed', reference or self.action_reference, {'waiver': True, 'agreement_id': self.agreement_id.id})

    def action_reopen_preparation(self, reason=None):
        self.ensure_one()
        role(self)
        self.lock_for_update()
        if self.invoice_id:
            raise UserError(_('Preserve recognized invoice identity and use accounting reopen.'))
        self._event('estimated', reason or self.action_reference, {'superseded_agreement_id': self.agreement_id.id})
        self._transition('draft', {'draft', 'pending', 'approved', 'rejected', 'cancelled'})
        super(Claim, self).write({'sealed': False, 'agreement_id': False})
        return True

    @api.model
    def _cron_time_bars(self):
        from datetime import timedelta
        now = fields.Datetime.now()
        for claim in self.search([('time_bar_at', '!=', False), ('time_bar_notified_at', '=', False),
                ('stage', 'in', ['estimated', 'prepared']), ('state', '!=', 'cancelled')]).sorted('id'):
            if now < claim.time_bar_at - timedelta(days=claim.time_bar_alert_days):
                continue
            claim.check_access('write')
            claim.lock_for_update()
            if claim.time_bar_notified_at:
                continue
            owner = claim.time_bar_responsible_id
            if not owner or not owner.active or not claim.with_user(owner).has_access('read'):
                continue
            claim.activity_schedule('mail.mail_activity_data_todo', user_id=owner.id,
                summary=_('Contractual claim time bar'), note=claim.time_bar_reference,
                date_deadline=fields.Date.to_date(claim.time_bar_at))
            super(Claim, claim).write({'time_bar_notified_at': now})
        return True

    def action_reset_approval(self):
        if any(rec.sealed or rec.stage != 'estimated' for rec in self):
            raise UserError(_('Preserve submitted claim history.'))
        return super().action_reset_approval()

    def action_cancel(self):
        if any(rec.stage != 'estimated' for rec in self):
            raise UserError(_('Preserve submitted claim history.'))
        return super().action_cancel()

    def unlink(self):
        raise AccessError(_('Archive claims; do not delete commercial history.'))


class Agreement(models.Model):
    _name = 'mg.maritime.claim.agreement'
    _inherit = 'mg.approval.mixin'
    _description = 'Independent Claim Agreement Version'
    _check_company_auto = True

    claim_id = fields.Many2one('mg.maritime.claim', required=True, check_company=True, ondelete='restrict', index=True)
    company_id = fields.Many2one('res.company', related='claim_id.company_id', store=True, default=None, index=True)
    currency_id = fields.Many2one('res.currency', related='claim_id.currency_id', store=True, default=None)
    partner_id = fields.Many2one('res.partner', related='claim_id.partner_id', store=True, default=None)
    vessel_id = fields.Many2one('mg.vessel', related='claim_id.vessel_id', store=True)
    approval_voyage_id = fields.Many2one('mg.voyage', related='claim_id.voyage_id', store=True, default=None)
    reference = fields.Text(required=True)
    prepared_hash = fields.Char(readonly=True, copy=False)
    settlement_amount = fields.Monetary(required=True, string='Agreed Gross Amount')
    amount = fields.Monetary(compute='_compute_exposure', store=True, readonly=True, string='Review Exposure')
    version = fields.Integer(readonly=True, copy=False)
    sealed = fields.Boolean(readonly=True, copy=False)
    _version_unique = models.Constraint('UNIQUE(claim_id,version)', 'Agreement versions are unique per claim.')

    @api.depends('settlement_amount', 'claim_id.amount')
    def _compute_exposure(self):
        for rec in self:
            rec.amount = max(rec.settlement_amount, rec.claim_id.amount)

    def _approval_material_fields(self):
        return super()._approval_material_fields() | {'claim_id', 'reference', 'version', 'settlement_amount', 'prepared_hash'}

    def _approval_material_payload(self):
        payload = super()._approval_material_payload()
        payload['current_preparation_hash'] = self.claim_id.approval_snapshot_hash
        return payload

    @api.model_create_multi
    def create(self, vals_list):
        records = self.browse()
        for incoming in vals_list:
            controls = AUDIT | {'company_id', 'currency_id', 'partner_id', 'vessel_id',
                'approval_voyage_id', 'version', 'sealed', 'name', 'amount', 'prepared_hash'}
            if controls & incoming.keys() or any('default_' + k in self.env.context for k in controls):
                raise AccessError(_('Agreement provenance is server controlled.'))
            vals = dict(incoming)
            claim = target(self.env, 'mg.maritime.claim', vals.get('claim_id'), 'write')
            role(claim)
            claim.lock_for_update()
            if claim.stage not in ('submitted', 'disputed', 'agreed') or claim.invoice_id:
                raise UserError(_('Negotiate before recognition.'))
            numeric(vals, {'settlement_amount'})
            clean_reference(vals.get('reference'))
            claim._approval_touch_content()
            # Version metadata only, after original claim authorization.
            version = max(claim.sudo().with_context(active_test=False).agreement_ids.mapped('version') or [0]) + 1
            vals.update(name=claim.name + '/A' + str(version), version=version, claim_id=claim.id,
                prepared_hash=claim.approval_snapshot_hash, company_id=claim.company_id.id,
                currency_id=claim.currency_id.id, partner_id=claim.partner_id.id, approval_voyage_id=claim.voyage_id.id)
            records |= super(Agreement, self).create([vals])
        return records

    def write(self, vals):
        if (AUDIT | {'claim_id', 'company_id', 'currency_id', 'partner_id', 'vessel_id',
                'approval_voyage_id', 'version', 'sealed', 'name', 'amount', 'prepared_hash'}) & vals.keys():
            raise AccessError(_('Agreement source and version are permanent.'))
        if self._approval_material_fields() & vals.keys():
            self.check_access('write')
            self.lock_for_update()
            if any(rec.sealed for rec in self):
                raise UserError(_('Create a new agreement proposal.'))
            numeric(vals, {'settlement_amount'})
        return super().write(vals)

    @api.constrains('settlement_amount', 'reference')
    def _check_terms(self):
        for rec in self:
            numeric({'settlement_amount': rec.settlement_amount}, {'settlement_amount'})
            clean_reference(rec.reference)

    def _check_approver(self):
        role(self.claim_id)
        principal, grant = super()._check_approver()
        if (not principal.has_group(MANAGER) or self.env.user == self.claim_id.create_uid
                or principal == self.claim_id.create_uid
                or principal.partner_id.commercial_partner_id == self.partner_id.commercial_partner_id):
            raise AccessError(_('Agreement review must be independent of the claim preparer and counterparty.'))
        return principal, grant

    def _submit_approval(self, emergency=False, revalidation=False):
        rate_guard(self)
        return super()._submit_approval(emergency=emergency, revalidation=revalidation)

    def action_approve(self):
        result = super().action_approve()
        for rec in self:
            if rec._approval_is_valid():
                super(Agreement, rec).write({'sealed': True})
        return result

    def action_accept_agreement(self):
        self.ensure_one()
        return self.claim_id.action_agree(self.id)

    def action_reset_approval(self):
        if any(rec.sealed for rec in self):
            raise UserError(_('Preserve approved agreement history.'))
        return super().action_reset_approval()

    def action_cancel(self):
        if any(rec.sealed for rec in self):
            raise UserError(_('Preserve approved agreement history.'))
        return super().action_cancel()

    def unlink(self):
        raise AccessError(_('Preserve agreement versions.'))


class Event(models.Model):
    _name = 'mg.maritime.claim.event'
    _description = 'Immutable Claim Milestone'
    _check_company_auto = True

    claim_id = fields.Many2one('mg.maritime.claim', required=True, check_company=True, ondelete='restrict', index=True)
    company_id = fields.Many2one('res.company', related='claim_id.company_id', store=True, index=True)
    stage = fields.Selection(STAGES, required=True, readonly=True)
    note = fields.Text(required=True, readonly=True)
    payload = fields.Json(readonly=True)
    actor_id = fields.Many2one('res.users', required=True, readonly=True)
    recorded_at = fields.Datetime(required=True, readonly=True)

    @api.model_create_multi
    def create(self, vals_list):
        raise AccessError(_('Use a typed claim milestone action.'))

    @api.model
    def _capture(self, source, stage, note, payload):
        source.ensure_one()
        source.check_access('write')
        if source._name != 'mg.maritime.claim':
            raise AccessError(_('Use the actual claim source.'))
        ctx = {k: v for k, v in self.env.context.items() if not k.startswith('default_')}
        return super(Event, self.with_context(ctx)).create({'claim_id': source.id, 'stage': stage, 'note': note,
            'payload': payload, 'actor_id': self.env.uid, 'recorded_at': fields.Datetime.now()})

    def write(self, vals):
        raise AccessError(_('Claim milestones are immutable.'))

    def unlink(self):
        raise AccessError(_('Claim milestones are permanent.'))


class Review(models.Model):
    _name = 'mg.maritime.claim.review'
    _description = 'Immutable Claim Accounting Review'
    _check_company_auto = True

    claim_id = fields.Many2one('mg.maritime.claim', required=True, check_company=True, ondelete='restrict', index=True)
    company_id = fields.Many2one('res.company', related='claim_id.company_id', store=True, index=True)
    invoice_id = fields.Many2one('account.move', required=True, readonly=True, check_company=True, ondelete='restrict', index=True)
    snapshot = fields.Json(required=True, readonly=True)
    snapshot_hash = fields.Char(required=True, readonly=True)
    reference = fields.Text(required=True, readonly=True)
    actor_id = fields.Many2one('res.users', required=True, readonly=True)
    recorded_at = fields.Datetime(required=True, readonly=True)

    @api.model_create_multi
    def create(self, vals_list):
        raise AccessError(_('Use independent native accounting review.'))

    @api.model
    def _capture(self, claim, invoice, payload, note):
        role(claim, finance=True, independent=True)
        invoice.check_access('read')
        invoice._mg_claim_touch()
        # Existence-only dependency check; never expose hidden claim identities.
        if self.sudo().with_context(active_test=False).search_count([
                ('invoice_id', '=', invoice.id), ('claim_id', '!=', claim.id)], limit=1):
            raise UserError(_('This whole invoice is already associated with another claim.'))
        ctx = {k: v for k, v in self.env.context.items() if not k.startswith('default_')}
        return super(Review, self.with_context(ctx)).create({'claim_id': claim.id, 'invoice_id': invoice.id,
            'snapshot': payload, 'snapshot_hash': digest(payload), 'reference': note,
            'actor_id': self.env.uid, 'recorded_at': fields.Datetime.now()})

    def write(self, vals):
        raise AccessError(_('Accounting review snapshots are immutable.'))

    def unlink(self):
        raise AccessError(_('Accounting review history is permanent.'))
