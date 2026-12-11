"""Versioned operational reports on the retained native maritime report model.

Receipt/revision metadata is server controlled. A UUID retry authorizes its
voyage before looking up a result and never rewrites previously received facts.
This model creates neither stock moves nor accounting entries.
"""
from datetime import datetime, timezone
from hashlib import sha256
import json
from math import isfinite
from uuid import UUID, uuid4

from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError


REPORT_TYPES = [
    ('noon', 'Noon Report'), ('departure', 'Departure Report'),
    ('arrival', 'Arrival Report'), ('in_port', 'In-Port Report'),
    ('loading', 'Loading Report'), ('discharging', 'Discharging Report'),
    ('bunker', 'Bunker Report'), ('delay', 'Delay Report'),
    ('end_sea', 'End of Sea Passage Report'), ('technical', 'Technical Status Report'),
]
FLOAT_FIELDS = frozenset({'latitude', 'longitude', 'sailing_hours', 'distance_nm',
    'fuel_consumed_tonnes', 'average_speed', 'running_hours', 'remaining_on_board_tonnes'})
TEXT_FIELDS = frozenset({'remarks', 'weather', 'equipment_status'})
DATETIME_FIELDS = frozenset({'reported_at', 'issued_at', 'updated_eta'})
RELATION_FIELDS = {'port_call_id': 'mg.voyage.port.call', 'leg_id': 'mg.voyage.leg'}
BUSINESS_FIELDS = FLOAT_FIELDS | TEXT_FIELDS | DATETIME_FIELDS | frozenset(RELATION_FIELDS) | {
    'report_type', 'position_reported'}
SERVER_FIELDS = frozenset({'state', 'source_uuid', 'payload_digest', 'received_at',
    'recorded_at', 'revision_number', 'previous_report_id', 'correction_reason',
    'filed_at', 'filed_by_id', 'filed_evidence',
    'create_date', 'create_uid', 'write_date', 'write_uid'})


class VoyageReport(models.Model):
    _inherit = 'mg.voyage.noon.report'

    report_type = fields.Selection(REPORT_TYPES, required=True, default='noon', index=True)
    position_reported = fields.Boolean(default=False,
        help='Checked only when the coordinates represent an observed position. An unchecked value means unknown position, including legacy records with unverified coordinates.')
    issued_at = fields.Datetime(help='Client-reported issue time in UTC; empty means unknown.')
    received_at = fields.Datetime(readonly=True, copy=False,
        help='Server receipt time. Legacy receipt time is not invented on upgrade.')
    recorded_at = fields.Datetime(related='create_date', readonly=True)
    source_uuid = fields.Char(readonly=True, copy=False, index=True,
        help='Canonical message UUID. Existing legacy rows retain an unknown identifier.')
    payload_digest = fields.Char(readonly=True, copy=False)
    revision_number = fields.Integer(readonly=True, default=1, copy=False)
    previous_report_id = fields.Many2one('mg.voyage.noon.report', readonly=True,
        check_company=True, ondelete='restrict', copy=False, index=True)
    correction_reason = fields.Text(readonly=True, copy=False)
    state = fields.Selection([('draft', 'Draft'), ('filed', 'Filed')],
        readonly=True, required=True, default='draft', copy=False, index=True)
    filed_at = fields.Datetime(readonly=True, copy=False)
    filed_by_id = fields.Many2one('res.users', readonly=True, copy=False, ondelete='restrict')
    filed_evidence = fields.Json(readonly=True, copy=False)
    average_speed = fields.Float(string='Average Speed (knots)')
    running_hours = fields.Float()
    remaining_on_board_tonnes = fields.Float(string='Remaining on Board (tonnes)',
        help='Reported operational quantity, not a valued stock balance.')
    weather = fields.Text()
    equipment_status = fields.Text()
    updated_eta = fields.Datetime()
    port_call_id = fields.Many2one('mg.voyage.port.call', check_company=True, ondelete='restrict')
    leg_id = fields.Many2one('mg.voyage.leg', check_company=True, ondelete='restrict')

    _time_unique = models.Constraint(
        'UNIQUE(voyage_id, report_type, reported_at, revision_number)',
        'A report type and revision already exist at this event time for the voyage.')
    _source_uuid_unique = models.Constraint('UNIQUE(company_id, source_uuid)',
        'This message identifier is already used in the company.')
    _correction_unique = models.Constraint('UNIQUE(previous_report_id)',
        'A report already has a correction. Continue from the latest filed revision.')
    _revision_positive = models.Constraint('CHECK(revision_number >= 1)',
        'Report revision numbers must be positive.')

    @api.model
    def _canonical_uuid(self, value):
        if not isinstance(value, str):
            raise ValidationError(_('Provide a valid report message UUID.'))
        try:
            return str(UUID(value))
        except (ValueError, AttributeError, TypeError):
            raise ValidationError(_('Provide a valid report message UUID.')) from None

    @api.model
    def _report_datetime(self, value, name, required=False):
        if value in (None, False, ''):
            if required:
                raise ValidationError(_('The report event time is required.'))
            return False
        try:
            if isinstance(value, str):
                value = datetime.fromisoformat(value.replace('Z', '+00:00'))
            else:
                value = fields.Datetime.to_datetime(value)
            if value.tzinfo is not None:
                value = value.astimezone(timezone.utc).replace(tzinfo=None)
            return fields.Datetime.to_string(value)
        except (ValueError, TypeError, AttributeError, OverflowError):
            raise ValidationError(_('Invalid report timestamp: %s', name)) from None

    @api.model
    def _check_report_clocks(self, payload, received_at):
        """Reported actual events cannot postdate their known server receipt."""
        if fields.Datetime.to_datetime(payload['reported_at']) > received_at:
            raise ValidationError(_('The report event time cannot follow its server receipt time.'))
        if payload['issued_at'] and fields.Datetime.to_datetime(payload['issued_at']) > received_at:
            raise ValidationError(_('Report issue time cannot follow its server receipt time.'))

    @api.model
    def _normalise_report_payload(self, voyage, payload, defaults=None):
        if not isinstance(payload, dict) or set(payload) - BUSINESS_FIELDS:
            raise ValidationError(_('Report payload contains unsupported fields.'))
        values = dict(defaults or {})
        values.update(payload)
        result = {}
        position_reported = values.get('position_reported', False)
        if type(position_reported) is not bool:
            raise ValidationError(_('Position availability must be an explicit Boolean.'))
        result['position_reported'] = position_reported
        if position_reported and any(type(values.get(name)) not in (int, float)
                for name in ('latitude', 'longitude')):
            raise ValidationError(_('An observed position requires both numeric coordinates.'))
        for name in FLOAT_FIELDS:
            value = values.get(name, 0.0)
            if value is None or value is False:
                value = 0.0
            if type(value) not in (int, float) or not isfinite(value):
                raise ValidationError(_('Report quantities must be finite numbers.'))
            result[name] = float(value)
        if not -90 <= result['latitude'] <= 90 or not -180 <= result['longitude'] <= 180:
            raise ValidationError(_('Geographical coordinates are invalid.'))
        if not 0 <= result['sailing_hours'] <= 24 or any(
                result[name] < 0 for name in FLOAT_FIELDS - {'latitude', 'longitude', 'sailing_hours'}):
            raise ValidationError(_('Operational report quantities must be nonnegative and daily sailing hours cannot exceed24.'))
        for name in TEXT_FIELDS:
            value = values.get(name, False)
            if value is None:
                value = False
            if value is not False and not isinstance(value, str):
                raise ValidationError(_('Report descriptions must be text.'))
            result[name] = value
        for name in DATETIME_FIELDS:
            result[name] = self._report_datetime(values.get(name), name, required=name == 'reported_at')
        report_type = values.get('report_type', 'noon')
        if report_type not in dict(REPORT_TYPES):
            raise ValidationError(_('Select a supported vessel report type.'))
        result['report_type'] = report_type
        for name, model_name in RELATION_FIELDS.items():
            record_id = values.get(name, False)
            if record_id in (None, False):
                result[name] = False
                continue
            if type(record_id) is not int or record_id <= 0:
                raise ValidationError(_('Select a valid voyage report relation.'))
            related = self.env[model_name].browse(record_id).exists()
            if not related:
                raise ValidationError(_('The selected voyage report relation does not exist.'))
            related.check_access('read')
            if related.voyage_id != voyage:
                raise ValidationError(_('Report legs and port calls must belong to the same voyage.'))
            result[name] = record_id
        return result

    @api.model
    def _report_digest(self, voyage, payload):
        content = {'company_id': voyage.company_id.id, 'voyage_id': voyage.id, 'payload': payload}
        return sha256(json.dumps(content, sort_keys=True, separators=(',', ':'),
            ensure_ascii=False, allow_nan=False).encode()).hexdigest()

    def _report_business_payload(self):
        self.ensure_one()
        values = {name: self[name].id if name in RELATION_FIELDS else self[name]
                  for name in BUSINESS_FIELDS}
        return self._normalise_report_payload(self.voyage_id, values)

    @api.model
    def _report_parent(self, voyage_id):
        if type(voyage_id) is not int or voyage_id <= 0:
            raise ValidationError(_('Select an existing voyage.'))
        voyage = self.env['mg.voyage'].browse(voyage_id).exists()
        if not voyage:
            raise ValidationError(_('Select an existing voyage.'))
        voyage.check_access('write')
        return voyage

    @api.model
    def _report_create(self, voyage, payload, message_uuid, revision=1,
                       previous=False, reason=False):
        """Typed private constructor; original actor and native ORM remain in force."""
        voyage.check_access('write')
        voyage._mg_touch_operations()
        now = fields.Datetime.now()
        self._check_report_clocks(payload, now)
        values = dict(payload, voyage_id=voyage.id, company_id=voyage.company_id.id,
            source_uuid=message_uuid, payload_digest=self._report_digest(voyage, payload),
            received_at=now, revision_number=revision, previous_report_id=previous.id if previous else False,
            correction_reason=reason, state='draft', filed_at=False, filed_by_id=False, filed_evidence=False)
        context = {key: value for key, value in self.env.context.items() if not key.startswith('default_')}
        return super(VoyageReport, self.with_context(context)).create([values])

    @api.model_create_multi
    def create(self, vals_list):
        reports = self.browse()
        defaults = self.default_get(list(BUSINESS_FIELDS) + ['voyage_id'])
        for incoming in vals_list:
            if SERVER_FIELDS & incoming.keys():
                raise AccessError(_('Report identity, receipt and filing evidence are server controlled.'))
            if set(incoming) - BUSINESS_FIELDS - {'voyage_id', 'company_id'}:
                raise ValidationError(_('Report payload contains unsupported fields.'))
            voyage = self._report_parent(incoming.get('voyage_id', defaults.get('voyage_id')))
            if incoming.get('company_id', voyage.company_id.id) != voyage.company_id.id:
                raise ValidationError(_('A report must belong to its voyage company.'))
            payload = self._normalise_report_payload(voyage,
                {name: incoming[name] for name in BUSINESS_FIELDS & incoming.keys()}, defaults)
            reports += self._report_create(voyage, payload, str(uuid4()))
        return reports

    def write(self, vals):
        self.check_access('write')
        if SERVER_FIELDS & vals.keys() or 'voyage_id' in vals:
            raise AccessError(_('Report identity, receipt and filing evidence are server controlled.'))
        if 'company_id' in vals and any(report.company_id.id != vals['company_id'] for report in self):
            raise AccessError(_('A report cannot move between companies.'))
        self.voyage_id.check_access('write')
        self.voyage_id._mg_touch_operations()
        self.lock_for_update()
        if any(report.state == 'filed' for report in self):
            raise UserError(_('Filed vessel reports are immutable. Create a correction.'))
        for report in self:
            payload = report._normalise_report_payload(report.voyage_id,
                {name: vals[name] for name in BUSINESS_FIELDS & vals.keys()}, report._report_business_payload())
            if report.received_at:
                report._check_report_clocks(payload, report.received_at)
            if report.previous_report_id and (payload['reported_at'] != fields.Datetime.to_string(report.previous_report_id.reported_at)
                    or payload['report_type'] != report.previous_report_id.report_type):
                raise ValidationError(_('A correction must retain the original report type and event time.'))
            values = dict(vals, **{key: value for key, value in payload.items() if key in vals})
            values['payload_digest'] = report._report_digest(report.voyage_id, payload)
            super(VoyageReport, report).write(values)
        return True

    def unlink(self):
        self.check_access('unlink')
        self.voyage_id.check_access('write')
        self.voyage_id._mg_touch_operations()
        self.lock_for_update()
        if any(report.state == 'filed' or report.previous_report_id for report in self):
            raise UserError(_('Filed reports and correction history cannot be deleted.'))
        return super().unlink()

    def _mg_document_payload(self):
        """Higher-level private evidence bridge returns verified binary bindings."""
        self.ensure_one()
        return []

    def action_file(self):
        self.check_access('write')
        self.voyage_id.check_access('write')
        self.voyage_id._mg_touch_operations()
        self.lock_for_update()
        for report in self:
            if report.state != 'draft':
                raise UserError(_('Only a draft vessel report can be filed.'))
            if report.voyage_id.state not in ('in_progress', 'suspended', 'completed'):
                raise UserError(_('File operational reports on an executing, suspended or operationally completed voyage.'))
            payload = report._report_business_payload()
            report._check_report_clocks(payload, report.received_at or fields.Datetime.now())
            report._check_values()
            evidence = report._mg_document_payload()
            super(VoyageReport, report).write({'state': 'filed', 'filed_at': fields.Datetime.now(),
                'filed_by_id': self.env.uid, 'payload_digest': report._report_digest(report.voyage_id, payload),
                'filed_evidence': evidence})
        return True

    @api.model
    def ingest(self, voyage_id, message_uuid, payload):
        """Accept one authenticated operational message; exact retries are read-only."""
        voyage = self._report_parent(voyage_id)
        canonical_uuid = self._canonical_uuid(message_uuid)
        normalized = self._normalise_report_payload(voyage, payload)
        digest = self._report_digest(voyage, normalized)
        existing = self.search([('company_id', '=', voyage.company_id.id), ('source_uuid', '=', canonical_uuid)], limit=1)
        if existing:
            existing.check_access('read')
            if existing.voyage_id != voyage or existing.payload_digest != digest:
                raise ValidationError(_('This message UUID is already bound to different report content.'))
            return existing.id
        voyage._mg_touch_operations()
        # Re-read after the shared row revision; concurrent snapshots must retry
        # their transaction instead of accepting another payload for the UUID.
        existing = self.search([('company_id', '=', voyage.company_id.id), ('source_uuid', '=', canonical_uuid)], limit=1)
        if existing:
            existing.check_access('read')
            if existing.voyage_id != voyage or existing.payload_digest != digest:
                raise ValidationError(_('This message UUID is already bound to different report content.'))
            return existing.id
        report = self._report_create(voyage, normalized, canonical_uuid)
        report.action_file()
        return report.id

    def action_create_correction(self, reason):
        self.ensure_one()
        self.check_access('write')
        voyage = self._report_parent(self.voyage_id.id)
        voyage._mg_touch_operations()
        self.lock_for_update()
        if self.state != 'filed' or not isinstance(reason, str) or not reason.strip():
            raise UserError(_('Select a filed report and provide a correction reason.'))
        if self.search_count([('previous_report_id', '=', self.id)], limit=1):
            raise UserError(_('A correction already exists. Continue from the latest filed revision.'))
        payload = self._report_business_payload()
        payload['issued_at'] = False
        correction = self._report_create(voyage, payload, str(uuid4()),
            revision=self.revision_number + 1, previous=self, reason=reason.strip())
        return {'type': 'ir.actions.act_window', 'name': _('Report Correction'),
            'res_model': self._name, 'res_id': correction.id, 'view_mode': 'form',
            'views': [(False, 'form')], 'target': 'current'}

    @api.constrains(*sorted(BUSINESS_FIELDS), 'received_at', 'revision_number', 'previous_report_id')
    def _check_report_integrity(self):
        for report in self:
            payload = report._report_business_payload()
            if report.received_at:
                report._check_report_clocks(payload, report.received_at)
            previous = report.previous_report_id
            if previous:
                if (previous.state != 'filed' or previous.voyage_id != report.voyage_id
                        or previous.company_id != report.company_id
                        or report.revision_number != previous.revision_number + 1
                        or report.report_type != previous.report_type or report.reported_at != previous.reported_at
                        or not report.correction_reason):
                    raise ValidationError(_('A correction must retain its filed source, voyage, type, event time and revision lineage.'))
            elif report.revision_number != 1:
                raise ValidationError(_('An original vessel report must have revision1.'))

    def copy(self, default=None):
        raise UserError(_('Use the report correction workflow to preserve operational history.'))
