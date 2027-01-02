"""Agency approvals retain native port identities and permanent source scope."""
from hashlib import sha1
from odoo import api, Command, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError

MODELS = frozenset({'mg.port.agency.appointment', 'mg.port.pda', 'mg.port.fda'})
FINANCE = 'mg_port_agency.group_agency_finance'
MANAGER = 'mg_port_agency.group_agency_manager'


def target(model, identifier):
    if type(identifier) is not int or identifier <= 0:
        raise ValidationError(model.env._('Select an existing source record.'))
    record = model.browse(identifier).exists()
    if not record:
        raise ValidationError(model.env._('The source record no longer exists.'))
    record.check_access('write')
    return record


class PortCall(models.Model):
    _inherit = 'mg.voyage.port.call'

    mg_agency_revision = fields.Integer(readonly=True, copy=False, default=0)
    agency_appointment_ids = fields.One2many('mg.port.agency.appointment', 'port_call_id', readonly=True)

    @api.model_create_multi
    def create(self, vals_list):
        if 'default_mg_agency_revision' in self.env.context or any('mg_agency_revision' in v for v in vals_list):
            raise AccessError(_('Agency integrity revisions are server controlled.'))
        return super().create(vals_list)

    def write(self, vals):
        if 'mg_agency_revision' in vals:
            raise AccessError(_('Agency integrity revisions are server controlled.'))
        if {'agent_id', 'port_id', 'voyage_id'} & vals.keys():
            # Existence-only metadata guard: approved agency anchors cannot be
            # silently rebound through the lower-level port-plan API.
            if self.env['mg.port.agency.appointment'].sudo().with_context(prefetch_fields=False, active_test=False).search_count([
                    ('port_call_id', 'in', self.ids), ('sealed', '=', True)]):
                for call in self:
                    if any(name in vals and vals[name] != call[name].id for name in ('agent_id', 'port_id', 'voyage_id')):
                        raise UserError(_('Preserve port identities and agents with approved agency history. Create a replacement authorized port plan.'))
        return super().write(vals)

    def _mg_touch_agency(self):
        self.check_access('write')
        self.voyage_id._mg_touch_operations()
        self.lock_for_update()
        for call in self:
            # A private integrity counter is not an operational port-plan edit.
            # Native ORM write retains ACL/rules/company checks while avoiding
            # the operational handover guard, so accounting review can follow
            # an administratively closed voyage. No business field is bypassed.
            models.Model.write(call, {'mg_agency_revision': call.mg_agency_revision + 1})

    def action_agency_appointments(self):
        self.ensure_one(); self.check_access('read')
        return {'type': 'ir.actions.act_window', 'name': _('Agency Appointments'),
            'res_model': 'mg.port.agency.appointment', 'view_mode': 'list,form',
            'domain': [('port_call_id', '=', self.id)], 'context': {'default_port_call_id': self.id}}


class PortApproval(models.AbstractModel):
    _name = 'mg.port.approval.mixin'
    _inherit = 'mg.approval.mixin'
    _description = 'Source-bound Port Agency Approval'
    _check_company_auto = True

    active = fields.Boolean(default=True)
    port_call_id = fields.Many2one('mg.voyage.port.call', required=True, readonly=True,
        check_company=True, ondelete='restrict', index=True)
    company_id = fields.Many2one('res.company', related='port_call_id.company_id',
        store=True, readonly=True, default=None, index=True)
    voyage_id = fields.Many2one('mg.voyage', related='port_call_id.voyage_id', store=True, index=True)
    approval_voyage_id = fields.Many2one('mg.voyage', related='voyage_id', store=True,
        readonly=True, default=None, check_company=True)
    vessel_id = fields.Many2one('mg.vessel', related='port_call_id.voyage_id.vessel_id', store=True, index=True)
    captured_vessel_ids = fields.Many2many('mg.vessel', readonly=True, copy=False, check_company=True)
    sealed = fields.Boolean(readonly=True, copy=False, default=False)
    contract_reference = fields.Char(required=True, tracking=True)
    description = fields.Text(tracking=True)
    attachment_ids = fields.One2many('ir.attachment', 'res_id',
        domain=lambda self: [('res_model', '=', self._name)], string='Stored Evidence')

    def _agency_controls(self):
        return {'captured_vessel_ids', 'sealed', 'voyage_id', 'vessel_id', 'approval_voyage_id',
                'create_uid', 'create_date', 'write_uid', 'write_date'}

    def _approval_material_fields(self):
        return super()._approval_material_fields() | {'name', 'port_call_id', 'contract_reference', 'description'}

    def _assert_draft(self):
        self.check_access('write'); self.lock_for_update()
        if any(r.sealed or r.state not in ('draft', 'rejected') for r in self):
            raise UserError(_('Economic terms are locked. Preserve the approved version and prepare a new document.'))

    def _capture_scope(self):
        self.check_access('write'); self.lock_for_update()
        for record in self:
            record.port_call_id.check_access('write')
            scope = set(record.captured_vessel_ids.ids) | set(record.voyage_id._mg_cargo_capture_vessel_ids())
            super(PortApproval, record).write({'captured_vessel_ids': [Command.set(sorted(scope))]})

    def _source_values(self, values):
        values = dict(values)
        controls = self._agency_controls()
        if controls & values.keys() or any('default_' + key in self.env.context for key in controls):
            raise AccessError(_('Agency provenance and approval evidence are server controlled.'))
        if values.pop('attachment_ids', []) != []:
            raise AccessError(_('Save a draft before attaching stored evidence.'))
        call = target(self.env['mg.voyage.port.call'], values.get('port_call_id',
            self.env.context.get('default_port_call_id')))
        if call.state == 'cancelled' or call.voyage_id.state == 'cancelled':
            raise UserError(_('Cancelled port operations cannot receive new agency documents.'))
        if values.get('company_id') and values['company_id'] != call.company_id.id:
            raise ValidationError(_('Agency company must match the port call.'))
        if not self.env.su and call.company_id not in self.env.companies:
            raise AccessError(_('Use an enabled legal entity.'))
        call._mg_touch_agency()
        scope = call.voyage_id._mg_cargo_capture_vessel_ids()
        if values.get('name', 'New') not in ('New', False):
            raise AccessError(_('Agency references are generated by the server.'))
        label = self.env['ir.sequence'].with_company(call.company_id).next_by_code(self._name)
        if not label:
            raise UserError(_('Configure an agency document sequence before creating records.'))
        values.update(port_call_id=call.id, company_id=call.company_id.id, name=label,
            approval_voyage_id=call.voyage_id.id, captured_vessel_ids=[Command.set(scope)], sealed=False)
        return values

    def write(self, vals):
        if self._agency_controls() & vals.keys() or 'port_call_id' in vals:
            raise AccessError(_('Agency source bindings and provenance are permanent.'))
        if self._approval_material_fields() & vals.keys():
            self._assert_draft()
        return super().write(vals)

    def _approval_material_payload(self):
        self.ensure_one(); self.check_access('read')
        payload = super()._approval_material_payload()
        call = self.port_call_id
        call.check_access('read')
        files = self.env['ir.attachment'].search([('res_model', '=', self._name), ('res_id', '=', self.id)]).sorted('id')
        evidence = []
        for file in files:
            if file.type != 'binary' or file.url or not file.raw or sha1(file.raw).hexdigest() != file.checksum:
                raise ValidationError(_('Agency evidence needs private stored bytes matching its checksum.'))
            evidence.append({'id': file.id, 'checksum': file.checksum, 'name': file.name})
        payload.update(captured_vessel_ids=sorted(self.captured_vessel_ids.ids),
            port_source={'id': call.id, 'company_id': call.company_id.id,
                'voyage_id': call.voyage_id.id, 'vessel_id': call.voyage_id.vessel_id.id, 'port_id': call.port_id.id,
                'planned_start': fields.Datetime.to_string(call.planned_start),
                'planned_end': fields.Datetime.to_string(call.planned_end),
                'terminal_name': call.terminal_name,
                'agent_id': call.agent_id.id or self.partner_id.id},
            stored_evidence=evidence)
        return payload

    def _submit_approval(self, emergency=False, revalidation=False):
        self._capture_scope()
        result = super()._submit_approval(emergency=emergency, revalidation=revalidation)
        for record in self:
            self.env['ir.attachment'].search([('res_model', '=', record._name),
                ('res_id', '=', record.id)])._mg_freeze_agency()
        return result

    def action_approve(self):
        result = super().action_approve()
        for record in self:
            if record._approval_is_valid():
                super(PortApproval, record).write({'sealed': True})
        return result

    def action_reset_approval(self):
        if any(r.sealed for r in self):
            raise UserError(_('An approved economic version cannot be reset to mutable draft.'))
        return super().action_reset_approval()

    def unlink(self):
        if any(r.sealed or r.approval_revision for r in self):
            raise UserError(_('Preserve agency documents and their approval history.'))
        return super().unlink()


class Appointment(models.Model):
    _name = 'mg.port.agency.appointment'
    _inherit = 'mg.port.approval.mixin'
    _description = 'Versioned Port Agency Appointment'
    _order = 'id desc'

    partner_id = fields.Many2one('res.partner', string='Appointed Agent', required=True,
        check_company=True, ondelete='restrict', tracking=True)
    currency_id = fields.Many2one('res.currency', related='company_id.currency_id',
        store=True, readonly=True, required=True, default=None)
    amount = fields.Monetary(readonly=True, default=0)
    effective_from = fields.Date(required=True, tracking=True)
    effective_until = fields.Date(tracking=True)
    activated_at = fields.Datetime(readonly=True, copy=False)
    activated_by_id = fields.Many2one('res.users', readonly=True, copy=False, ondelete='restrict')
    pda_ids = fields.One2many('mg.port.pda', 'appointment_id', readonly=True)
    state = fields.Selection(selection_add=[('in_progress', 'Appointed'), ('closed', 'Closed')],
        ondelete={'in_progress': 'set default', 'closed': 'set default'})

    def _agency_controls(self):
        return super()._agency_controls() | {'activated_at', 'activated_by_id'}

    def _approval_material_fields(self):
        return super()._approval_material_fields() | {'effective_from', 'effective_until'}

    @api.model_create_multi
    def create(self, vals_list):
        prepared = []
        for incoming in vals_list:
            if incoming.get('amount', 0) != 0:
                raise AccessError(_('Appointment approval does not grant a financial amount.'))
            values = self._source_values(incoming)
            if self.env['mg.voyage'].browse(self.env['mg.voyage.port.call'].browse(values['port_call_id']).voyage_id.id).state in ('financial_review', 'closed'):
                raise UserError(_('Reopen voyage planning before creating a new appointment after handover.'))
            values.update(amount=0, currency_id=self.env['res.company'].browse(values['company_id']).currency_id.id)
            prepared.append(values)
        return super().create(prepared)

    def write(self, vals):
        if {'amount', 'currency_id'} & vals.keys():
            raise AccessError(_('Appointment approval has no independent financial amount or currency.'))
        return super().write(vals)

    @api.constrains('effective_from', 'effective_until', 'partner_id', 'port_call_id')
    def _check_terms(self):
        for record in self:
            if record.effective_until and record.effective_until < record.effective_from:
                raise ValidationError(_('Appointment end cannot precede its effective start.'))
            record.partner_id.check_access('read')
            if record.port_call_id.agent_id and record.partner_id != record.port_call_id.agent_id:
                raise ValidationError(_('The appointment must match the planned agent; revise the authorized port plan first.'))

    def _check_approver(self):
        if not self.env.user.has_group(MANAGER):
            raise AccessError(_('Agency appointment approval requires the agency manager role.'))
        principal, grant = super()._check_approver()
        if not principal.has_group(MANAGER):
            raise AccessError(_('The represented approver must hold agency appointment authority.'))
        if any(user.partner_id.commercial_partner_id == self.partner_id.commercial_partner_id
                for user in (self.env.user | principal)):
            raise AccessError(_('The appointed agent and related contacts cannot approve their own appointment.'))
        return principal, grant

    def action_activate(self):
        self.check_access('write')
        if not self.env.user.has_group(MANAGER):
            raise AccessError(_('Agency activation requires the agency manager role.'))
        for record in self:
            record.port_call_id._mg_touch_agency(); record._require_approved()
            today = fields.Date.today()
            if record.effective_from > today or (record.effective_until and record.effective_until < today):
                raise UserError(_('The appointment is outside its effective dates.'))
            competing = self.sudo().with_context(active_test=False).search_count([
                ('port_call_id', '=', record.port_call_id.id), ('id', '!=', record.id),
                ('state', '=', 'in_progress')])
            if competing:
                raise UserError(_('This port call already has an active appointment.'))
            record._transition('in_progress', {'approved'})
            super(PortApproval, record).write({'activated_at': fields.Datetime.now(), 'activated_by_id': self.env.uid})
        return True

    def _require_active(self):
        self.check_access('read')
        for record in self:
            record._require_approved()
            if (not record.active or record.state != 'in_progress' or record.effective_from > fields.Date.today()
                    or (record.effective_until and record.effective_until < fields.Date.today())):
                raise UserError(_('A current independently approved active agency appointment is required.'))

    def action_pdas(self):
        self.ensure_one(); self.check_access('read')
        return {'type': 'ir.actions.act_window', 'name': _('Proforma Disbursement Accounts'),
            'res_model': 'mg.port.pda', 'view_mode': 'list,form',
            'domain': [('appointment_id', '=', self.id)], 'context': {'default_appointment_id': self.id}}

    def action_close(self):
        self.check_access('write')
        if not self.env.user.has_group(MANAGER):
            raise AccessError(_('Agency case closure requires the agency manager role.'))
        for record in self:
            record.port_call_id._mg_touch_agency()
            if record.state != 'in_progress' or not record.activated_at or record.port_call_id.state != 'departed':
                raise UserError(_('Close an activated appointment only after actual port departure.'))
            # IDs only: do not silently ignore agency records hidden by a
            # broader captured scope. Actual quote/claim data stays original-user.
            ids = self.env['mg.port.pda'].sudo().with_context(active_test=False, prefetch_fields=False).search([
                ('appointment_id', '=', record.id)]).ids
            pdas = self.env['mg.port.pda'].with_context(active_test=False).browse(ids)
            if not pdas.has_access('read'):
                raise AccessError(_('Agency closure requires access to all related account sources.'))
            for pda in pdas:
                if pda.state == 'cancelled':
                    continue
                fda_ids = self.env['mg.port.fda'].sudo().with_context(active_test=False, prefetch_fields=False).search([
                    ('pda_id', '=', pda.id), ('state', '!=', 'cancelled')]).ids
                fdas = self.env['mg.port.fda'].with_context(active_test=False).browse(fda_ids)
                if not fdas.has_access('read'):
                    raise AccessError(_('Agency closure requires access to all related final claims.'))
                if not fdas or any(fda.state != 'closed' for fda in fdas):
                    raise UserError(_('Close the accounting-reviewed final claims before closing the agency appointment.'))
            record._transition('closed', {'in_progress'})
        return True

    def action_cancel(self):
        self.check_access('write')
        if not self.env.user.has_group(MANAGER):
            raise AccessError(_('Agency cancellation requires the agency manager role.'))
        for record in self:
            record.port_call_id._mg_touch_agency()
            if self.env['mg.port.pda'].sudo().search_count([
                    ('appointment_id', '=', record.id), ('state', '!=', 'cancelled')]):
                raise UserError(_('Resolve related agency accounts before cancelling their appointment.'))
            record._transition('cancelled', {'draft', 'pending', 'approved', 'rejected', 'in_progress'})
        return True
