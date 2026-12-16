"""Native reviewed laytime statements; calculated amounts are not GL balances."""
from datetime import timedelta, timezone
from decimal import Decimal
from hashlib import sha256
import json
from math import isfinite

from odoo import api, Command, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError
from .engine import Calendar, ExceptionPeriod, Operation, calculate, serialise, CalculationError

MANAGER = 'mg_laytime_claims.group_laytime_manager'
NUMBERS = {'notice_hours', 'demurrage_rate', 'despatch_rate', 'reversible_hours',
    'loading_hours', 'discharging_hours'}
AUDIT = {'create_uid', 'create_date', 'write_uid', 'write_date'}


def numeric(values, names):
    for name in names & values.keys():
        try:
            value = float(values[name])
        except (TypeError, ValueError, OverflowError):
            raise ValidationError('Use explicit finite nonnegative numeric terms.') from None
        if isinstance(values[name], bool) or not isfinite(value) or value < 0:
            raise ValidationError('Use explicit finite nonnegative numeric terms.')


def clock(value):
    return fields.Datetime.to_datetime(value).replace(tzinfo=timezone.utc)


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=True,
        allow_nan=False).encode()).hexdigest()


class LaytimeCase(models.Model):
    _name = 'mg.laytime.case'
    _inherit = 'mg.approval.mixin'
    _description = 'Versioned Contractual Laytime Statement'
    _check_company_auto = True
    _order = 'id desc'

    active = fields.Boolean(default=True)
    voyage_id = fields.Many2one('mg.voyage', required=True, readonly=True, check_company=True, ondelete='restrict', index=True)
    fixture_id = fields.Many2one('mg.charter.fixture', related='voyage_id.fixture_id', store=True, readonly=True, check_company=True)
    vessel_id = fields.Many2one('mg.vessel', related='voyage_id.vessel_id', store=True, readonly=True, check_company=True)
    company_id = fields.Many2one('res.company', related='voyage_id.company_id', store=True, readonly=True, default=None, index=True)
    partner_id = fields.Many2one('res.partner', related='fixture_id.partner_id', store=True, readonly=True, default=None, check_company=True)
    currency_id = fields.Many2one('res.currency', related='fixture_id.currency_id', store=True, readonly=True, required=True, default=None)
    approval_voyage_id = fields.Many2one('mg.voyage', related='voyage_id', store=True, readonly=True, default=None, check_company=True)
    contract_reference = fields.Text(required=True, tracking=True)
    terms_confirmed = fields.Boolean(string='I have checked these terms against the actual contract', copy=False)
    commencement = fields.Selection([('notice', 'NOR plus elapsed notice'),
        ('later', 'Later of notice expiry and actual operation start'), ('operation', 'Actual operation start')], required=True)
    require_nor_acceptance = fields.Boolean(string='Contract requires recorded NOR acceptance')
    notice_hours = fields.Float(string='Contract Notice (elapsed hours)', digits=(16, 6))
    counting_mode = fields.Selection([('continuous', 'Continuous'), ('weekly', 'Contract Working Calendar')], required=True)
    calendar_timezone = fields.Char(string='Contract Calendar IANA Timezone')
    dst_policy = fields.Selection([('reject', 'Reject ambiguous local boundary'),
        ('earlier', 'Use earlier UTC occurrence'), ('later', 'Use later UTC occurrence')], required=True)
    exception_mode = fields.Selection([('override', 'Explicit exception overrides calendar'),
        ('multiply', 'Exception factor multiplies calendar')], required=True)
    demurrage_calendar = fields.Boolean(string='Continue applying the working calendar on demurrage')
    despatch_basis = fields.Selection([('working', 'Working Time Saved'), ('all', 'All Time Saved with Explicit Expiry Horizon')], required=True)
    pooling = fields.Selection([('separate', 'Independent Port Operations'), ('reversible', 'Reversible All Operations'),
        ('by_operation', 'Reversible by Loading / Discharging')], required=True)
    reversible_hours = fields.Float(string='Reversible Total Allowed Hours', digits=(16, 6))
    loading_hours = fields.Float(string='Pooled Loading Allowed Hours', digits=(16, 6))
    discharging_hours = fields.Float(string='Pooled Discharging Allowed Hours', digits=(16, 6))
    demurrage_rate = fields.Monetary(string='Agreed Demurrage per24 Hours')
    despatch_rate = fields.Monetary(string='Agreed Despatch per24 Hours')
    operation_ids = fields.One2many('mg.laytime.operation', 'case_id')
    calendar_ids = fields.One2many('mg.laytime.calendar.window', 'case_id')
    exception_ids = fields.One2many('mg.laytime.exception', 'case_id')
    result_ids = fields.One2many('mg.laytime.result', 'case_id', readonly=True)
    calculation_id = fields.Many2one('mg.laytime.result', readonly=True, copy=False, check_company=True, ondelete='restrict')
    demurrage_amount = fields.Monetary(related='calculation_id.demurrage_amount', readonly=True)
    despatch_amount = fields.Monetary(related='calculation_id.despatch_amount', readonly=True)
    amount = fields.Monetary(compute='_compute_exposure', store=True, readonly=True,
        string='Gross Review Exposure', help='Sum of calculated demurrage and despatch, never an offset GL balance.')
    captured_vessel_ids = fields.Many2many('mg.vessel', readonly=True, copy=False, check_company=True)
    sealed = fields.Boolean(readonly=True, copy=False)
    revision = fields.Integer(default=1, required=True, readonly=True, copy=False)
    previous_id = fields.Many2one('mg.laytime.case', readonly=True, copy=False, check_company=True, ondelete='restrict')
    revision_reason = fields.Text(readonly=True, copy=False)
    next_revision_note = fields.Text(copy=False)
    _successor_unique = models.Constraint('UNIQUE(previous_id)', 'A laytime statement has one direct successor.')

    @api.depends('calculation_id.demurrage_amount', 'calculation_id.despatch_amount')
    def _compute_exposure(self):
        for record in self:
            record.amount = record.calculation_id.demurrage_amount + record.calculation_id.despatch_amount

    def _controls(self):
        return AUDIT | {'fixture_id', 'vessel_id', 'company_id', 'partner_id', 'currency_id', 'approval_voyage_id',
            'amount', 'calculation_id', 'demurrage_amount', 'despatch_amount', 'result_ids', 'captured_vessel_ids',
            'sealed', 'revision', 'previous_id', 'revision_reason'}

    def _term_fields(self):
        return NUMBERS | {'contract_reference', 'terms_confirmed', 'commencement', 'require_nor_acceptance',
            'counting_mode', 'calendar_timezone', 'dst_policy', 'exception_mode', 'demurrage_calendar',
            'despatch_basis', 'pooling', 'operation_ids', 'calendar_ids', 'exception_ids'}

    def _approval_material_fields(self):
        return super()._approval_material_fields() | self._term_fields() | {'name', 'voyage_id'}

    def _approval_child_fields(self, name):
        if name == 'operation_ids':
            return {'port_call_id', 'operation', 'nor_event_id', 'start_event_id', 'end_event_id',
                'accepted_at', 'acceptance_reference', 'allowed_hours', 'expiry_horizon_end', 'reference'}
        if name == 'calendar_ids':
            return {'weekday', 'start_minute', 'end_minute'}
        if name == 'exception_ids':
            return {'start_at', 'end_at', 'factor_percent', 'reference', 'applies', 'priority'}
        return super()._approval_child_fields(name)

    def _draft(self):
        self.check_access('write'); self.lock_for_update()
        if any(record.sealed or record.state not in ('draft', 'rejected') for record in self):
            raise UserError(_('Preserve reviewed terms and prepare a new statement revision.'))

    def _capture_scope(self):
        self.check_access('write'); self.lock_for_update()
        for record in self:
            record.fixture_id.check_access('read')
            scope = set(record.captured_vessel_ids.ids) | set(record.voyage_id._mg_cargo_capture_vessel_ids()) | set(record.fixture_id.vessel_ids.ids)
            assets = self.env['mg.vessel'].with_context(active_test=False).browse(sorted(scope))
            assets.check_access('read')
            if any(asset.company_id != record.company_id for asset in assets):
                raise ValidationError(_('All contractual assets must belong to the statement legal entity.'))
            super(LaytimeCase, record).write({'captured_vessel_ids': [Command.set(assets.ids)]})

    @api.model_create_multi
    def create(self, vals_list):
        prepared = []
        for incoming in vals_list:
            if self._controls() & incoming.keys() or any('default_' + name in self.env.context for name in self._controls()):
                raise AccessError(_('Laytime source, version and calculation provenance are server controlled.'))
            values = dict(incoming)
            numeric(values, NUMBERS)
            identifier = values.get('voyage_id', self.env.context.get('default_voyage_id'))
            if type(identifier) is not int or identifier <= 0:
                raise ValidationError(_('Select an existing source voyage.'))
            voyage = self.env['mg.voyage'].browse(identifier).exists()
            voyage.check_access('write'); voyage.lock_for_update()
            # Serialize creating the first contractual anchor with a stale
            # concurrent voyage rebinding, not only other case calculations.
            voyage._mg_touch_operations()
            fixture = voyage.fixture_id
            fixture.check_access('read')
            if not voyage or voyage.state == 'cancelled' or not fixture or fixture.state != 'fixed' or not fixture.fixed_at:
                raise UserError(_('Use a real voyage bound to a fixed commercial contract.'))
            if values.get('name', 'New') not in (False, 'New'):
                raise AccessError(_('Statement references are generated by the server.'))
            values.update(name=self.env['ir.sequence'].with_company(voyage.company_id).next_by_code(self._name),
                voyage_id=voyage.id, company_id=voyage.company_id.id, partner_id=fixture.partner_id.id,
                currency_id=fixture.currency_id.id, approval_voyage_id=voyage.id)
            prepared.append(values)
        records = super().create(prepared)
        records._capture_scope()
        return records

    def write(self, vals):
        if (self._controls() | {'voyage_id', 'name'}) & vals.keys():
            raise AccessError(_('Source identities and generated laytime facts cannot be overwritten.'))
        if self._term_fields() & vals.keys():
            self._draft(); numeric(vals, NUMBERS)
        return super().write(vals)

    def _inputs(self):
        self.ensure_one(); self.check_access('read')
        self.voyage_id.check_access('read'); self.fixture_id.check_access('read')
        if not self.terms_confirmed or not (self.contract_reference or '').strip() or not self.operation_ids:
            raise UserError(_('Confirm the actual contractual terms and source operations before calculating.'))
        if self.voyage_id.state == 'cancelled' or self.fixture_id.state != 'fixed' or not self.fixture_id.fixed_at:
            raise UserError(_('The statement must retain its actual fixed commercial source.'))
        for name in NUMBERS:
            if not isfinite(self[name]) or self[name] < 0:
                raise ValidationError(_('Contract rates and hours must be finite and nonnegative.'))
        calendar = None
        if self.counting_mode == 'weekly':
            if not self.calendar_ids or not self.calendar_timezone:
                raise UserError(_('Configure an explicit local working calendar.'))
            calendar = Calendar(self.calendar_timezone, tuple((int(row.weekday), row.start_minute, row.end_minute)
                for row in self.calendar_ids), self.dst_policy)
        exceptions = tuple(ExceptionPeriod(clock(row.start_at), clock(row.end_at), row._basis_points(),
            row.reference, row.applies, row.priority) for row in self.exception_ids)
        operations, allowances, horizons, facts = [], {}, {}, []
        for row in self.operation_ids.sorted('id'):
            row._check_sources()
            nor = row.accepted_at if self.require_nor_acceptance else row.nor_event_id.occurred_at
            if not nor or (self.require_nor_acceptance and not (row.acceptance_reference or '').strip()):
                raise UserError(_('Record the contractual NOR acceptance and its source reference.'))
            if nor < row.nor_event_id.occurred_at or nor > fields.Datetime.now():
                raise ValidationError(_('NOR acceptance must be an actual clock after tendering.'))
            notice = nor + timedelta(hours=self.notice_hours)
            start = notice if self.commencement == 'notice' else row.start_event_id.occurred_at
            if self.commencement == 'later':
                start = max(notice, start)
            end = row.end_event_id.service_end_at or row.end_event_id.occurred_at
            pool = str(row.id) if self.pooling == 'separate' else ('all' if self.pooling == 'reversible' else row.operation)
            hours = row.allowed_hours if self.pooling == 'separate' else (
                self.reversible_hours if self.pooling == 'reversible' else self[row.operation + '_hours'])
            allowances[pool] = str(Decimal(str(hours)) * 3600)
            if row.expiry_horizon_end:
                horizons[pool] = max(horizons.get(pool, clock(row.expiry_horizon_end)), clock(row.expiry_horizon_end))
            operations.append(Operation(clock(start), clock(end), pool, row.reference, calendar, exceptions))
            facts.append({'id': row.id, 'port_call_id': row.port_call_id.id,
                'nor_event_id': row.nor_event_id.id, 'start_event_id': row.start_event_id.id, 'end_event_id': row.end_event_id.id,
                'nor_at': fields.Datetime.to_string(row.nor_event_id.occurred_at),
                'operation_at': fields.Datetime.to_string(row.start_event_id.occurred_at),
                'completion_at': fields.Datetime.to_string(end), 'pool': pool,
                'start': start.isoformat(), 'end': end.isoformat(), 'reference': row.reference})
        payload = {'case_id': self.id, 'voyage_id': self.voyage_id.id, 'vessel_id': self.vessel_id.id,
            'company_id': self.company_id.id, 'fixture_id': self.fixture_id.id,
            'fixed_contract_snapshot_hash': self.fixture_id.approval_snapshot_hash,
            'currency_id': self.currency_id.id, 'contract_reference': self.contract_reference,
            'facts': facts, 'allowance_seconds': allowances,
            'terms': {name: self[name] for name in sorted(NUMBERS | {'commencement', 'require_nor_acceptance', 'counting_mode',
                'calendar_timezone', 'dst_policy', 'exception_mode', 'demurrage_calendar', 'despatch_basis', 'pooling'})},
            'calendar': [(row.weekday, row.start_minute, row.end_minute) for row in self.calendar_ids],
            'exceptions': [{'start': row.start_at.isoformat(), 'end': row.end_at.isoformat(), 'factor_bp': row._basis_points(),
                'reference': row.reference, 'applies': row.applies, 'priority': row.priority} for row in self.exception_ids],
            'horizons': {key: value.isoformat() for key, value in horizons.items()}}
        return payload, operations, allowances, horizons

    def action_calculate(self):
        self.ensure_one(); self._draft(); self._capture_scope(); self._approval_touch_content()
        payload, operations, allowances, horizons = self._inputs()
        fingerprint = digest(payload)
        previous = self.result_ids.filtered(lambda result: result.input_hash == fingerprint)
        if previous:
            result = previous[:1]
        else:
            try:
                output = calculate(operations, allowances, demurrage_rate=str(self.demurrage_rate),
                    despatch_rate=str(self.despatch_rate), demurrage_calendar=self.demurrage_calendar,
                    exception_mode=self.exception_mode, despatch_basis=self.despatch_basis, expiry_horizons=horizons)
            except CalculationError as error:
                raise ValidationError(str(error)) from None
            result = self.env['mg.laytime.result']._capture(self, payload, output)
            self._log_event('laytime_calculated', 'Immutable source-bound calculation snapshot created.')
        super(LaytimeCase, self).write({'calculation_id': result.id})
        return {'type': 'ir.actions.act_window', 'res_model': 'mg.laytime.result', 'res_id': result.id, 'view_mode': 'form'}

    def _approval_material_payload(self):
        self = self.with_context(lang=False)
        payload = super()._approval_material_payload()
        inputs, _, _, _ = self._inputs()
        payload.update(calculation_id=self.calculation_id.id or False, current_input_hash=digest(inputs),
            result_input_hash=self.calculation_id.input_hash or False, result_output_hash=self.calculation_id.output_hash or False,
            captured_vessel_ids=sorted(self.captured_vessel_ids.ids))
        return payload

    def _submit_approval(self, emergency=False, revalidation=False):
        self._capture_scope()
        for record in self:
            if not record.calculation_id or record.calculation_id.input_hash != digest(record._inputs()[0]):
                raise UserError(_('Calculate the current contractual inputs before independent review.'))
            if record.currency_id != record.company_id.currency_id and not self.env['res.currency.rate'].search_count([
                    ('currency_id', '=', record.currency_id.id), ('name', '<=', fields.Date.today()),
                    ('company_id', 'in', [False, record.company_id.root_id.id])], limit=1):
                raise UserError(_('Configure a dated native exchange rate before financial review.'))
        return super()._submit_approval(emergency=emergency, revalidation=revalidation)

    def _check_approver(self):
        if not self.env.user.has_group(MANAGER):
            raise AccessError(_('Laytime review requires the commercial claims manager role.'))
        principal, grant = super()._check_approver()
        if not principal.has_group(MANAGER) or any(user.partner_id.commercial_partner_id == self.partner_id.commercial_partner_id
                for user in (self.env.user | principal)):
            raise AccessError(_('An independent authorized commercial principal must review the statement.'))
        return principal, grant

    def action_approve(self):
        result = super().action_approve()
        for record in self:
            if record._approval_is_valid():
                super(LaytimeCase, record).write({'sealed': True})
        return result

    def action_reset_approval(self):
        if any(record.sealed for record in self):
            raise UserError(_('Preserve the approved statement and create a revision.'))
        return super().action_reset_approval()

    def action_new_revision(self, reason=None):
        self.ensure_one(); self.check_access('write'); self.lock_for_update()
        if not self.sealed or not self.env.user.has_group(MANAGER):
            raise AccessError(_('A commercial manager may revise an independently reviewed statement.'))
        text = reason if reason is not None else self.next_revision_note
        if not isinstance(text, str) or not text.strip():
            raise ValidationError(_('Explain why the contractual statement needs a new revision.'))
        if self.sudo().with_context(active_test=False).search_count([('previous_id', '=', self.id)]):
            raise UserError(_('The statement already has a successor.'))
        self._approval_touch_content()
        values = {name: self[name] for name in self._term_fields() - {'operation_ids', 'calendar_ids', 'exception_ids'}}
        for name in ('operation_ids', 'calendar_ids', 'exception_ids'):
            values[name] = [Command.create({field: row[field].id if row._fields[field].type == 'many2one' else row[field]
                for field in self._approval_child_fields(name)}) for row in self[name]]
        values.update(approval_department_id=self.approval_department_id.id, approval_risk_level=self.approval_risk_level,
            approval_budget_reference=self.approval_budget_reference)
        values.update(name=self.name, voyage_id=self.voyage_id.id, company_id=self.company_id.id,
            partner_id=self.partner_id.id, currency_id=self.currency_id.id, approval_voyage_id=self.voyage_id.id,
            revision=self.revision + 1, previous_id=self.id, revision_reason=text.strip())
        context = {key: value for key, value in self.env.context.items() if not key.startswith('default_')}
        successor = super(LaytimeCase, self.with_context(context)).create(values)
        successor._capture_scope()
        return {'type': 'ir.actions.act_window', 'res_model': self._name, 'res_id': successor.id, 'view_mode': 'form'}

    def unlink(self):
        raise AccessError(_('Archive contractual statements and their calculations instead of deleting history.'))


class Child(models.AbstractModel):
    _name = 'mg.laytime.child.mixin'
    _description = 'Source-bound Laytime Input'
    _check_company_auto = True
    case_id = fields.Many2one('mg.laytime.case', required=True, check_company=True, ondelete='restrict', index=True)
    company_id = fields.Many2one('res.company', related='case_id.company_id', store=True, index=True)

    def _check_input_targets(self, values):
        numeric(values, {'allowed_hours', 'factor_percent'})

    @api.model_create_multi
    def create(self, vals_list):
        for values in vals_list:
            if (AUDIT | {'company_id'}) & values.keys() or any('default_' + key in self.env.context for key in AUDIT | {'company_id'}):
                raise AccessError(_('Input provenance is generated by the actual source action.'))
            identifier = values.get('case_id', self.env.context.get('default_case_id'))
            if type(identifier) is not int or identifier <= 0:
                raise ValidationError(_('Select an existing contractual statement.'))
            parent = self.env['mg.laytime.case'].browse(identifier).exists()
            if not parent:
                raise ValidationError(_('Select an existing contractual statement.'))
            parent._draft(); parent._approval_touch_content()
            self._check_input_targets(values)
            values['case_id'] = parent.id
        return super().create(vals_list)

    def write(self, vals):
        if (AUDIT | {'company_id', 'case_id'}) & vals.keys():
            raise AccessError(_('Contractual input source bindings are permanent.'))
        self.case_id._draft(); self.case_id._approval_touch_content()
        self._check_input_targets(vals)
        return super().write(vals)

    def unlink(self):
        self.case_id._draft(); self.case_id._approval_touch_content()
        return super().unlink()


class OperationLine(models.Model):
    _name = 'mg.laytime.operation'
    _inherit = 'mg.laytime.child.mixin'
    _description = 'Contractual Port Laytime Operation'
    port_call_id = fields.Many2one('mg.voyage.port.call', required=True, check_company=True, ondelete='restrict')
    operation = fields.Selection([('loading', 'Loading'), ('discharging', 'Discharging')], required=True)
    reference = fields.Char(required=True)
    nor_event_id = fields.Many2one('mg.voyage.event', required=True, check_company=True, ondelete='restrict')
    start_event_id = fields.Many2one('mg.voyage.event', required=True, check_company=True, ondelete='restrict')
    end_event_id = fields.Many2one('mg.voyage.event', required=True, check_company=True, ondelete='restrict')
    accepted_at = fields.Datetime()
    acceptance_reference = fields.Char()
    allowed_hours = fields.Float(string='Independently Allowed Hours', digits=(16, 6))
    expiry_horizon_end = fields.Datetime(string='Notional Expiry Search Horizon')
    _port_operation_unique = models.Constraint('UNIQUE(case_id, port_call_id, operation)', 'Do not count one port operation twice.')

    def _check_input_targets(self, values):
        super()._check_input_targets(values)
        for name, model in [('port_call_id', 'mg.voyage.port.call'),
                ('nor_event_id', 'mg.voyage.event'), ('start_event_id', 'mg.voyage.event'), ('end_event_id', 'mg.voyage.event')]:
            identifier = values.get(name, self.env.context.get('default_' + name))
            if identifier:
                if type(identifier) is not int or identifier <= 0:
                    raise ValidationError(_('Select an existing filed source record.'))
                target = self.env[model].browse(identifier).exists()
                target.check_access('read')
                if not target:
                    raise ValidationError(_('Select an existing filed source record.'))
                if name == 'port_call_id':
                    target._mg_touch_agency()

    @api.constrains('port_call_id', 'nor_event_id', 'start_event_id', 'end_event_id', 'allowed_hours', 'case_id')
    def _check_sources(self):
        for row in self:
            row.port_call_id.check_access('read')
            if row.port_call_id.voyage_id != row.case_id.voyage_id or not isfinite(row.allowed_hours) or row.allowed_hours < 0:
                raise ValidationError(_('Operations must retain their actual voyage and nonnegative finite allowed time.'))
            for event in (row.nor_event_id | row.start_event_id | row.end_event_id):
                event.check_access('read')
                if not event.agency_event_kind or event.port_call_id != row.port_call_id:
                    raise ValidationError(_('Use immutable filed port facts belonging to this exact port call.'))
            if row.nor_event_id.agency_event_kind != 'nor':
                raise ValidationError(_('The source NOR must be a filed Notice of Readiness.'))
            if any(event.agency_event_kind not in ('sof', 'cargo_handling') for event in (row.start_event_id | row.end_event_id)):
                raise ValidationError(_('Operation clocks require filed SOF or cargo-handling facts.'))


class CalendarWindow(models.Model):
    _name = 'mg.laytime.calendar.window'
    _inherit = 'mg.laytime.child.mixin'
    _description = 'Contract Working Calendar Window'
    weekday = fields.Selection([(str(day), label) for day, label in enumerate(
        ('Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'))], required=True)
    start_minute = fields.Integer(required=True, string='Local Start Minute after Midnight')
    end_minute = fields.Integer(required=True, string='Local End Minute after Midnight')


class ExceptionLine(models.Model):
    _name = 'mg.laytime.exception'
    _inherit = 'mg.laytime.child.mixin'
    _description = 'Referenced Contract Counting Exception'
    start_at = fields.Datetime(required=True)
    end_at = fields.Datetime(required=True)
    factor_percent = fields.Float(required=True, digits=(5, 2), string='Counted Time (%)')
    reference = fields.Char(required=True, string='Contract Clause / SOF Reference')
    applies = fields.Selection([('laytime', 'Laytime'), ('demurrage', 'Demurrage'), ('both', 'Both')], required=True)
    priority = fields.Integer(required=True)

    def _basis_points(self):
        self.ensure_one()
        value = Decimal(str(self.factor_percent)) * 100
        if not value.is_finite() or value < 0 or value > 10000 or value != value.to_integral_value():
            raise ValidationError(_('Counted time must be0..100 percent with at most two decimal places.'))
        return int(value)


class Result(models.Model):
    _name = 'mg.laytime.result'
    _description = 'Immutable Laytime Calculation Snapshot'
    _check_company_auto = True
    _order = 'id desc'
    _rec_name = 'input_hash'
    case_id = fields.Many2one('mg.laytime.case', required=True, check_company=True, ondelete='restrict', index=True)
    company_id = fields.Many2one('res.company', related='case_id.company_id', store=True, index=True)
    currency_id = fields.Many2one('res.currency', related='case_id.currency_id', store=True)
    input_hash = fields.Char(required=True, readonly=True, index=True)
    output_hash = fields.Char(required=True, readonly=True)
    input_snapshot = fields.Json(required=True, readonly=True)
    output_snapshot = fields.Json(required=True, readonly=True)
    actor_id = fields.Many2one('res.users', required=True, readonly=True, ondelete='restrict')
    calculated_at = fields.Datetime(required=True, readonly=True)
    demurrage_amount = fields.Monetary(required=True, readonly=True)
    despatch_amount = fields.Monetary(required=True, readonly=True)
    _input_unique = models.Constraint('UNIQUE(case_id, input_hash)', 'An unchanged statement has one calculation snapshot.')

    @api.model_create_multi
    def create(self, vals_list):
        raise AccessError(_('Use the typed contractual calculation action.'))

    @api.model
    def _capture(self, source, inputs, output):
        source.ensure_one(); source._draft()
        if source._name != 'mg.laytime.case':
            raise AccessError(_('Use the actual contractual statement source.'))
        payload = serialise(output)
        context = {key: value for key, value in self.env.context.items() if not key.startswith('default_')}
        return super(Result, self.with_context(context)).create({'case_id': source.id, 'input_hash': digest(inputs),
            'output_hash': digest(payload), 'input_snapshot': inputs, 'output_snapshot': payload,
            'actor_id': self.env.uid, 'calculated_at': fields.Datetime.now(),
            'demurrage_amount': source.currency_id.round(float(output['demurrage_amount'])),
            'despatch_amount': source.currency_id.round(float(output['despatch_amount']))})

    def write(self, vals):
        raise AccessError(_('Calculation snapshots are immutable.'))

    def unlink(self):
        raise AccessError(_('Calculation history cannot be deleted.'))
