"""Filed cargo observations and effective correction heads.

The quantities are physical cargo observations, not company-owned stock or an
accounting subledger. Every correction retains the prior filed facts and bytes.
"""
from datetime import datetime, timezone
from hashlib import sha1, sha256
import json
from math import isfinite

from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError


SERVER_FIELDS = frozenset({'name', 'state', 'received_at', 'recorded_at',
    'revision_number', 'previous_id', 'correction_reason', 'filed_at',
    'filed_by_id', 'filed_evidence', 'snapshot', 'snapshot_hash', 'create_date',
    'create_uid', 'write_date', 'write_uid', 'voyage_id', 'vessel_id', 'shipment_id',
    'voyage_state'})
OPEN_STATES = ('in_progress', 'suspended', 'completed')


class CargoObservation(models.AbstractModel):
    _name = 'mg.cargo.observation.mixin'
    _description = 'Source-bound Filed Cargo Observation'
    _inherit = 'mg.company.mixin'
    _check_company_auto = True
    _order = 'occurred_at, id'

    cargo_id = fields.Many2one('mg.voyage.cargo', required=True, ondelete='restrict',
                              check_company=True, index=True)
    port_call_id = fields.Many2one('mg.voyage.port.call', check_company=True,
                                  ondelete='restrict', index=True,
                                  help='Optional actual-operation provenance; no port call is inferred.')
    voyage_id = fields.Many2one(related='cargo_id.voyage_id', store=True, readonly=True, index=True)
    company_id = fields.Many2one(related='cargo_id.company_id', store=True, readonly=True, index=True)
    vessel_id = fields.Many2one(related='voyage_id.vessel_id', store=True, readonly=True, index=True)
    shipment_id = fields.Many2one(related='cargo_id.shipment_id', store=True, readonly=True, index=True)
    voyage_state = fields.Selection(related='voyage_id.state', readonly=True)
    name = fields.Char(required=True, readonly=True, copy=False)
    occurred_at = fields.Datetime(required=True, default=fields.Datetime.now, index=True)
    received_at = fields.Datetime(required=True, readonly=True, copy=False)
    # Abstract models have no native access-log columns. The concrete models
    # bind this field to their genuine ORM creation clock below.
    recorded_at = fields.Datetime(readonly=True, copy=False)
    state = fields.Selection([('draft', 'Draft'), ('filed', 'Filed')], required=True,
                             default='draft', readonly=True, copy=False, index=True)
    revision_number = fields.Integer(default=1, required=True, readonly=True, copy=False)
    correction_reason = fields.Text(readonly=True, copy=False)
    filed_at = fields.Datetime(readonly=True, copy=False)
    filed_by_id = fields.Many2one('res.users', readonly=True, ondelete='restrict', copy=False)
    filed_evidence = fields.Json(readonly=True, copy=False)
    snapshot = fields.Json(readonly=True, copy=False)
    snapshot_hash = fields.Char(readonly=True, copy=False)

    @api.model
    def _mg_business_fields(self):
        return {'occurred_at', 'port_call_id'}

    @api.model
    def _mg_kind_field(self):
        raise NotImplementedError('Concrete observations define their event type.')

    @api.model
    def _mg_event_time(self, value):
        try:
            if isinstance(value, str):
                value = datetime.fromisoformat(value.replace('Z', '+00:00'))
            else:
                value = fields.Datetime.to_datetime(value)
            if not value:
                raise ValueError('Missing event time')
            if value.tzinfo is not None:
                value = value.astimezone(timezone.utc).replace(tzinfo=None)
            return fields.Datetime.to_string(value)
        except (TypeError, ValueError, AttributeError, OverflowError):
            raise ValidationError(_('Provide a valid actual cargo observation time.')) from None

    @api.model
    def _mg_normalise(self, values, defaults=None):
        if not isinstance(values, dict) or set(values) - self._mg_business_fields():
            raise ValidationError(_('Cargo observation payload contains unsupported fields.'))
        payload = dict(defaults or {})
        payload.update(values)
        payload['occurred_at'] = self._mg_event_time(payload.get('occurred_at'))
        port_call_id = payload.get('port_call_id') or False
        if port_call_id:
            if type(port_call_id) is not int or port_call_id <= 0:
                raise ValidationError(_('Select a valid cargo observation port call.'))
            port_call = self.env['mg.voyage.port.call'].browse(port_call_id).exists()
            if not port_call:
                raise ValidationError(_('Select an existing cargo observation port call.'))
            port_call.check_access('read')
        payload['port_call_id'] = port_call_id
        return payload

    def _mg_business_payload(self):
        self.ensure_one()
        # Public payloads use fixed IDs, and an existing record's relational
        # fields must use the same normalization before snapshots/corrections.
        values = {name: (self[name].id or False
                        if self._fields[name].type == 'many2one' else self[name])
                  for name in self._mg_business_fields()}
        return self._mg_normalise(values)

    @api.model
    def _mg_check_port_source(self, cargo, payload):
        if payload['port_call_id']:
            port_call = self.env['mg.voyage.port.call'].browse(payload['port_call_id'])
            port_call.check_access('read')
            if port_call.voyage_id != cargo.voyage_id or port_call.company_id != cargo.company_id:
                raise ValidationError(_('The cargo observation port call must belong to its voyage and company.'))

    @api.model
    def _mg_source(self, cargo_id):
        if type(cargo_id) is not int or cargo_id <= 0:
            raise ValidationError(_('Select an existing cargo allocation.'))
        cargo = self.env['mg.voyage.cargo'].browse(cargo_id).exists()
        if not cargo:
            raise ValidationError(_('Select an existing cargo allocation.'))
        cargo.check_access('read')
        cargo.voyage_id.check_access('write')
        cargo.shipment_id.check_access('read')
        return cargo

    @api.model
    def _mg_check_event_clock(self, payload, received_at):
        if fields.Datetime.to_datetime(payload['occurred_at']) > received_at:
            raise ValidationError(_('A cargo observation cannot occur after its known server receipt.'))

    def _mg_check_open(self):
        if any(record.voyage_id.state in ('financial_review', 'closed', 'cancelled') for record in self):
            raise UserError(_('Cargo observations are locked after voyage handover, closure or cancellation.'))

    @api.model
    def _mg_create_observation(self, cargo, payload, previous=False, reason=False):
        """Private constructor; original actor ACLs/rules remain in force."""
        cargo._mg_lock_cargo_sources()
        if cargo.voyage_id.state in ('financial_review', 'closed', 'cancelled'):
            raise UserError(_('Cargo observations are locked after voyage handover, closure or cancellation.'))
        now = fields.Datetime.now()
        self._mg_check_event_clock(payload, now)
        self._mg_check_port_source(cargo, payload)
        revision = previous.revision_number + 1 if previous else 1
        label = '%s / %s / %s' % (cargo.description, payload[self._mg_kind_field()], revision)
        values = dict(payload, cargo_id=cargo.id, name=label, received_at=now,
            state='draft', revision_number=revision, previous_id=previous.id if previous else False,
            correction_reason=reason, filed_at=False, filed_by_id=False,
            filed_evidence=False, snapshot=False, snapshot_hash=False)
        # Native context defaults never grant clock, company or filing authority.
        context = {key: val for key, val in self.env.context.items() if not key.startswith('default_')}
        return super(CargoObservation, self.with_context(context)).create([values])

    @api.model_create_multi
    def create(self, vals_list):
        records = self.browse()
        business = self._mg_business_fields()
        if any('default_' + name in self.env.context for name in SERVER_FIELDS):
            raise AccessError(_('Cargo observation identity, clocks and filing evidence are server controlled.'))
        defaults = self.default_get(list(business) + ['cargo_id'])
        for incoming in vals_list:
            # Native web_save sends an empty evidence collection for a new
            # form, even though uploads stay hidden until an ID exists.
            # Accept that exact no-op only; attachment commands still fail
            # the strict payload allowlist below and cannot create/rebind files.
            if incoming.get('attachment_ids') == []:
                incoming = {key: value for key, value in incoming.items()
                            if key != 'attachment_ids'}
            if SERVER_FIELDS & incoming.keys():
                raise AccessError(_('Cargo observation identity, clocks and filing evidence are server controlled.'))
            if set(incoming) - business - {'cargo_id', 'company_id'}:
                raise ValidationError(_('Cargo observation payload contains unsupported fields.'))
            cargo = self._mg_source(incoming.get('cargo_id', defaults.get('cargo_id')))
            if incoming.get('company_id', cargo.company_id.id) != cargo.company_id.id:
                raise ValidationError(_('Cargo observation company must match its allocation.'))
            payload = self._mg_normalise({name: incoming[name] for name in business & incoming.keys()}, defaults)
            records += self._mg_create_observation(cargo, payload)
        return records

    def write(self, vals):
        self.check_access('write')
        if SERVER_FIELDS & vals.keys() or {'cargo_id', 'company_id'} & vals.keys():
            raise AccessError(_('Cargo observation identity, clocks and filing evidence are server controlled.'))
        if set(vals) - self._mg_business_fields() - {'attachment_ids'}:
            raise ValidationError(_('Cargo observation payload contains unsupported fields.'))
        self.cargo_id._mg_lock_cargo_sources()
        self.lock_for_update()
        self._mg_check_open()
        if any(record.state == 'filed' for record in self):
            raise UserError(_('Filed cargo observations are permanent. Create a correction.'))
        for record in self:
            payload = record._mg_normalise(
                {key: value for key, value in vals.items() if key in record._mg_business_fields()},
                record._mg_business_payload())
            record._mg_check_event_clock(payload, record.received_at)
            record._mg_check_port_source(record.cargo_id, payload)
            previous = record.previous_id
            if previous and (payload[record._mg_kind_field()] != previous[record._mg_kind_field()]
                    or payload['occurred_at'] != fields.Datetime.to_string(previous.occurred_at)
                    or payload['port_call_id'] != (previous.port_call_id.id or False)):
                raise ValidationError(_('A correction must retain its cargo event type, actual event time and port call.'))
            updates = {name: payload[name] for name in vals if name != 'attachment_ids'}
            if 'attachment_ids' in vals:
                updates['attachment_ids'] = vals['attachment_ids']
            super(CargoObservation, record).write(updates)
        return True

    def unlink(self):
        self.check_access('unlink')
        self.cargo_id._mg_lock_cargo_sources()
        self.lock_for_update()
        self._mg_check_open()
        if any(record.state == 'filed' or record.previous_id for record in self):
            raise UserError(_('Filed cargo observations and correction history cannot be deleted.'))
        return super().unlink()

    def copy(self, default=None):
        raise UserError(_('Use the cargo correction workflow to preserve observation history.'))

    def _mg_document_payload(self):
        self.ensure_one()
        self.check_access('read')
        # Exact binding IDs only under elevation. A hidden bound document must
        # block filing, not silently disappear from the permanent manifest.
        model = self.env['ir.attachment']
        ids = model.sudo().with_context(prefetch_fields=False).search([
            ('res_model', '=', self._name), ('res_id', '=', self.id)]).ids
        documents = model.browse(ids).sorted('id')
        documents.check_access('read')
        for document in documents:
            if (document.type != 'binary' or document.url or not document.raw
                    or sha1(document.raw).hexdigest() != document.checksum):
                raise ValidationError(_('Cargo evidence requires stored binary bytes matching the checksum.'))
        return [{'id': document.id, 'checksum': document.checksum,
                 'res_model': self._name, 'res_id': self.id} for document in documents]

    def _mg_filing_payload(self, documents):
        self.ensure_one()
        payload = dict(self._mg_business_payload(), cargo_id=self.cargo_id.id,
            company_id=self.company_id.id, voyage_id=self.voyage_id.id,
            vessel_id=self.vessel_id.id, shipment_id=self.shipment_id.id,
            revision_number=self.revision_number, previous_id=self.previous_id.id or False,
            correction_reason=self.correction_reason, received_at=fields.Datetime.to_string(self.received_at),
            actor_id=self.env.uid, documents=documents, schema_version=1)
        cargo = self.cargo_id
        hold = cargo.hold_id
        payload['allocation_snapshot'] = {
            'shipment_line_id': cargo.shipment_line_id.id or False,
            'hold_id': hold.id or False, 'hatch_id': cargo.hatch_id.id or False,
            'planned_weight_tonnes': cargo.weight_tonnes,
            'planned_volume_m3': cargo.volume_m3,
            'planned_package_count': cargo.planned_package_count,
            'stowage_reference': cargo.stowage_reference,
            'configured_hold_weight_limit_t': hold.maximum_weight_t if hold else False,
            'configured_hold_volume_m3': hold.volume_m3 if hold else False,
            'hold_source_reference': hold.source_reference if hold else False,
        }
        port_call = self.port_call_id
        if port_call:
            payload['port_call_snapshot'] = {
                'id': port_call.id, 'port_id': port_call.port_id.id,
                'sequence': port_call.sequence, 'terminal_name': port_call.terminal_name,
                'state': port_call.state,
                'planned_start': fields.Datetime.to_string(port_call.planned_start),
                'planned_end': fields.Datetime.to_string(port_call.planned_end),
                'actual_arrival': fields.Datetime.to_string(port_call.actual_arrival),
                'actual_departure': fields.Datetime.to_string(port_call.actual_departure),
            }
        # Relations are rendered as fixed IDs, never serialized recordsets.
        for key, value in list(payload.items()):
            if isinstance(value, models.BaseModel):
                payload[key] = value.id or False
        return payload

    def action_file(self):
        self.check_access('write')
        self.cargo_id._mg_lock_cargo_sources()
        self.lock_for_update()
        self._mg_check_open()
        if any(record.state != 'draft' for record in self):
            raise UserError(_('Only draft cargo observations can be filed.'))
        if any(record.voyage_id.state not in OPEN_STATES for record in self):
            raise UserError(_('File cargo observations on an executing, suspended or operationally completed voyage.'))
        for record in self:
            payload = record._mg_business_payload()
            record._mg_check_event_clock(payload, record.received_at)
            record._mg_check_port_source(record.cargo_id, payload)
            previous = record.previous_id
            if previous and previous.state != 'filed':
                raise UserError(_('A correction requires its original filed observation.'))
        self._mg_validate_filing()
        now = fields.Datetime.now()
        for record in self:
            evidence = record._mg_document_payload()
            snapshot = record._mg_filing_payload(evidence)
            snapshot['filed_at'] = fields.Datetime.to_string(now)
            encoded = json.dumps(snapshot, sort_keys=True, separators=(',', ':'),
                                 ensure_ascii=False, allow_nan=False)
            super(CargoObservation, record).write({'state': 'filed', 'filed_at': now,
                'filed_by_id': self.env.uid, 'filed_evidence': evidence,
                'snapshot': json.loads(encoded), 'snapshot_hash': sha256(encoded.encode()).hexdigest()})
        self.cargo_id.invalidate_recordset()
        return True

    def _mg_validate_filing(self):
        """Concrete observations validate their projected physical effects."""
        return True

    def action_create_correction(self, reason):
        self.ensure_one()
        self.check_access('write')
        self.cargo_id._mg_lock_cargo_sources()
        self.lock_for_update()
        self._mg_check_open()
        if self.state != 'filed' or not isinstance(reason, str) or not reason.strip():
            raise UserError(_('Select a filed cargo observation and provide a correction reason.'))
        # Existence only under elevation: hidden descendants must not permit a
        # competing correction. No hidden content, identity or actor is returned.
        if self.sudo().search_count([('previous_id', '=', self.id)], limit=1):
            raise UserError(_('A cargo correction already exists. Continue from the latest filed revision.'))
        correction = self._mg_create_observation(self.cargo_id, self._mg_business_payload(),
            previous=self, reason=reason.strip())
        return {'type': 'ir.actions.act_window', 'name': _('Cargo Observation Correction'),
            'res_model': self._name, 'res_id': correction.id, 'view_mode': 'form',
            'views': [(False, 'form')], 'target': 'current'}

    def action_correction(self):
        self.ensure_one()
        self.check_access('write')
        field_name = 'tally_id' if self._name == 'mg.cargo.tally' else 'survey_id'
        return {'type': 'ir.actions.act_window', 'name': _('Correct Cargo Observation'),
            'res_model': self._name + '.correction', 'view_mode': 'form',
            'views': [(False, 'form')], 'target': 'new',
            'context': {'default_' + field_name: self.id}}

    @api.constrains('cargo_id', 'port_call_id', 'occurred_at', 'received_at', 'revision_number', 'previous_id')
    def _mg_check_lineage(self):
        for record in self:
            payload = record._mg_business_payload()
            record._mg_check_event_clock(payload, record.received_at)
            record._mg_check_port_source(record.cargo_id, payload)
            previous = record.previous_id
            if previous:
                if (previous.state != 'filed' or previous.cargo_id != record.cargo_id
                        or previous.company_id != record.company_id
                        or record.revision_number != previous.revision_number + 1
                        or record.occurred_at != previous.occurred_at
                        or record[record._mg_kind_field()] != previous[record._mg_kind_field()]
                        or record.port_call_id != previous.port_call_id
                        or not record.correction_reason):
                    raise ValidationError(_('A cargo correction must retain its filed source, event, company and revision lineage.'))
            elif record.revision_number != 1:
                raise ValidationError(_('An original cargo observation must have revision1.'))


class CargoTally(models.Model):
    _name = 'mg.cargo.tally'
    _description = 'Versioned Cargo Loading and Discharging Tally'
    _inherit = 'mg.cargo.observation.mixin'
    _log_access = True

    recorded_at = fields.Datetime(related='create_date', readonly=True)

    event_type = fields.Selection([('loading', 'Loading'), ('discharging', 'Discharging')],
                                  required=True, index=True)
    weight_tonnes = fields.Float(required=True, string='Observed Weight (tonnes)')
    package_count = fields.Integer(string='Observed Packages')
    remarks = fields.Text()
    previous_id = fields.Many2one('mg.cargo.tally', readonly=True, copy=False,
                                 ondelete='restrict', check_company=True, index=True)
    attachment_ids = fields.One2many('ir.attachment', 'res_id',
        domain=[('res_model', '=', 'mg.cargo.tally')], string='Tally Evidence')

    _correction_unique = models.Constraint('UNIQUE(previous_id)',
        'A tally already has a correction. Continue from its latest filed revision.')
    _revision_positive = models.Constraint('CHECK(revision_number >= 1)',
        'Cargo tally revision numbers must be positive.')

    @api.model
    def _mg_business_fields(self):
        return super()._mg_business_fields() | {'event_type', 'weight_tonnes', 'package_count', 'remarks'}

    @api.model
    def _mg_kind_field(self):
        return 'event_type'

    @api.model
    def _mg_normalise(self, values, defaults=None):
        payload = super()._mg_normalise(values, defaults)
        event = payload.get('event_type')
        if event not in ('loading', 'discharging'):
            raise ValidationError(_('Select loading or discharging for a cargo tally.'))
        weight = payload.get('weight_tonnes', 0.0)
        count = payload.get('package_count', 0)
        if type(weight) not in (int, float) or not isfinite(weight) or weight <= 0:
            raise ValidationError(_('Cargo tally weight must be a finite positive quantity.'))
        if type(count) is not int or count < 0:
            raise ValidationError(_('Cargo tally package count must be a nonnegative whole number.'))
        remarks = payload.get('remarks') or False
        if remarks is not False and not isinstance(remarks, str):
            raise ValidationError(_('Cargo tally remarks must be text.'))
        return dict(payload, event_type=event, weight_tonnes=float(weight), package_count=count, remarks=remarks)

    def _mg_validate_filing(self):
        return self.cargo_id._mg_validate_tally_totals(candidate=self)


class CargoSurvey(models.Model):
    _name = 'mg.cargo.survey'
    _description = 'Versioned Cargo Condition and Securing Observation'
    _inherit = 'mg.cargo.observation.mixin'
    _log_access = True

    recorded_at = fields.Datetime(related='create_date', readonly=True)

    survey_type = fields.Selection([('condition', 'Cargo Condition'), ('damage', 'Cargo Damage'),
        ('shortage', 'Cargo Shortage'), ('securing', 'Cargo Securing')], required=True, index=True)
    reference = fields.Char()
    description = fields.Text(required=True)
    surveyor_id = fields.Many2one('res.partner', check_company=True, ondelete='restrict')
    weight_tonnes = fields.Float(string='Reported Affected Weight (tonnes)')
    package_count = fields.Integer(string='Reported Affected Packages')
    previous_id = fields.Many2one('mg.cargo.survey', readonly=True, copy=False,
                                 ondelete='restrict', check_company=True, index=True)
    attachment_ids = fields.One2many('ir.attachment', 'res_id',
        domain=[('res_model', '=', 'mg.cargo.survey')], string='Survey Evidence')

    _correction_unique = models.Constraint('UNIQUE(previous_id)',
        'A cargo survey already has a correction. Continue from its latest filed revision.')
    _revision_positive = models.Constraint('CHECK(revision_number >= 1)',
        'Cargo survey revision numbers must be positive.')

    @api.model
    def _mg_business_fields(self):
        return super()._mg_business_fields() | {'survey_type', 'reference', 'description',
            'surveyor_id', 'weight_tonnes', 'package_count'}

    @api.model
    def _mg_kind_field(self):
        return 'survey_type'

    def _mg_business_payload(self):
        return super()._mg_business_payload()

    @api.model
    def _mg_normalise(self, values, defaults=None):
        payload = super()._mg_normalise(values, defaults)
        kind = payload.get('survey_type')
        if kind not in ('condition', 'damage', 'shortage', 'securing'):
            raise ValidationError(_('Select a supported cargo survey type.'))
        description = payload.get('description')
        reference = payload.get('reference') or False
        if not isinstance(description, str) or not description.strip():
            raise ValidationError(_('Describe the cargo survey findings.'))
        if reference is not False and not isinstance(reference, str):
            raise ValidationError(_('Cargo survey reference must be text.'))
        weight = payload.get('weight_tonnes', 0.0) or 0.0
        count = payload.get('package_count', 0)
        if type(weight) not in (int, float) or not isfinite(weight) or weight < 0:
            raise ValidationError(_('Cargo survey affected weight must be finite and nonnegative.'))
        if type(count) is not int or count < 0:
            raise ValidationError(_('Cargo survey package count must be a nonnegative whole number.'))
        surveyor_id = payload.get('surveyor_id') or False
        if surveyor_id:
            if type(surveyor_id) is not int or surveyor_id <= 0:
                raise ValidationError(_('Select a valid cargo surveyor.'))
            surveyor = self.env['res.partner'].browse(surveyor_id).exists()
            if not surveyor:
                raise ValidationError(_('Select a valid cargo surveyor.'))
            surveyor.check_access('read')
        return dict(payload, survey_type=kind, description=description.strip(), reference=reference,
                    surveyor_id=surveyor_id, weight_tonnes=float(weight), package_count=count)

    def _mg_validate_filing(self):
        for record in self:
            if (record.weight_tonnes > record.cargo_id.weight_tonnes + 1e-9
                    or record.package_count > record.cargo_id.planned_package_count):
                raise ValidationError(_('Affected cargo quantities cannot exceed the planned allocation.'))
        return True


class CargoTallyTotals(models.Model):
    _inherit = 'mg.voyage.cargo'

    tally_ids = fields.One2many('mg.cargo.tally', 'cargo_id', readonly=True)
    survey_ids = fields.One2many('mg.cargo.survey', 'cargo_id', readonly=True)
    has_filed_tally = fields.Boolean(compute='_compute_tally_totals', compute_sudo=False)
    loaded_weight_tonnes = fields.Float(compute='_compute_tally_totals', compute_sudo=False,
                                       string='Recorded Loaded Weight (tonnes)')
    discharged_weight_tonnes = fields.Float(compute='_compute_tally_totals', compute_sudo=False,
                                           string='Recorded Discharged Weight (tonnes)')
    onboard_weight_tonnes = fields.Float(compute='_compute_tally_totals', compute_sudo=False,
                                        string='Recorded Onboard Weight (tonnes)')
    loaded_package_count = fields.Integer(compute='_compute_tally_totals', compute_sudo=False)
    discharged_package_count = fields.Integer(compute='_compute_tally_totals', compute_sudo=False)
    onboard_package_count = fields.Integer(compute='_compute_tally_totals', compute_sudo=False)

    def _effective_tallies(self, cargo=None):
        cargos = cargo if cargo is not None else self
        cargos.check_access('read')
        model = self.env['mg.cargo.tally']
        # Existence IDs only. Integrity must fail closed if any source-bound
        # fact is hidden; quantities are read exclusively as the original actor.
        ids = model.sudo().with_context(prefetch_fields=False).search([
            ('cargo_id', 'in', cargos.ids), ('state', '=', 'filed')]).ids
        records = model.browse(ids)
        records.check_access('read')
        replaced = set(records.mapped('previous_id').ids)
        return records.filtered(lambda record: record.id not in replaced)

    def _mg_projected_tallies(self, candidate=None):
        effective = self._effective_tallies()
        if candidate:
            candidate.check_access('read')
            if any(record.state != 'draft' or record.cargo_id not in self for record in candidate):
                raise ValidationError(_('Tally projection requires draft observations belonging to these allocations.'))
            replaced = set(candidate.mapped('previous_id').ids)
            effective = effective.filtered(lambda record: record.id not in replaced) | candidate
        return effective

    @api.depends('tally_ids.state', 'tally_ids.previous_id', 'tally_ids.weight_tonnes',
                 'tally_ids.package_count', 'tally_ids.event_type')
    @api.depends_context('uid', 'company')
    def _compute_tally_totals(self):
        effective = self._effective_tallies()
        for cargo in self:
            facts = effective.filtered(lambda record: record.cargo_id == cargo)
            loaded = facts.filtered(lambda record: record.event_type == 'loading')
            discharged = facts.filtered(lambda record: record.event_type == 'discharging')
            cargo.has_filed_tally = bool(facts)
            cargo.loaded_weight_tonnes = sum(loaded.mapped('weight_tonnes'))
            cargo.discharged_weight_tonnes = sum(discharged.mapped('weight_tonnes'))
            cargo.onboard_weight_tonnes = cargo.loaded_weight_tonnes - cargo.discharged_weight_tonnes
            cargo.loaded_package_count = sum(loaded.mapped('package_count'))
            cargo.discharged_package_count = sum(discharged.mapped('package_count'))
            cargo.onboard_package_count = cargo.loaded_package_count - cargo.discharged_package_count

    def _mg_validate_tally_totals(self, candidate=None):
        self.check_access('read')
        facts = self._mg_projected_tallies(candidate)
        for cargo in self:
            own = facts.filtered(lambda record: record.cargo_id == cargo)
            loaded = own.filtered(lambda record: record.event_type == 'loading')
            discharged = own.filtered(lambda record: record.event_type == 'discharging')
            loading_weight = sum(loaded.mapped('weight_tonnes'))
            discharging_weight = sum(discharged.mapped('weight_tonnes'))
            loading_packages = sum(loaded.mapped('package_count'))
            discharging_packages = sum(discharged.mapped('package_count'))
            if loading_weight > cargo.weight_tonnes + 1e-9:
                raise ValidationError(_('Recorded loaded weight cannot exceed the planned cargo allocation.'))
            if loading_packages > cargo.planned_package_count:
                raise ValidationError(_('Recorded loaded packages cannot exceed the planned cargo allocation.'))
            if discharging_weight > loading_weight + 1e-9 or discharging_packages > loading_packages:
                raise ValidationError(_('Recorded discharged cargo cannot exceed the effective loaded cargo.'))
            # Arrival/filing order is not actual event order. Validate the
            # effective physical history after applying the entire correction
            # batch, so later loading cannot mask an earlier negative balance.
            # Events sharing the same known clock are one group: no ordering
            # within that instant is inferred from registration IDs.
            by_clock = {}
            for fact in own:
                delta = by_clock.setdefault(fact.occurred_at, [0.0, 0])
                sign = 1 if fact.event_type == 'loading' else -1
                delta[0] += sign * fact.weight_tonnes
                delta[1] += sign * fact.package_count
            weight, packages = 0.0, 0
            for clock in sorted(by_clock):
                delta = by_clock[clock]
                weight += delta[0]
                packages += delta[1]
                if weight < -1e-9 or packages < 0:
                    raise ValidationError(_('Actual cargo discharge cannot precede its effective loading history.'))
        # Hold limits apply to actual recorded onboard observations across all
        # allocations in that voyage/hold, including the complete candidate batch.
        for voyage in self.mapped('voyage_id'):
            all_cargo = voyage.cargo_ids
            all_facts = all_cargo._mg_projected_tallies(candidate.filtered(
                lambda record: record.voyage_id == voyage) if candidate else None)
            for hold in self.filtered(lambda cargo: cargo.voyage_id == voyage).mapped('hold_id'):
                hold_facts = all_facts.filtered(lambda record: record.cargo_id.hold_id == hold)
                onboard = sum((1 if record.event_type == 'loading' else -1) * record.weight_tonnes
                              for record in hold_facts)
                if hold.maximum_weight_t > 0 and onboard > hold.maximum_weight_t + 1e-9:
                    raise ValidationError(_('Recorded onboard cargo exceeds the configured cargo hold weight limit.'))
        return True

    def action_cargo_tallies(self):
        self.ensure_one()
        self.check_access('read')
        action = self.env['ir.actions.actions']._for_xml_id('mg_general_cargo.action_cargo_tallies')
        return dict(action, domain=[('cargo_id', '=', self.id)], context={'default_cargo_id': self.id})

    def action_cargo_surveys(self):
        self.ensure_one()
        self.check_access('read')
        action = self.env['ir.actions.actions']._for_xml_id('mg_general_cargo.action_cargo_surveys')
        return dict(action, domain=[('cargo_id', '=', self.id)], context={'default_cargo_id': self.id})
