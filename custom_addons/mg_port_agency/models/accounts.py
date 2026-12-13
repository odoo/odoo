"""PDA/FDA quote/claim approvals and auditable native-accounting references.

These estimates and references never post a second ledger or certify a bank
transfer. Native financial execution and global treasury authority remain in
Accounting and the subsequent financial integration slice.
"""
from hashlib import sha256
import json
from math import isfinite
from odoo import api, Command, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError
from .agency import FINANCE, PortApproval, target


def finance(record):
    record.check_access('write')
    if not record.env.user.has_group(FINANCE):
        raise AccessError(record.env._('This action requires the agency finance role.'))
    if any(r.partner_id.commercial_partner_id == r.env.user.partner_id.commercial_partner_id for r in record):
        raise AccessError(record.env._('A supplier or its related contact cannot perform independent agency finance review.'))


def invoice_payload(invoice, source):
    invoice.check_access('read')
    if (invoice.company_id != source.company_id or invoice.currency_id != source.currency_id
            or invoice.partner_id.commercial_partner_id != source.partner_id.commercial_partner_id
            or invoice.move_type != 'in_invoice' or invoice.state != 'posted'
            or not isfinite(invoice.amount_total) or invoice.amount_total <= 0):
        raise ValidationError(source.env._('Use a posted positive supplier bill for this company, agent and currency.'))
    return {'id': invoice.id, 'company_id': invoice.company_id.id,
        'partner_id': invoice.partner_id.id, 'currency_id': invoice.currency_id.id,
        'state': invoice.state, 'amount_total': invoice.amount_total,
        'invoice_date': fields.Date.to_string(invoice.invoice_date),
        'accounting_date': fields.Date.to_string(invoice.date), 'payment_state': invoice.payment_state}


def payment_payload(payment, source):
    payment.check_access('read')
    if (payment.company_id != source.company_id or payment.currency_id != source.currency_id
            or payment.partner_id.commercial_partner_id != source.partner_id.commercial_partner_id
            or payment.payment_type != 'outbound' or payment.partner_type != 'supplier'
            or payment.state not in ('in_process', 'paid')
            or not isfinite(payment.amount) or payment.amount <= 0):
        raise ValidationError(source.env._('Use a registered outbound supplier payment for this company, agent and currency.'))
    return {'id': payment.id, 'company_id': payment.company_id.id,
        'partner_id': payment.partner_id.id, 'currency_id': payment.currency_id.id,
        'state': payment.state, 'amount': payment.amount, 'date': fields.Date.to_string(payment.date),
        'is_reconciled': payment.is_reconciled, 'is_matched': payment.is_matched,
        'bank_execution_certified': False}


class Disbursement(models.AbstractModel):
    _name = 'mg.port.account.mixin'
    _inherit = 'mg.port.approval.mixin'
    _description = 'Port Agency Quote or Claim'

    appointment_id = fields.Many2one('mg.port.agency.appointment', required=True, readonly=True,
        check_company=True, ondelete='restrict', index=True)
    port_call_id = fields.Many2one('mg.voyage.port.call', related='appointment_id.port_call_id',
        store=True, readonly=True, required=True, default=None)
    partner_id = fields.Many2one('res.partner', related='appointment_id.partner_id',
        store=True, readonly=True, required=True, check_company=True, default=None)
    amount = fields.Monetary(compute='_compute_amount', store=True, readonly=True,
        string='Quoted / Claimed Gross Total')
    reference_revision = fields.Integer(readonly=True, copy=False, default=0)
    approval_fx_rate = fields.Float(readonly=True, copy=False, digits=(20, 10))
    approval_fx_date = fields.Date(readonly=True, copy=False)

    def _compute_amount(self):
        for record in self:
            record.amount = sum(record.line_ids.mapped('amount'))

    def _agency_controls(self):
        return super()._agency_controls() | {'amount', 'reference_revision', 'approval_fx_rate', 'approval_fx_date'}

    def _approval_material_fields(self):
        return super()._approval_material_fields() | {'appointment_id', 'line_ids'}

    def _approval_child_fields(self, field_name):
        if field_name == 'line_ids':
            return {'description', 'product_id', 'cost_category_id', 'quantity', 'unit_price', 'amount', 'company_id'}
        return super()._approval_child_fields(field_name)

    @api.model_create_multi
    def create(self, vals_list):
        prepared = []
        for incoming in vals_list:
            values = dict(incoming)
            if self._name == 'mg.port.pda':
                appointment = target(self.env['mg.port.agency.appointment'], values.get('appointment_id',
                    self.env.context.get('default_appointment_id')))
                appointment._require_active()
            else:
                pda = target(self.env['mg.port.pda'], values.get('pda_id', self.env.context.get('default_pda_id')))
                appointment = pda.appointment_id
                if appointment.state == 'closed':
                    raise UserError(_('A closed appointment requires a separate authorized financial correction workflow.'))
                supplied = values.get('appointment_id', self.env.context.get('default_appointment_id'))
                if supplied and supplied != appointment.id:
                    raise ValidationError(_('The final claim must retain the PDA appointment.'))
                if not pda.sealed or pda.state != 'approved':
                    raise ValidationError(_('The final claim must reference an approved PDA.'))
                if values.get('currency_id') and values['currency_id'] != pda.currency_id.id:
                    raise ValidationError(_('FDA and PDA currencies must match.'))
                values.update(pda_id=pda.id, currency_id=pda.currency_id.id)
            if values.get('port_call_id') and values['port_call_id'] != appointment.port_call_id.id:
                raise ValidationError(_('The agency account must retain its appointment port call.'))
            if values.get('partner_id') and values['partner_id'] != appointment.partner_id.id:
                raise ValidationError(_('The agency account must retain its appointed agent.'))
            values.update(appointment_id=appointment.id, port_call_id=appointment.port_call_id.id,
                partner_id=appointment.partner_id.id)
            values.setdefault('currency_id', appointment.company_id.currency_id.id)
            prepared.append(self._source_values(values))
        return super().create(prepared)

    def write(self, vals):
        if {'appointment_id', 'partner_id'} & vals.keys():
            raise AccessError(_('Account appointment and agent bindings are permanent.'))
        return super().write(vals)

    def _approval_material_payload(self):
        payload = super()._approval_material_payload()
        payload['approval_currency_context'] = {
            'rate': self.approval_fx_rate, 'date': fields.Date.to_string(self.approval_fx_date),
            'company_currency_id': self.company_id.currency_id.id}
        return payload

    def _check_approver(self):
        finance(self)
        principal, grant = super()._check_approver()
        if not principal.has_group(FINANCE):
            raise AccessError(_('The represented approver must hold agency finance authority.'))
        if principal.partner_id.commercial_partner_id == self.partner_id.commercial_partner_id:
            raise AccessError(_('A supplier or its related contact cannot approve its agency claim.'))
        return principal, grant

    def _submit_approval(self, emergency=False, revalidation=False):
        for record in self:
            record.check_access('write'); record.lock_for_update()
            today = fields.Date.today()
            if record.currency_id != record.company_id.currency_id and not self.env['res.currency.rate'].search_count([
                    ('currency_id', '=', record.currency_id.id), ('name', '<=', today),
                    ('company_id', 'in', [False, record.company_id.root_id.id])], limit=1):
                raise ValidationError(_('Configure a dated native currency rate before financial approval; no implicit 1:1 conversion is permitted.'))
            rate = record.currency_id._convert(1.0, record.company_id.currency_id, record.company_id, today, round=False)
            if not isfinite(rate) or rate <= 0:
                raise ValidationError(_('Financial approval requires a finite positive native conversion rate.'))
            super(PortApproval, record).write({'approval_fx_rate': rate, 'approval_fx_date': today})
            if not record.line_ids or not record.contract_reference:
                raise UserError(_('Describe the agent reference and quoted or claimed charges before submission.'))
            if record._name == 'mg.port.pda':
                record.appointment_id._require_active()
        return super()._submit_approval(emergency=emergency, revalidation=revalidation)

    def _touch_reference(self):
        finance(self); self.port_call_id._mg_touch_agency(); self.lock_for_update()
        for record in self:
            super(PortApproval, record).write({'reference_revision': record.reference_revision + 1})


class PDA(models.Model):
    _name = 'mg.port.pda'
    _inherit = 'mg.port.account.mixin'
    _description = 'Proforma Port Disbursement Account'
    _order = 'id desc'

    line_ids = fields.One2many('mg.port.pda.line', 'pda_id', copy=True)
    advance_ids = fields.One2many('mg.port.agent.advance', 'pda_id', readonly=True, groups=FINANCE)
    fda_ids = fields.One2many('mg.port.fda', 'pda_id', readonly=True)

    @api.depends('line_ids.amount')
    def _compute_amount(self):
        return super()._compute_amount()

    def action_advance_references(self):
        self.ensure_one(); finance(self)
        return {'type': 'ir.actions.act_window', 'name': _('Registered Agent Advance References'),
            'res_model': 'mg.port.agent.advance', 'view_mode': 'list,form',
            'domain': [('pda_id', '=', self.id)], 'context': {'default_pda_id': self.id}}

    def action_fdas(self):
        self.ensure_one(); self.check_access('read')
        return {'type': 'ir.actions.act_window', 'name': _('Final Disbursement Accounts'),
            'res_model': 'mg.port.fda', 'view_mode': 'list,form', 'domain': [('pda_id', '=', self.id)],
            'context': {'default_pda_id': self.id, 'default_appointment_id': self.appointment_id.id}}

    def action_native_payments(self):
        self.ensure_one(); finance(self)
        return {'type': 'ir.actions.act_window', 'name': _('Registered Native Payments'),
            'res_model': 'account.payment', 'view_mode': 'list,form',
            'domain': [('id', 'in', self.advance_ids.payment_id.ids)]}

    def action_cancel(self):
        # Existence-only integrity checks; hidden source references must not
        # permit cancellation. Financial values are never elevated.
        if (self.env['mg.port.agent.advance'].sudo().search_count([('pda_id', 'in', self.ids)])
                or self.env['mg.port.fda'].sudo().search_count([('pda_id', 'in', self.ids)])):
            raise UserError(_('Keep a PDA with financial references or final claims as permanent history.'))
        finance(self)
        return super().action_cancel()


class FDA(models.Model):
    _name = 'mg.port.fda'
    _inherit = 'mg.port.account.mixin'
    _description = 'Final Port Disbursement Claim'
    _order = 'id desc'

    pda_id = fields.Many2one('mg.port.pda', required=True, readonly=True,
        check_company=True, ondelete='restrict', index=True)
    currency_id = fields.Many2one('res.currency', related='pda_id.currency_id',
        store=True, required=True, readonly=True, default=None)
    appointment_id = fields.Many2one('mg.port.agency.appointment', related='pda_id.appointment_id',
        store=True, required=True, readonly=True, default=None, check_company=True)
    line_ids = fields.One2many('mg.port.fda.line', 'fda_id', copy=True)
    variance = fields.Monetary(compute='_compute_variance', string='Claim vs PDA Variance')
    variance_reason = fields.Text(tracking=True)
    invoice_reference_ids = fields.One2many('mg.port.invoice.reference', 'fda_id', readonly=True, groups=FINANCE)
    review_ids = fields.One2many('mg.port.accounting.review', 'fda_id', readonly=True, groups=FINANCE)
    review_note = fields.Text(groups=FINANCE)
    state = fields.Selection(selection_add=[('financial_review', 'Accounting Reviewed'), ('closed', 'Case Closed')],
        ondelete={'financial_review': 'set default', 'closed': 'set default'})

    @api.depends('line_ids.amount')
    def _compute_amount(self):
        return super()._compute_amount()

    def action_invoice_references(self):
        self.ensure_one(); finance(self)
        return {'type': 'ir.actions.act_window', 'name': _('Native Bill References'),
            'res_model': 'mg.port.invoice.reference', 'view_mode': 'list,form',
            'domain': [('fda_id', '=', self.id)], 'context': {'default_fda_id': self.id}}

    @api.depends('amount', 'pda_id.amount')
    def _compute_variance(self):
        for record in self:
            record.variance = record.amount - record.pda_id.amount

    def _approval_material_fields(self):
        return super()._approval_material_fields() | {'pda_id', 'variance_reason'}

    def write(self, vals):
        if {'pda_id', 'currency_id'} & vals.keys():
            raise AccessError(_('The final claim retains its original PDA and currency.'))
        return super().write(vals)

    def _submit_approval(self, emergency=False, revalidation=False):
        for record in self:
            if not record.currency_id.is_zero(record.variance) and not (record.variance_reason or '').strip():
                raise UserError(_('Explain the difference between the final claim and its PDA.'))
        return super()._submit_approval(emergency=emergency, revalidation=revalidation)

    def _review_payload(self, note):
        self.ensure_one(); finance(self); self._require_approved()
        # Fixed-parent, ID-only discovery prevents native GL rules from silently
        # omitting a financial reference from a zero/partial review. No invoice
        # amounts, file bytes or supplier terms are read under elevation.
        bill_ids = self.env['mg.port.invoice.reference'].sudo().with_context(prefetch_fields=False).search(
            [('fda_id', '=', self.id)]).ids
        bill_refs = self.env['mg.port.invoice.reference'].browse(bill_ids)
        advance_ids = self.env['mg.port.agent.advance'].sudo().with_context(prefetch_fields=False).search(
            [('pda_id', '=', self.pda_id.id)]).ids
        advance_refs = self.env['mg.port.agent.advance'].browse(advance_ids)
        if not bill_refs.has_access('read') or not advance_refs.has_access('read'):
            raise AccessError(_('Accounting review requires access to every referenced native financial record.'))
        invoices = bill_refs.invoice_id.sorted('id')
        advance_refs.payment_id.sorted('id').lock_for_update()
        invoices.lock_for_update()
        bills = [invoice_payload(bill, self) for bill in invoices]
        total = sum(bill['amount_total'] for bill in bills)
        if self.currency_id.compare_amounts(total, self.amount):
            raise UserError(_('Referenced posted supplier bills must equal the approved gross claim; review the native invoices.'))
        advances = [payment_payload(ref.payment_id, self.pda_id) for ref in advance_refs.sorted('id')]
        return {'company_id': self.company_id.id, 'fda_id': self.id, 'pda_id': self.pda_id.id,
            'appointment_id': self.appointment_id.id, 'agent_id': self.partner_id.id,
            'currency_id': self.currency_id.id, 'approved_claim_gross': self.amount,
            'pda_quoted_gross': self.pda_id.amount, 'claim_snapshot_hash': self.approval_snapshot_hash,
            'supplier_bills': bills, 'registered_payments': advances, 'note': note,
            'bank_execution_certified': False, 'financial_ledger_created': False}

    def action_record_accounting_review(self, note=None):
        for record in self:
            finance(record); record._touch_reference()
            if record.env.user == record.create_uid:
                raise AccessError(_('The claim maker cannot perform its independent accounting review.'))
            if record.state not in ('approved', 'financial_review'):
                raise UserError(_('Review an independently approved final claim.'))
            text = note if note is not None else record.review_note
            if not isinstance(text, str) or not text.strip():
                raise ValidationError(_('Record an accounting review note.'))
            payload = record._review_payload(text.strip())
            self.env['mg.port.accounting.review']._capture(record, payload)
            if record.state == 'approved':
                record._transition('financial_review', {'approved'})
        return True

    def action_close(self):
        for record in self:
            finance(record); record._touch_reference(); record._require_approved()
            if record.state != 'financial_review' or not record.review_ids:
                raise UserError(_('Record the independent accounting review before closing the agency case.'))
            review = record.review_ids.sorted('id')[-1]
            current = record._review_payload(review.snapshot['note'])
            if current != review.snapshot:
                raise UserError(_('Native accounting references changed; append another accounting review.'))
            record._transition('closed', {'financial_review'})
        return True

    def action_native_bills(self):
        self.ensure_one(); finance(self)
        return {'type': 'ir.actions.act_window', 'name': _('Referenced Native Supplier Bills'),
            'res_model': 'account.move', 'view_mode': 'list,form',
            'domain': [('id', 'in', self.invoice_reference_ids.invoice_id.ids)]}

    def action_cancel(self):
        finance(self)
        if (self.env['mg.port.accounting.review'].sudo().search_count([('fda_id', 'in', self.ids)])
                or self.env['mg.port.invoice.reference'].sudo().search_count([('fda_id', 'in', self.ids)])):
            raise UserError(_('An accounting-reviewed final claim is permanent; use a subsequent financial correction workflow.'))
        return super().action_cancel()


class Charge(models.AbstractModel):
    _name = 'mg.port.charge.mixin'
    _description = 'Quoted or Claimed Port Service'
    _check_company_auto = True

    company_id = fields.Many2one('res.company', required=True, readonly=True)
    currency_id = fields.Many2one('res.currency', required=True, readonly=True)
    description = fields.Char(required=True)
    product_id = fields.Many2one('product.product', check_company=True, ondelete='restrict')
    cost_category_id = fields.Many2one('mg.reference.type', check_company=True,
        ondelete='restrict', domain=[('kind', '=', 'cost')])
    quantity = fields.Float(default=1, required=True)
    unit_price = fields.Monetary(required=True, string='All-Inclusive Quoted / Claimed Unit Amount')
    amount = fields.Monetary(compute='_compute_charge', store=True, readonly=True)

    def _parent(self):
        return self.mapped(self._parent_field)

    def _check_charge_targets(self, values, creating=False):
        defaults = self.default_get(['product_id', 'cost_category_id']) if creating else {}
        for name, model in (('product_id', 'product.product'), ('cost_category_id', 'mg.reference.type')):
            identifier = values.get(name, defaults.get(name))
            if not identifier:
                continue
            if type(identifier) is not int or identifier <= 0:
                raise ValidationError(_('Select an existing source record.'))
            record = self.env[model].browse(identifier).exists()
            if not record:
                raise ValidationError(_('Select an existing source record.'))
            # Authorize as the original writer before related/store computes
            # can run with native compute_sudo. Company checks are not ACLs.
            record.check_access('read')

    @api.depends('quantity', 'unit_price', 'currency_id')
    def _compute_charge(self):
        for line in self:
            value = line.quantity * line.unit_price
            if not isfinite(value):
                raise ValidationError(_('Port charge totals must be finite.'))
            line.amount = line.currency_id.round(value) if line.currency_id else value

    @api.constrains('quantity', 'unit_price', 'cost_category_id', 'product_id')
    def _check_charge(self):
        for line in self:
            line.product_id.check_access('read')
            line.cost_category_id.check_access('read')
            if not isfinite(line.quantity) or not isfinite(line.unit_price) or line.quantity <= 0 or line.unit_price < 0:
                raise ValidationError(_('Port charge quantities and unit amounts must be finite and nonnegative, with positive quantity.'))
            if line.cost_category_id and line.cost_category_id.kind != 'cost':
                raise ValidationError(_('Select a cost category for agency charges.'))

    @api.model_create_multi
    def create(self, vals_list):
        for values in vals_list:
            for name in ('quantity', 'unit_price'):
                if name in values:
                    value = values[name]
                    try:
                        number = float(value)
                    except (TypeError, ValueError, OverflowError):
                        raise ValidationError(_('Supply finite numeric charge quantities and prices.')) from None
                    if isinstance(value, bool) or not isfinite(number):
                        raise ValidationError(_('Supply finite numeric charge quantities and prices.'))
            protected = {'company_id', 'currency_id', 'amount', 'create_uid', 'create_date', 'write_uid', 'write_date'}
            if protected & values.keys() or any('default_' + key in self.env.context for key in protected):
                raise AccessError(_('Charge company, currency and total come from its source.'))
            parent = target(self.env[self._parent_model], values.get(self._parent_field,
                self.env.context.get('default_' + self._parent_field)))
            parent._assert_draft(); parent._approval_touch_content()
            self._check_charge_targets(values, creating=True)
            values.update(company_id=parent.company_id.id, currency_id=parent.currency_id.id)
        return super().create(vals_list)

    def write(self, vals):
        if {self._parent_field, 'company_id', 'currency_id', 'amount', 'create_uid', 'create_date', 'write_uid', 'write_date'} & vals.keys():
            raise AccessError(_('Agency charge bindings and calculated totals cannot be overwritten.'))
        for name in ('quantity', 'unit_price'):
            if name in vals:
                try:
                    number = float(vals[name])
                except (TypeError, ValueError, OverflowError):
                    raise ValidationError(_('Supply finite numeric charge quantities and prices.')) from None
                if isinstance(vals[name], bool) or not isfinite(number):
                    raise ValidationError(_('Supply finite numeric charge quantities and prices.'))
        self._parent()._assert_draft(); self._parent()._approval_touch_content()
        self._check_charge_targets(vals)
        return super().write(vals)

    def unlink(self):
        self._parent()._assert_draft(); self._parent()._approval_touch_content()
        return super().unlink()


class PDALine(models.Model):
    _name = 'mg.port.pda.line'
    _inherit = 'mg.port.charge.mixin'
    _description = 'Proforma Port Service'
    _parent_field = 'pda_id'
    _parent_model = 'mg.port.pda'
    pda_id = fields.Many2one('mg.port.pda', required=True, check_company=True, ondelete='cascade', index=True)
    company_id = fields.Many2one('res.company', related='pda_id.company_id', store=True, index=True)
    currency_id = fields.Many2one('res.currency', related='pda_id.currency_id', store=True)


class FDALine(models.Model):
    _name = 'mg.port.fda.line'
    _inherit = 'mg.port.charge.mixin'
    _description = 'Claimed Port Service'
    _parent_field = 'fda_id'
    _parent_model = 'mg.port.fda'
    fda_id = fields.Many2one('mg.port.fda', required=True, check_company=True, ondelete='cascade', index=True)
    company_id = fields.Many2one('res.company', related='fda_id.company_id', store=True, index=True)
    currency_id = fields.Many2one('res.currency', related='fda_id.currency_id', store=True)


class FinanceReference(models.AbstractModel):
    _name = 'mg.port.finance.reference.mixin'
    _description = 'Original Native Accounting Reference'
    _check_company_auto = True

    reference_reason = fields.Text(required=True)
    snapshot = fields.Json(readonly=True, copy=False, groups=FINANCE + ',mg_logistics_core.group_logistics_auditor')

    @api.model_create_multi
    def create(self, vals_list):
        controls = {'snapshot', 'company_id', 'currency_id', 'amount',
            'create_uid', 'create_date', 'write_uid', 'write_date'}
        for values in vals_list:
            if controls & values.keys() or any('default_' + name in self.env.context for name in controls):
                raise AccessError(_('Native financial reference facts are generated from authorized Accounting records.'))
            parent = target(self.env[self._parent_model], values.get(self._parent_field,
                self.env.context.get('default_' + self._parent_field)))
            finance(parent); parent._touch_reference(); parent._require_approved()
            if self._name == 'mg.port.agent.advance' and self.env['mg.port.fda'].sudo().search_count([
                    ('pda_id', '=', parent.id), ('state', '=', 'closed')]):
                raise UserError(_('Closed agency cases cannot receive another advance reference.'))
            if parent.state != 'approved':
                raise UserError(_('Attach native accounting references before recording the accounting review.'))
            identifier = values.get(self._native_field)
            if type(identifier) is not int or identifier <= 0:
                raise ValidationError(_('Select an existing native accounting record.'))
            native = self.env[self._native_model].browse(identifier).exists()
            if not native:
                raise ValidationError(_('The native accounting reference does not exist.'))
            native.check_access('read')
            reason = values.get('reference_reason')
            if not isinstance(reason, str) or not reason.strip():
                raise ValidationError(_('Explain the association with the original native accounting record.'))
            values['reference_reason'] = reason.strip()
            values.update({self._parent_field: parent.id,
                'snapshot': self._native_payload(native, parent)})
        return super().create(vals_list)

    def write(self, vals):
        if set(vals) - {'reference_reason'}:
            raise AccessError(_('Native financial bindings and factual snapshots are permanent.'))
        if 'reference_reason' in vals and (not isinstance(vals['reference_reason'], str) or not vals['reference_reason'].strip()):
            raise ValidationError(_('Explain the association with the original native accounting record.'))
        parent = self.mapped(self._parent_field)
        finance(parent); parent._touch_reference()
        if any(p.state != 'approved' for p in parent):
            raise UserError(_('Accounting-reviewed references are locked.'))
        return super().write(vals)

    def unlink(self):
        parent = self.mapped(self._parent_field)
        finance(parent); parent._touch_reference()
        if any(p.state != 'approved' for p in parent):
            raise UserError(_('Accounting-reviewed references are permanent.'))
        return super().unlink()


class AgentAdvance(models.Model):
    _name = 'mg.port.agent.advance'
    _inherit = 'mg.port.finance.reference.mixin'
    _description = 'Registered Native Agent Payment Reference'
    _parent_model = 'mg.port.pda'
    _parent_field = 'pda_id'
    _native_model = 'account.payment'
    _native_field = 'payment_id'
    _rec_name = 'payment_id'

    pda_id = fields.Many2one('mg.port.pda', required=True, check_company=True, ondelete='restrict', index=True)
    payment_id = fields.Many2one('account.payment', required=True, check_company=True, ondelete='restrict', index=True)
    company_id = fields.Many2one('res.company', related='pda_id.company_id', store=True, index=True)
    currency_id = fields.Many2one('res.currency', related='payment_id.currency_id', compute_sudo=False)
    amount = fields.Monetary(related='payment_id.amount', compute_sudo=False,
        string='Native Registered Amount')
    _payment_unique = models.Constraint('UNIQUE(payment_id)', 'A native payment has one agency reference; do not count it twice.')

    def _native_payload(self, record, parent):
        return payment_payload(record, parent)

    def unlink(self):
        raise AccessError(_('Preserve registered agent payment references as history.'))


class InvoiceReference(models.Model):
    _name = 'mg.port.invoice.reference'
    _inherit = 'mg.port.finance.reference.mixin'
    _description = 'Native Supplier Bill for an Agency Claim'
    _parent_model = 'mg.port.fda'
    _parent_field = 'fda_id'
    _native_model = 'account.move'
    _native_field = 'invoice_id'
    _rec_name = 'invoice_id'

    fda_id = fields.Many2one('mg.port.fda', required=True, check_company=True, ondelete='restrict', index=True)
    invoice_id = fields.Many2one('account.move', required=True, check_company=True, ondelete='restrict', index=True)
    company_id = fields.Many2one('res.company', related='fda_id.company_id', store=True, index=True)
    currency_id = fields.Many2one('res.currency', related='invoice_id.currency_id', compute_sudo=False)
    amount = fields.Monetary(related='invoice_id.amount_total', compute_sudo=False,
        string='Native Bill Gross Total')
    _invoice_unique = models.Constraint('UNIQUE(invoice_id)', 'A whole supplier bill belongs to one agency claim; split allocation is not implemented here.')

    def _native_payload(self, record, parent):
        return invoice_payload(record, parent)


class AccountingReview(models.Model):
    _name = 'mg.port.accounting.review'
    _description = 'Immutable Independent Agency Accounting Review'
    _check_company_auto = True
    _order = 'id desc'

    fda_id = fields.Many2one('mg.port.fda', required=True, check_company=True, ondelete='restrict', index=True)
    company_id = fields.Many2one('res.company', related='fda_id.company_id', store=True, index=True)
    actor_id = fields.Many2one('res.users', required=True, readonly=True, ondelete='restrict')
    recorded_at = fields.Datetime(required=True, readonly=True)
    snapshot = fields.Json(required=True, readonly=True)
    snapshot_hash = fields.Char(required=True, readonly=True)
    invoice_ids = fields.Many2many('account.move', readonly=True, check_company=True)
    payment_ids = fields.Many2many('account.payment', readonly=True, check_company=True)

    @api.model_create_multi
    def create(self, vals_list):
        raise AccessError(_('Accounting reviews are produced only by the typed source action.'))

    @api.model
    def _capture(self, source, payload):
        source.ensure_one(); finance(source)
        if source._name != 'mg.port.fda' or source.env.user == source.create_uid:
            raise AccessError(_('A finance actor must independently review the actual FDA source.'))
        canonical = json.dumps(payload, sort_keys=True, ensure_ascii=True, separators=(',', ':'), allow_nan=False)
        context = {key: value for key, value in self.env.context.items() if not key.startswith('default_')}
        return super(AccountingReview, self.with_context(context)).create({
            'fda_id': source.id, 'actor_id': self.env.uid, 'recorded_at': fields.Datetime.now(),
            'snapshot': json.loads(canonical), 'snapshot_hash': sha256(canonical.encode()).hexdigest(),
            'invoice_ids': [Command.set(source.invoice_reference_ids.invoice_id.ids)],
            'payment_ids': [Command.set(source.pda_id.advance_ids.payment_id.ids)]})

    def write(self, vals):
        raise AccessError(_('Accounting review history cannot be overwritten.'))

    def unlink(self):
        raise AccessError(_('Accounting review history cannot be deleted.'))
