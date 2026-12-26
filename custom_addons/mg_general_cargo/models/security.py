"""Whole-cargo source scope and original-actor evidence authorization."""
from odoo import Command, api, fields, models, _
from odoo.exceptions import AccessError, ValidationError
from odoo.fields import Domain


OBSERVATIONS = frozenset({'mg.cargo.tally', 'mg.cargo.survey'})
CARGO_MODELS = OBSERVATIONS | frozenset({
    'mg.cargo.package', 'mg.shipment', 'mg.shipment.line',
    'mg.shipment.leg', 'mg.shipment.event', 'mg.shipment.document',
})
FILE_FIELDS = frozenset({'name', 'datas', 'raw', 'db_datas', 'store_fname',
    'checksum', 'file_size', 'mimetype', 'type', 'url', 'res_model',
    'res_id', 'res_field', 'company_id', 'public', 'access_token'})


class Users(models.Model):
    _inherit = 'res.users'

    mg_allowed_vessel_ids = fields.Many2many(context={'active_test': False})

    def _mg_cargo_restricted(self):
        self.ensure_one()
        return (self.has_group('mg_maritime_security.group_vessel_restricted')
                and not self.has_group('mg_maritime_security.group_fleet_wide'))

    def _mg_cargo_captured_scope_domain(self):
        """Historical scope cannot narrow when a mutable source is detached."""
        return ~Domain('mg_cargo_scope_vessel_ids', 'any!',
                       Domain('active', 'in', [True, False])
                       & Domain('id', 'not in', self.mg_allowed_vessel_ids.ids))

    def _mg_cargo_shipment_domain(self):
        if not self._mg_cargo_restricted():
            return Domain.TRUE
        # Deliberately use the pre-cargo voyage scope. Shipment -> allocation ->
        # expanded voyage -> shipment would recursively expand security rules.
        base_voyage = super()._mg_voyage_scope_domain('voyage')
        fixture = (Domain('fixture_id', '=', False)
                   | Domain('fixture_id', 'any!', self._mg_charter_scope_domain('fixture')))
        outside = ~Domain('voyage_id', 'any!', base_voyage)
        return (Domain('active', 'in', [True, False])
                & fixture & ~Domain('cargo_allocation_ids', 'any!', outside))

    def _mg_cargo_voyage_domain(self):
        base = super()._mg_voyage_scope_domain('voyage')
        if not self._mg_cargo_restricted():
            return base
        outside = ~Domain('shipment_id', 'any!', self._mg_cargo_shipment_domain())
        return base & ~Domain('cargo_ids', 'any!', outside)

    def _mg_voyage_scope_domain(self, scope, company_ids=None):
        if not self._mg_cargo_restricted():
            return super()._mg_voyage_scope_domain(scope, company_ids)
        voyage = self._mg_cargo_voyage_domain()
        if scope == 'voyage':
            return voyage
        if scope in ('child', 'wizard'):
            return Domain('voyage_id', 'any!', voyage)
        if scope == 'correction':
            return Domain('report_id', 'any!', Domain('voyage_id', 'any!', voyage))
        if scope in ('history', 'planning'):
            result = (Domain('vessel_id', 'in', self.mg_allowed_vessel_ids.ids)
                      & Domain('voyage_id', 'any!', voyage)
                      & self._mg_cargo_captured_scope_domain())
            if scope == 'planning':
                result &= Domain('source_estimate_id', 'any!', self._mg_charter_scope_domain('estimate'))
            return result
        # SP05 request/decision factories restore the real user and retain an
        # immutable ORM SQL subselect. That query consumes the expanded global
        # voyage rule above, including all legacy request source IDs.
        result = super()._mg_voyage_scope_domain(scope, company_ids)
        if scope == 'request':
            return result & self._mg_cargo_captured_scope_domain()
        if scope == 'decision':
            return result & Domain('request_id', 'any!', self._mg_cargo_captured_scope_domain())
        return result

    def _mg_cargo_scope_domain(self, scope):
        if not self._mg_cargo_restricted():
            return Domain.TRUE
        shipment = self._mg_cargo_shipment_domain()
        allocation = (Domain('voyage_id', 'any!', self._mg_cargo_voyage_domain())
                      & Domain('shipment_id', 'any!', shipment))
        if scope == 'shipment':
            return shipment
        if scope in ('shipment_child', 'package'):
            return Domain('shipment_id', 'any!', shipment)
        if scope == 'allocation':
            return allocation
        observation = Domain('cargo_id', 'any!', allocation)
        if scope == 'observation':
            return observation
        if scope == 'tally_correction':
            return Domain('tally_id', 'any!', observation)
        if scope == 'survey_correction':
            return Domain('survey_id', 'any!', observation)
        raise ValueError('Unknown cargo scope')


class CargoApprovalRequest(models.Model):
    _inherit = 'mg.approval.request'

    mg_cargo_scope_vessel_ids = fields.Many2many('mg.vessel',
        readonly=True, copy=False, check_company=True, ondelete='restrict',
        string='Captured Cargo Vessel Scope')

    @api.model
    def _capture(self, source, values):
        # The typed source workflow supplies scope, not RPC context defaults.
        # Empty pre-SP06 rows are left unknown; no historical scope is inferred.
        ids = source._mg_cargo_capture_vessel_ids() if source._name == 'mg.voyage' else []
        return super()._capture(source, dict(values,
            mg_cargo_scope_vessel_ids=[Command.set(ids)]))

    def _invalidate(self):
        # A replanned source may become visible on A while its old captured
        # A+B history correctly remains hidden. Invalidating that source must
        # not require reading the old commercial snapshot. Elevation reads
        # fixed relationship/status metadata only, validates the current
        # original-actor source, and can write only the literal invalidation.
        metadata = self.sudo().with_context(prefetch_fields=False)
        captured = metadata.filtered(lambda request:
            request.source_model == 'mg.voyage' and request.mg_cargo_scope_vessel_ids)
        ordinary = self - self.browse(captured.ids)
        if ordinary:
            super(CargoApprovalRequest, ordinary)._invalidate()
        for request in captured:
            source = self.env['mg.voyage'].browse(request.source_id).exists()
            if not source:
                raise AccessError(_('Invalidate approval only through its current authorized voyage.'))
            source.check_access('write')
            if (not self.env.su and not self.env.user.has_group('mg_logistics_core.group_logistics_user')
                    or source.company_id.id != request.company_id.id
                    or source.approval_request_id.id != request.id):
                raise AccessError(_('Invalidate approval only through its current authorized voyage.'))
            if request.status in ('pending', 'approved'):
                request._set_status('invalidated')


class CargoVoyageEvidence(models.AbstractModel):
    _inherit = 'mg.voyage.evidence.mixin'

    mg_cargo_scope_vessel_ids = fields.Many2many('mg.vessel',
        readonly=True, copy=False, check_company=True, ondelete='restrict',
        string='Captured Cargo Vessel Scope')

    @api.model
    def _base_values(self, voyage, payload, label):
        values = super()._base_values(voyage, payload, label)
        values['mg_cargo_scope_vessel_ids'] = [Command.set(voyage._mg_cargo_capture_vessel_ids())]
        return values


class Attachment(models.Model):
    _inherit = 'ir.attachment'

    @api.model
    def _mg_maritime_models(self):
        return super()._mg_maritime_models() | CARGO_MODELS

    @api.model
    def _mg_cargo_file_source(self, model_name, record_id):
        if model_name not in OBSERVATIONS or not record_id:
            return None
        if type(record_id) is not int or record_id <= 0:
            raise ValidationError(_('Select a valid cargo evidence source identifier.'))
        source = self.env[model_name].browse(record_id).exists()
        if not source:
            raise ValidationError(_('Cargo evidence requires an existing observation.'))
        source.check_access('write')
        source.cargo_id.check_access('write')
        source.voyage_id.check_access('write')
        source.shipment_id.check_access('read')
        return source

    def _mg_cargo_file_sources(self):
        result = {}
        # Binding metadata only: source contents and file bytes stay under the
        # original actor's native access checks, including legacy attachments.
        for attachment in self.sudo().with_context(prefetch_fields=False):
            source = self._mg_cargo_file_source(attachment.res_model, attachment.res_id)
            if source is not None:
                result[(source._name, source.id)] = source
        return result

    @api.model
    def _mg_check_cargo_file_changes(self, sources):
        if not sources:
            return
        voyages = self.env['mg.voyage']
        for source in sources.values():
            voyages |= source.voyage_id
        voyages._mg_touch_operations()
        for source in sources.values():
            if source.state == 'filed':
                raise AccessError(_('Filed cargo evidence is permanent. Add evidence to a correction.'))
            if source.voyage_id.state in ('financial_review', 'closed', 'cancelled'):
                raise AccessError(_('Cargo evidence cannot change after cancellation, handover or closure.'))

    @api.model_create_multi
    def create(self, vals_list):
        sources = {}
        for vals in vals_list:
            model = vals.get('res_model', self.env.context.get('default_res_model'))
            record_id = vals.get('res_id', self.env.context.get('default_res_id'))
            source = self._mg_cargo_file_source(model, record_id)
            if source is None:
                continue
            if (vals.get('type', self.env.context.get('default_type', 'binary')) != 'binary'
                    or vals.get('url', self.env.context.get('default_url'))):
                raise ValidationError(_('Upload stored binary cargo evidence.'))
            if vals.get('company_id') and vals['company_id'] != source.company_id.id:
                raise ValidationError(_('Cargo evidence company must match its source.'))
            vals['company_id'] = source.company_id.id
            sources[(source._name, source.id)] = source
        self._mg_check_cargo_file_changes(sources)
        return super().create(vals_list)

    def write(self, vals):
        if FILE_FIELDS.intersection(vals):
            self.check_access('write')
            self.lock_for_update()
            sources = self._mg_cargo_file_sources()
            for attachment in self.sudo().with_context(prefetch_fields=False):
                target = self._mg_cargo_file_source(
                    vals.get('res_model', attachment.res_model), vals.get('res_id', attachment.res_id))
                if target is None:
                    continue
                if vals.get('type', attachment.type) != 'binary' or vals.get('url', attachment.url):
                    raise ValidationError(_('Upload stored binary cargo evidence.'))
                if 'company_id' in vals and vals['company_id'] != target.company_id.id:
                    raise AccessError(_('Cargo evidence company must match its source.'))
                sources[(target._name, target.id)] = target
            self._mg_check_cargo_file_changes(sources)
        return super().write(vals)

    def unlink(self):
        self.check_access('unlink')
        self.lock_for_update()
        self._mg_check_cargo_file_changes(self._mg_cargo_file_sources())
        return super().unlink()
