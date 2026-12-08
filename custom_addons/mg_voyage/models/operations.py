"""SP05: append-only operational evidence on existing voyages."""
import json
from math import isfinite

from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError

PLAN_STATES = ('draft', 'planned', 'rejected')
ACTIVE_STATES = ('ready', 'in_progress', 'suspended')
MANUAL_TYPES = ('budget', 'forecast', 'exception')
SERVER_TYPES = ('readiness', 'start', 'leg_start', 'leg_end', 'port_arrive', 'port_depart', 'complete', 'financial_review', 'close', 'reopen', 'report_revision')


class Voyage(models.Model):
    _inherit = 'mg.voyage'

    operation_control_enabled = fields.Boolean(string='Enhanced voyage control', default=False, copy=False,
        tracking=True, help='Enable during planning. Existing voyages keep their previous workflow until explicitly enabled.')
    operation_revision = fields.Integer(default=0, readonly=True, copy=False)
    operation_record_ids = fields.One2many('mg.voyage.operation.record', 'voyage_id', copy=False)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if 'operation_revision' in vals:
                raise AccessError(_('Operational revision is server-controlled.'))
            vals['operation_revision'] = 0
        return super().create(vals_list)

    def write(self, vals):
        if 'operation_revision' in vals:
            raise AccessError(_('Operational revision is server-controlled.'))
        if 'operation_control_enabled' in vals:
            self.check_access('write')
            self.lock_for_update()
            if any(v.state not in PLAN_STATES or v.actual_start or v.operation_record_ids for v in self):
                raise UserError(_('Enhanced control can only be configured before execution and evidence capture.'))
        return super().write(vals)

    def _approval_material_fields(self):
        return super()._approval_material_fields() | {'operation_control_enabled'}

    def _approval_material_payload(self):
        payload = super()._approval_material_payload()
        if not self.operation_control_enabled:
            payload.pop('operation_control_enabled', None)
        return payload

    def _sp05_lock_operation(self):
        self.check_access('write')
        self.lock_for_update()
        for voyage in self:
            # Updating the shared row forces stale repeatable-read transactions
            # to retry rather than reading an obsolete operational journal.
            super(Voyage, voyage).write({'operation_revision': voyage.operation_revision + 1})
            voyage.flush_recordset(['operation_revision'])

    def _sp05_capture(self, kind, note, **extra):
        self.ensure_one()
        return self.env['mg.voyage.operation.record']._capture(self, kind, note, **extra)

    def _readiness_errors(self):
        self.ensure_one()
        errors = super()._readiness_errors()
        if not self.operation_control_enabled:
            return errors
        if self.voyage_type in ('ballast', 'positioning'):
            cargo_error = _('At least one cargo allocation is required.')
            errors = [error for error in errors if error != cargo_error]
        if self.voyage_type == 'ballast' and self.cargo_ids:
            errors.append(_('A ballast voyage cannot have cargo allocations.'))
        legs = self.leg_ids.sorted(lambda leg: (leg.sequence, leg.id))
        if legs:
            if legs[0].origin_id != self.origin_id or legs[-1].destination_id != self.destination_id:
                errors.append(_('Leg endpoints must match the voyage origin and destination.'))
            for first, second in zip(legs, legs[1:]):
                if first.destination_id != second.origin_id or first.planned_end > second.planned_start:
                    errors.append(_('Voyage legs must form an ordered, connected itinerary.'))
                    break
        if self.voyage_type == 'multiport' and len(self.port_call_ids) < 2:
            errors.append(_('A multiport voyage requires at least two planned port calls.'))
        return errors

    def action_check_readiness_evidence(self):
        for voyage in self:
            voyage._sp05_lock_operation()
            if voyage.state not in ('approved', 'ready'):
                raise UserError(_('Readiness evidence requires an approved or ready voyage.'))
            voyage._require_approved()
            errors = voyage._readiness_errors()
            voyage._sp05_capture('readiness', '\n'.join(errors) if errors else _('Readiness checks passed.'),
                                 passed=not errors)
        return True

    def action_ready(self):
        controlled = self.filtered('operation_control_enabled')
        controlled._sp05_lock_operation()
        result = super().action_ready()
        for voyage in controlled:
            voyage._sp05_capture('readiness', _('Readiness checks passed.'), passed=True)
        return result

    def action_start(self):
        controlled = self.filtered('operation_control_enabled')
        controlled._sp05_lock_operation()
        result = super().action_start()
        for voyage in controlled:
            voyage._sp05_capture('start', _('Voyage started.'), passed=True)
        return result

    def action_complete(self):
        controlled = self.filtered('operation_control_enabled')
        controlled._sp05_lock_operation()
        for voyage in controlled:
            if any(leg.leg_state != 'completed' for leg in voyage.leg_ids):
                raise UserError(_('Complete all voyage legs before operational completion.'))
            if any(call.call_state != 'departed' for call in voyage.port_call_ids):
                raise UserError(_('Complete all planned port calls before operational completion.'))
        result = super().action_complete()
        for voyage in controlled:
            voyage._sp05_capture('complete', _('Operational voyage completed.'), passed=True)
        return result

    def action_financial_review(self):
        controlled = self.filtered('operation_control_enabled')
        controlled._sp05_lock_operation()
        result = super().action_financial_review()
        for voyage in controlled:
            voyage._sp05_capture('financial_review', voyage.financial_review_note or _('Financial review initiated.'))
        return result

    def action_close(self):
        controlled = self.filtered('operation_control_enabled')
        controlled._sp05_lock_operation()
        result = super().action_close()
        for voyage in controlled:
            voyage._sp05_capture('close', voyage.close_note, passed=True)
        return result

    def action_reopen(self):
        controlled = self.filtered('operation_control_enabled')
        controlled._sp05_lock_operation()
        result = super().action_reopen()
        for voyage in controlled:
            voyage._sp05_capture('reopen', voyage.reopen_reason)
        return result

    def action_replan(self):
        if any(v.operation_control_enabled and v.actual_start for v in self):
            raise UserError(_('Executed controlled voyages require a reviewed amendment; direct replanning is disabled.'))
        return super().action_replan()


class VoyageLeg(models.Model):
    _inherit = 'mg.voyage.leg'

    execution_record_ids = fields.One2many('mg.voyage.operation.record', 'leg_id', copy=False)
    leg_state = fields.Selection([('planned', 'Planned'), ('in_progress', 'In progress'),
        ('completed', 'Completed')], compute='_compute_leg_execution')
    actual_departure = fields.Datetime(compute='_compute_leg_execution')
    actual_arrival = fields.Datetime(compute='_compute_leg_execution')

    @api.depends('execution_record_ids.record_type', 'execution_record_ids.recorded_at')
    def _compute_leg_execution(self):
        for leg in self:
            starts = leg.execution_record_ids.filtered(lambda r: r.record_type == 'leg_start')
            ends = leg.execution_record_ids.filtered(lambda r: r.record_type == 'leg_end')
            leg.actual_departure = starts[:1].recorded_at if starts else False
            leg.actual_arrival = ends[:1].recorded_at if ends else False
            leg.leg_state = 'completed' if ends else 'in_progress' if starts else 'planned'

    def _record_leg_clock(self, ending=False):
        self.ensure_one()
        self.check_access('write')
        voyage = self.voyage_id
        voyage._sp05_lock_operation()
        if not voyage.operation_control_enabled or voyage.state != 'in_progress':
            raise UserError(_('Leg clocks require an enabled voyage in progress.'))
        voyage._require_approved()
        ordered = voyage.leg_ids.sorted(lambda leg: (leg.sequence, leg.id))
        if ending:
            if self.leg_state != 'in_progress':
                raise UserError(_('Only a started leg can be completed.'))
        else:
            if self.leg_state != 'planned' or any(leg.leg_state != 'completed' for leg in ordered[:ordered.ids.index(self.id)]):
                raise UserError(_('Complete preceding legs before starting this leg.'))
        voyage._sp05_capture('leg_end' if ending else 'leg_start',
                             _('Leg completed.') if ending else _('Leg started.'), leg_id=self.id)
        return True

    def action_start_leg(self):
        return self._record_leg_clock()

    def action_complete_leg(self):
        return self._record_leg_clock(ending=True)

    def write(self, vals):
        if {'execution_record_ids', 'leg_state', 'actual_departure', 'actual_arrival'} & vals.keys():
            raise AccessError(_('Leg clocks are generated by operational actions.'))
        if any(leg.execution_record_ids for leg in self):
            raise UserError(_('Executed legs retain their original plan and history.'))
        return super().write(vals)


class VoyagePortCall(models.Model):
    _inherit = 'mg.voyage.port.call'

    def _record_clock(self, departure=False):
        self.ensure_one()
        self.voyage_id._sp05_lock_operation()
        result = super()._record_clock(departure=departure)
        if self.voyage_id.operation_control_enabled:
            self.voyage_id._sp05_capture('port_depart' if departure else 'port_arrive',
                _('Port departure recorded.') if departure else _('Port arrival recorded.'), port_call_id=self.id)
        return result


class VoyageOperationRecord(models.Model):
    _name = 'mg.voyage.operation.record'
    _description = 'Immutable Voyage Operational Evidence'
    _inherit = 'mg.company.mixin'
    _check_company_auto = True
    _order = 'revision desc, id desc'
    _rec_name = 'record_type'

    voyage_id = fields.Many2one('mg.voyage', required=True, check_company=True, ondelete='restrict', index=True)
    record_type = fields.Selection([
        ('budget', 'Budget snapshot'), ('forecast', 'Operational forecast'), ('exception', 'Operational exception'),
        ('readiness', 'Readiness assessment'), ('start', 'Voyage start'),
        ('leg_start', 'Leg departure'), ('leg_end', 'Leg arrival'),
        ('port_arrive', 'Port arrival'), ('port_depart', 'Port departure'), ('complete', 'Operational completion'),
        ('financial_review', 'Financial review'), ('close', 'Administrative closure'), ('reopen', 'Reopening'),
        ('report_revision', 'Operational report revision'),
    ], required=True, index=True)
    revision = fields.Integer(required=True, readonly=True, copy=False)
    recorded_at = fields.Datetime(required=True, readonly=True, copy=False)
    actor_id = fields.Many2one('res.users', required=True, readonly=True, ondelete='restrict', copy=False)
    leg_id = fields.Many2one('mg.voyage.leg', check_company=True, ondelete='restrict')
    port_call_id = fields.Many2one('mg.voyage.port.call', check_company=True, ondelete='restrict')
    report_id = fields.Many2one('mg.voyage.noon.report', check_company=True, ondelete='restrict', readonly=True, copy=False)
    report_snapshot = fields.Json(readonly=True, copy=False)
    report_snapshot_text = fields.Text(compute='_compute_report_snapshot_text')
    analytic_account_id = fields.Many2one('account.analytic.account', check_company=True, readonly=True, ondelete='restrict')
    currency_id = fields.Many2one('res.currency', required=True, readonly=True)
    forecast_start = fields.Datetime()
    forecast_end = fields.Datetime()
    budget_revenue = fields.Monetary(currency_field='currency_id')
    budget_cost = fields.Monetary(currency_field='currency_id')
    passed = fields.Boolean(readonly=True)
    note = fields.Text(required=True)
    _unique_revision = models.Constraint('UNIQUE(voyage_id, revision)', 'Operational evidence revision must be unique.')

    @api.depends('report_snapshot')
    def _compute_report_snapshot_text(self):
        for record in self:
            record.report_snapshot_text = json.dumps(record.report_snapshot, ensure_ascii=False, indent=2, sort_keys=True) if record.report_snapshot else False

    @api.model_create_multi
    def create(self, vals_list):
        result = self.browse()
        allowed = {'voyage_id', 'record_type', 'note', 'leg_id', 'port_call_id',
                   'forecast_start', 'forecast_end', 'budget_revenue', 'budget_cost'}
        defaults = self.default_get(['voyage_id', 'record_type'])
        for supplied in vals_list:
            if set(supplied) - allowed:
                raise AccessError(_('Only operational input fields may be supplied.'))
            vals = dict(supplied)
            kind = vals.get('record_type', defaults.get('record_type'))
            if kind not in MANUAL_TYPES:
                raise AccessError(_('This evidence type is generated by the server.'))
            voyage = self.env['mg.voyage'].browse(vals.get('voyage_id', defaults.get('voyage_id'))).exists()
            if not voyage:
                raise ValidationError(_('A voyage is required.'))
            voyage._sp05_lock_operation()
            if not voyage.operation_control_enabled:
                raise UserError(_('Enable enhanced voyage control during planning first.'))
            if kind == 'budget':
                if voyage.state not in PLAN_STATES or not self.env.user.has_group('mg_logistics_core.group_logistics_manager'):
                    raise AccessError(_('A logistics manager may record budgets during planning only.'))
                if not voyage.analytic_account_id:
                    raise ValidationError(_('Set a voyage analytic account before capturing a budget.'))
            elif voyage.state not in ACTIVE_STATES:
                raise UserError(_('Forecasts and exceptions require an active operational voyage.'))
            result |= self._capture(voyage, kind, vals.get('note'), **{
                key: vals.get(key, False) for key in ('leg_id', 'port_call_id', 'forecast_start', 'forecast_end',
                                                      'budget_revenue', 'budget_cost')})
        return result

    @api.model
    def _capture(self, voyage, kind, note, **extra):
        voyage.ensure_one()
        voyage.check_access('write')
        if kind not in MANUAL_TYPES + SERVER_TYPES:
            raise ValidationError(_('Unknown operational evidence type.'))
        if not (note or '').strip():
            raise ValidationError(_('An evidence description is required.'))
        # Each capture takes a fresh revision. Explicit defaults neutralize
        # caller-supplied default_* context on the server-managed evidence.
        voyage._sp05_lock_operation()
        values = dict(voyage_id=voyage.id, company_id=voyage.company_id.id, record_type=kind,
            revision=voyage.operation_revision, recorded_at=fields.Datetime.now(), actor_id=self.env.uid,
            analytic_account_id=voyage.analytic_account_id.id, currency_id=voyage.currency_id.id,
            note=note, leg_id=False, port_call_id=False, forecast_start=False, forecast_end=False,
            budget_revenue=0, budget_cost=0, passed=False, report_id=False, report_snapshot=False)
        values.update(extra)
        return super(VoyageOperationRecord, self).create([values])

    @api.constrains('record_type', 'voyage_id', 'leg_id', 'port_call_id', 'forecast_start',
                    'forecast_end', 'budget_revenue', 'budget_cost', 'company_id', 'report_id', 'report_snapshot')
    def _check_evidence_payload(self):
        for rec in self:
            if rec.company_id != rec.voyage_id.company_id:
                raise ValidationError(_('Evidence company must match voyage company.'))
            for target in (rec.leg_id, rec.port_call_id):
                if target:
                    target.check_access('read')
                    if target.voyage_id != rec.voyage_id:
                        raise ValidationError(_('Evidence target must belong to the same voyage.'))
            if rec.record_type == 'report_revision':
                if not rec.report_id or not isinstance(rec.report_snapshot, dict):
                    raise ValidationError(_('Report revisions require a source report and a payload.'))
                rec.report_id.check_access('read')
                if rec.report_id.voyage_id != rec.voyage_id:
                    raise ValidationError(_('Report revisions must belong to the same voyage.'))
            elif rec.report_id or rec.report_snapshot:
                raise ValidationError(_('Report revision data belong only to report evidence.'))
            if rec.leg_id and rec.port_call_id:
                raise ValidationError(_('Choose a leg or a port call, not both.'))
            if rec.record_type in ('leg_start', 'leg_end') and not rec.leg_id:
                raise ValidationError(_('A leg clock requires a leg.'))
            if rec.record_type in ('port_arrive', 'port_depart') and not rec.port_call_id:
                raise ValidationError(_('A port clock requires a port call.'))
            if rec.record_type == 'forecast':
                if not rec.forecast_start or not rec.forecast_end or rec.forecast_start > rec.forecast_end:
                    raise ValidationError(_('Forecast start and end must be supplied in chronological order.'))
            elif rec.forecast_start or rec.forecast_end:
                raise ValidationError(_('Forecast clocks belong only to a forecast record.'))
            if not all(isfinite(n) and n >= 0 for n in (rec.budget_revenue, rec.budget_cost)):
                raise ValidationError(_('Budget values must be finite and nonnegative.'))
            if rec.record_type not in ('budget', 'forecast') and (rec.budget_revenue or rec.budget_cost):
                raise ValidationError(_('Amounts belong to budget or forecast records.'))

    def write(self, vals):
        raise AccessError(_('Operational evidence is append-only.'))

    @api.ondelete(at_uninstall=False)
    def _prevent_evidence_deletion(self):
        raise AccessError(_('Operational evidence cannot be deleted.'))


class VoyageOperationalReport(models.Model):
    _inherit = 'mg.voyage.noon.report'

    correction_reason = fields.Text(copy=False, help='A manager must give a reason for each correction of a controlled voyage report.')
    revision_record_ids = fields.One2many('mg.voyage.operation.record', 'report_id', copy=False, readonly=True)
    _sp05_payload_fields = frozenset({
        'reported_at', 'report_type', 'event_id', 'port_id', 'position_recorded',
        'latitude', 'longitude', 'sailing_hours', 'distance_nm', 'speed_knots',
        'fuel_consumed_tonnes', 'rob_tonnes', 'fuel_received_tonnes',
        'weather_note', 'equipment_note', 'forecast_eta', 'remarks',
    })

    def _sp05_report_payload(self):
        self.ensure_one()
        payload = {}
        for name in sorted(self._sp05_payload_fields):
            value = self[name]
            field = self._fields[name]
            if field.type == 'many2one':
                value = value.id or False
            elif field.type == 'datetime':
                value = fields.Datetime.to_string(value) if value else False
            payload[name] = value
        if self.event_id:
            self.event_id.check_access('read')
            payload['event_occurred_at'] = fields.Datetime.to_string(self.event_id.occurred_at)
            payload['event_type'] = self.event_id.event_type
        return payload

    def _sp05_capture_report_revision(self, reason):
        for report in self:
            report.check_access('read')
            report.voyage_id._sp05_capture('report_revision', reason,
                report_id=report.id, report_snapshot=report._sp05_report_payload())

    @api.model_create_multi
    def create(self, vals_list):
        defaults = self.default_get(['voyage_id'])
        parents = self.env['mg.voyage'].browse([
            vals.get('voyage_id', defaults.get('voyage_id')) for vals in vals_list
            if vals.get('voyage_id', defaults.get('voyage_id'))])
        parents._sp05_lock_operation()
        for vals in vals_list:
            if 'revision_record_ids' in vals or vals.get('correction_reason'):
                raise AccessError(_('Initial report revisions are generated by the server.'))
            vals.update(correction_reason=False, revision_record_ids=[])
        records = super().create(vals_list)
        records.filtered('voyage_id.operation_control_enabled')._sp05_capture_report_revision(_('Initial operational report.'))
        return records

    def write(self, vals):
        self.check_access('write')
        if 'revision_record_ids' in vals:
            raise AccessError(_('Report revision history is server-controlled.'))
        self.mapped('voyage_id')._sp05_lock_operation()
        controlled = self.filtered('voyage_id.operation_control_enabled')
        if controlled and (self._sp05_payload_fields & vals.keys() or 'correction_reason' in vals):
            if not self.env.user.has_group('mg_logistics_core.group_logistics_manager'):
                raise AccessError(_('Only an operations manager can correct a controlled report.'))
            if not (vals.get('correction_reason') or '').strip() or not self._sp05_payload_fields & vals.keys():
                raise ValidationError(_('Supply a correction reason together with the corrected report data.'))
            controlled.filtered(lambda r: not r.revision_record_ids)._sp05_capture_report_revision(
                _('Pre-correction baseline of an existing report.'))
            result = super().write(vals)
            controlled._sp05_capture_report_revision(vals['correction_reason'])
            return result
        return super().write(vals)

    def unlink(self):
        self.check_access('unlink')
        self.mapped('voyage_id')._sp05_lock_operation()
        if any(report.voyage_id.operation_control_enabled or report.revision_record_ids for report in self):
            raise AccessError(_('Controlled reports retain their original identity and revisions.'))
        return super().unlink()


class VoyageEvent(models.Model):
    _inherit = 'mg.voyage.event'

    def write(self, vals):
        self.check_access('write')
        self.mapped('voyage_id')._sp05_lock_operation()
        return super().write(vals)

    def unlink(self):
        self.check_access('unlink')
        self.mapped('voyage_id')._sp05_lock_operation()
        return super().unlink()
