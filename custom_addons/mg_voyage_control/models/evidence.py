"""Immutable operational evidence and estimate-based planning snapshots.

These records retain what an authorized actor observed or consumed at one point
in time. They create no journal item, budget reservation, payment or financial
closing certification. Factories retain ordinary ORM ACL and record rules; their
public CRUD endpoints never accept caller-manufactured history.
"""
from datetime import date, datetime
from hashlib import sha256
import json
from math import isfinite

from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError


def _json_value(value):
    if isinstance(value, datetime):
        return fields.Datetime.to_string(value)
    if isinstance(value, date):
        return fields.Date.to_string(value)
    raise TypeError('Unsupported snapshot value')


def _snapshot(value):
    """Copy JSON content and reject nonfinite or unserializable evidence."""
    if not isinstance(value, dict):
        raise ValidationError(_('Operational evidence requires a structured snapshot.'))
    try:
        text = json.dumps(value, sort_keys=True, separators=(',', ':'),
                          ensure_ascii=False, allow_nan=False, default=_json_value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValidationError(_('Evidence must contain finite JSON values and valid dates.')) from exc
    return json.loads(text), sha256(text.encode()).hexdigest()


class VoyageEvidenceMixin(models.AbstractModel):
    _name = 'mg.voyage.evidence.mixin'
    _description = 'Immutable Voyage Evidence Boundary'
    _inherit = 'mg.company.mixin'
    _check_company_auto = True

    name = fields.Char(required=True, readonly=True, copy=False)
    company_id = fields.Many2one('res.company', required=True, readonly=True,
                                ondelete='restrict', index=True)
    voyage_id = fields.Many2one('mg.voyage', required=True, readonly=True,
                               check_company=True, ondelete='restrict', index=True)
    vessel_id = fields.Many2one('mg.vessel', required=True, readonly=True,
                               check_company=True, ondelete='restrict', index=True)
    actor_id = fields.Many2one('res.users', required=True, readonly=True,
                              ondelete='restrict')
    recorded_at = fields.Datetime(required=True, readonly=True, copy=False, index=True)
    snapshot = fields.Json(required=True, readonly=True, copy=False)
    snapshot_hash = fields.Char(required=True, readonly=True, copy=False, index=True)

    @api.model_create_multi
    def create(self, vals_list):
        raise AccessError(_('Voyage evidence is appended only by authorized operational actions.'))

    def write(self, vals):
        raise AccessError(_('Recorded voyage evidence cannot be changed.'))

    def unlink(self):
        raise AccessError(_('Recorded voyage evidence cannot be deleted.'))

    @api.model
    def _base_values(self, voyage, payload, label):
        """Bind only an authorized existing source, never caller-selected IDs."""
        voyage.ensure_one()
        if voyage._name != 'mg.voyage' or not voyage.exists():
            raise ValidationError(_('Voyage evidence requires an existing voyage.'))
        voyage.check_access('write')
        voyage.vessel_id.check_access('read')
        voyage._mg_touch_operations()
        now = fields.Datetime.now()
        content = dict(payload, schema_version=1,
                       source_model='mg.voyage', source_id=voyage.id,
                       company_id=voyage.company_id.id, vessel_id=voyage.vessel_id.id,
                       actor_id=self.env.uid, recorded_at=fields.Datetime.to_string(now))
        content, digest = _snapshot(content)
        return {'name': '%s / %s' % (voyage.name, label),
                'company_id': voyage.company_id.id, 'voyage_id': voyage.id,
                'vessel_id': voyage.vessel_id.id, 'actor_id': self.env.uid,
                'recorded_at': now, 'snapshot': content, 'snapshot_hash': digest}

    @api.model
    def _append(self, values):
        # Only private typed factories call this helper, after original-source
        # authorization. Ordinary create ACLs/rules still apply to this append.
        return super(VoyageEvidenceMixin, self).create([values])


class VoyageReadiness(models.Model):
    _name = 'mg.voyage.readiness'
    _description = 'Recorded Voyage Readiness Assessment'
    _inherit = 'mg.voyage.evidence.mixin'
    _check_company_auto = True
    _order = 'id desc'

    stage = fields.Selection([
        ('check', 'Readiness Inspection'), ('ready', 'Administrative Readiness'),
        ('start', 'Departure Check'), ('resume', 'Resumption Check'),
    ], required=True, readonly=True, copy=False)
    result = fields.Selection([('passed', 'Configured Checks Passed'),
                               ('blocked', 'Configured Checks Blocked')],
                              required=True, readonly=True, copy=False)

    @api.model
    def _record(self, voyage, stage, payload):
        if stage not in ('check', 'ready', 'start', 'resume'):
            raise ValidationError(_('Select a supported readiness assessment stage.'))
        if (not isinstance(payload, dict) or not isinstance(payload.get('errors'), list)
                or any(not isinstance(error, str) for error in payload['errors'])):
            raise ValidationError(_('A readiness assessment requires the actual list of configured check errors.'))
        result = 'blocked' if payload['errors'] else 'passed'
        values = self._base_values(voyage, dict(payload, stage=stage, result=result),
                                   'readiness / %s' % stage)
        values.update(stage=stage, result=result)
        record = self._append(values)
        voyage._log_event('voyage_readiness_recorded', 'Assessment %s; stage %s; result %s' % (
            record.id, stage, result))
        return record


class VoyageClose(models.Model):
    _name = 'mg.voyage.close'
    _description = 'Recorded Administrative Voyage Closing Review'
    _inherit = 'mg.voyage.evidence.mixin'
    _check_company_auto = True
    _order = 'id desc'

    kind = fields.Selection([
        ('administrative_close', 'Administrative Closing Review'),
        ('reopen', 'Reopened Administrative Review'),
    ], required=True, readonly=True, copy=False)
    note = fields.Text(required=True, readonly=True, copy=False)
    financial_review_note = fields.Text(readonly=True, copy=False)
    source_request_id = fields.Many2one('mg.approval.request', readonly=True,
        check_company=True, ondelete='restrict', copy=False)

    @api.model
    def _record(self, voyage, kind):
        voyage.ensure_one()
        voyage.check_access('write')
        if not self.env.su and not self.env.user.has_group('mg_logistics_core.group_logistics_manager'):
            raise AccessError(_('An operational manager must record an administrative closing review.'))
        if kind == 'administrative_close':
            if voyage.state != 'closed':
                raise UserError(_('Capture administrative closing evidence only after the closing action succeeds.'))
            note = voyage.close_note
            if not voyage.financial_review_note:
                raise UserError(_('Retain the financial handover review note before administrative closing.'))
        elif kind == 'reopen':
            if voyage.state != 'financial_review':
                raise UserError(_('Capture reopening evidence only after the voyage returns to review.'))
            note = voyage.reopen_reason
        else:
            raise ValidationError(_('Select a supported administrative closing review kind.'))
        if not isinstance(note, str) or not note.strip():
            raise UserError(_('A reasoned administrative review note is required.'))
        request = voyage.approval_request_id
        if request:
            request.check_access('read')
            if request.source_model != 'mg.voyage' or request.source_id != voyage.id:
                raise ValidationError(_('Closing evidence must retain this voyage approval source.'))
        payload = {'kind': kind, 'voyage_state': voyage.state, 'note': note,
                   'financial_review_note': voyage.financial_review_note or False,
                   'actual_start': voyage.actual_start, 'actual_end': voyage.actual_end,
                   'approval_request_id': request.id or False,
                   'approval_snapshot': request.snapshot if request else False,
                   'approval_snapshot_hash': request.snapshot_hash if request else False,
                   'financial_reviewer_id': voyage.financial_reviewer_id.id or False,
                   'financial_reviewed_at': voyage.financial_reviewed_at,
                   'review_scope': 'administrative_handover_only'}
        values = self._base_values(voyage, payload, kind)
        values.update(kind=kind, note=note, financial_review_note=voyage.financial_review_note or False,
                      source_request_id=request.id or False)
        record = self._append(values)
        voyage._log_event('voyage_administrative_review_recorded', 'Evidence %s; kind %s' % (record.id, kind))
        return record


class VoyagePlanningEvidenceMixin(models.AbstractModel):
    _name = 'mg.voyage.planning.evidence.mixin'
    _description = 'Approved Estimate Planning Snapshot'
    _inherit = 'mg.voyage.evidence.mixin'
    _check_company_auto = True

    version_number = fields.Integer(required=True, readonly=True, copy=False)
    reason = fields.Text(required=True, readonly=True, copy=False)
    source_estimate_id = fields.Many2one('mg.voyage.estimate', required=True,
        readonly=True, check_company=True, ondelete='restrict', copy=False, index=True)
    source_request_id = fields.Many2one('mg.approval.request', required=True,
        readonly=True, check_company=True, ondelete='restrict', copy=False)
    currency_id = fields.Many2one('res.currency', related=False, required=True,
                                  readonly=True, ondelete='restrict')
    estimated_revenue = fields.Monetary(required=True, readonly=True, copy=False)
    estimated_cost = fields.Monetary(required=True, readonly=True, copy=False)
    estimated_contribution = fields.Monetary(required=True, readonly=True, copy=False)
    estimated_operating_result = fields.Monetary(required=True, readonly=True, copy=False)
    estimated_tce = fields.Monetary(required=True, readonly=True, copy=False,
        help='Commercial estimate TCE under its captured methodology; not accounting net profit.')

    @api.model
    def _record(self, voyage, estimate, reason):
        voyage.ensure_one()
        estimate.ensure_one()
        voyage.check_access('write')
        if not self.env.su and not self.env.user.has_group('mg_logistics_core.group_logistics_manager'):
            raise AccessError(_('An operational manager must capture an approved estimate planning snapshot.'))
        if estimate._name != 'mg.voyage.estimate' or not estimate.exists():
            raise ValidationError(_('Select an existing approved commercial voyage estimate.'))
        if not isinstance(reason, str) or not reason.strip():
            raise ValidationError(_('A planning snapshot reason is required.'))
        voyage._mg_touch_operations()
        if voyage.state in ('closed', 'financial_review', 'cancelled'):
            raise UserError(_('Capture planning baselines and forecasts while the voyage remains open for operations.'))
        estimate.check_access('read')
        estimate.lock_for_update()
        if estimate.state != 'approved':
            raise UserError(_('A planning snapshot requires an independently approved commercial estimate.'))
        estimate._require_approved()
        if (estimate.company_id != voyage.company_id or estimate.vessel_id != voyage.vessel_id
                or not voyage.fixture_id or estimate.fixture_id != voyage.fixture_id):
            raise ValidationError(_('The approved estimate must match the voyage legal entity, vessel and fixture.'))
        estimate.fixture_id.check_access('read')
        request = estimate.approval_request_id
        request.check_access('read')
        numbers = {
            'estimated_revenue': estimate.voyage_revenue,
            'estimated_cost': estimate.total_expenses,
            'estimated_contribution': estimate.voyage_contribution,
            'estimated_operating_result': estimate.operating_result,
            'estimated_tce': estimate.tce,
        }
        if any(not isfinite(value) for value in numbers.values()):
            raise ValidationError(_('Planning snapshot amounts must be finite.'))
        # Fixed source-ID existence metadata only. Complete original-actor
        # history access is then checked, so a changed parent vessel/fixture
        # cannot silently reset numbering by hiding a prior source snapshot.
        history_ids = self.sudo().with_context(prefetch_fields=False).search([
            ('voyage_id', '=', voyage.id)]).ids
        history = self.browse(history_ids)
        history.check_access('read')
        previous = history.sorted(lambda row: (row.version_number, row.id))[-1:]
        number = previous.version_number + 1 if previous else 1
        payload = dict(numbers, planning_scope='estimate_based_only',
            version_number=number, previous_id=previous.id or False, reason=reason.strip(),
            source_estimate_id=estimate.id, estimate_kind=estimate.estimate_kind,
            estimate_revision_number=estimate.revision_number,
            currency_id=estimate.currency_id.id, approval_request_id=request.id,
            approval_snapshot=request.snapshot, approval_snapshot_hash=request.snapshot_hash)
        values = self._base_values(voyage, payload, '%s / %s' % (self._name.rsplit('.', 1)[-1], number))
        values.update(numbers, version_number=number, previous_id=previous.id or False,
                      reason=reason.strip(), source_estimate_id=estimate.id,
                      source_request_id=request.id, currency_id=estimate.currency_id.id)
        record = self._append(values)
        voyage._log_event('voyage_planning_snapshot_recorded', 'Model %s; evidence %s; version %s' % (
            self._name, record.id, number))
        return record


class VoyageBudget(models.Model):
    _name = 'mg.voyage.budget'
    _description = 'Estimate-Based Voyage Planning Baseline'
    _inherit = 'mg.voyage.planning.evidence.mixin'
    _check_company_auto = True
    _order = 'version_number desc, id desc'

    previous_id = fields.Many2one('mg.voyage.budget', readonly=True,
        check_company=True, ondelete='restrict', copy=False)
    _version_unique = models.Constraint('UNIQUE(voyage_id, version_number)',
        'This voyage already has this planning baseline version.')
    _version_positive = models.Constraint('CHECK(version_number > 0)',
        'Planning baseline versions must be positive.')


class VoyageForecast(models.Model):
    _name = 'mg.voyage.forecast'
    _description = 'Approved Estimate Voyage Forecast Snapshot'
    _inherit = 'mg.voyage.planning.evidence.mixin'
    _check_company_auto = True
    _order = 'version_number desc, id desc'

    previous_id = fields.Many2one('mg.voyage.forecast', readonly=True,
        check_company=True, ondelete='restrict', copy=False)
    _version_unique = models.Constraint('UNIQUE(voyage_id, version_number)',
        'This voyage already has this forecast version.')
    _version_positive = models.Constraint('CHECK(version_number > 0)',
        'Forecast versions must be positive.')
