"""Multi-vessel scope and immutable evidence for vessel agreement versions."""
from hashlib import sha1

from odoo import api, fields, models, _
from odoo.exceptions import AccessError, ValidationError
from odoo.fields import Domain


AGREEMENT_MODELS = frozenset({
    'mg.vessel.agreement', 'mg.vessel.agreement.party', 'mg.vessel.responsibility',
})
EVIDENCE_CONTENT = frozenset({
    'name', 'datas', 'raw', 'db_datas', 'store_fname', 'checksum', 'file_size',
    'mimetype', 'url', 'type',
})


class Users(models.Model):
    _inherit = 'res.users'

    def _mg_agreement_scope_domain(self, scope):
        """Return a native domain, never source rows or user-selected SQL.

        ``not any!`` intentionally bypasses related vessel rules for a fixed
        ID-only exclusion query. Plain ``not any`` could hide unassigned B
        inside an A+B agreement. Explicit active criteria include archived
        vessels. Native company rules continue to intersect every source rule.
        """
        self.ensure_one()
        if (not self.has_group('mg_maritime_security.group_vessel_restricted')
                or self.has_group('mg_maritime_security.group_fleet_wide')):
            return Domain.TRUE
        allowed = self.mg_allowed_vessel_ids.ids
        all_vessels = Domain('active', 'in', [True, False])
        complete = (Domain('vessel_ids', 'any!', all_vessels)
                    & Domain('vessel_ids', 'not any!', all_vessels & Domain('id', 'not in', allowed)))
        own_empty = (Domain('vessel_ids', '=', False)
                     & Domain('state', 'in', ['draft', 'rejected'])
                     & Domain('create_uid', '=', self.id))
        agreement = complete | own_empty
        request = (Domain('mg_vessel_agreement_id', '=', False)
                   | Domain('mg_vessel_agreement_id', 'any!', agreement))
        if scope == 'agreement':
            return agreement
        if scope == 'child':
            return Domain('agreement_id', 'any!', agreement) & Domain('vessel_id', 'in', allowed)
        if scope == 'wizard':
            return Domain('agreement_id', 'any!', agreement)
        if scope == 'request':
            return request
        if scope == 'decision':
            return Domain('request_id', 'any!', request)
        raise ValueError('Unsupported vessel-agreement rule scope')


class ApprovalRequest(models.Model):
    _inherit = 'mg.approval.request'

    mg_vessel_agreement_id = fields.Many2one('mg.vessel.agreement', readonly=True,
        copy=False, check_company=True, ondelete='restrict', index=True)

    @api.model
    def _capture(self, source, values):
        # The original typed factory checks source write access and fixes the
        # actor/company/model/ID. Override every context/default bridge value.
        return super()._capture(source, dict(values,
            mg_vessel_agreement_id=source.id if source._name == 'mg.vessel.agreement' else False))

    @api.constrains('source_model', 'source_id', 'mg_vessel_agreement_id')
    def _check_agreement_source(self):
        for request in self:
            if request.source_model == 'mg.vessel.agreement':
                if request.mg_vessel_agreement_id.id != request.source_id:
                    raise ValidationError(_('Agreement approval history must bind to its actual source version.'))
            elif request.mg_vessel_agreement_id:
                raise ValidationError(_('Only agreement approval sources may carry an agreement binding.'))


class Agreement(models.Model):
    _inherit = 'mg.vessel.agreement'

    def _mg_bound_evidence(self):
        self.ensure_one()
        self.check_access('read')
        domain = Domain.OR([
            Domain('res_model', '=', self._name) & Domain('res_id', '=', self.id),
            Domain('res_model', '=', 'mg.vessel.agreement.party') & Domain('res_id', 'in', self.party_ids.ids),
            Domain('res_model', '=', 'mg.vessel.responsibility') & Domain('res_id', 'in', self.responsibility_ids.ids),
        ])
        return self.env['ir.attachment'].search(domain).sorted('id')

    def _approval_material_payload(self):
        payload = super()._approval_material_payload()
        evidence = self._mg_bound_evidence()
        evidence._mg_check_binary_agreement_evidence(require_content=True)
        payload['agreement_evidence'] = [
            {'id': attachment.id, 'checksum': attachment.checksum or False,
             'type': attachment.type, 'url': attachment.url or False,
             'res_model': attachment.res_model, 'res_id': attachment.res_id}
            for attachment in evidence]
        return payload

    def _submit_approval(self, *args, **kwargs):
        result = super()._submit_approval(*args, **kwargs)
        for agreement in self:
            agreement._mg_bound_evidence()._mg_freeze_agreement_evidence(agreement)
        return result


class Attachment(models.Model):
    _inherit = 'ir.attachment'

    mg_agreement_evidence_frozen = fields.Boolean(default=False, readonly=True, copy=False)

    @api.model
    def _mg_maritime_models(self):
        return super()._mg_maritime_models() | AGREEMENT_MODELS

    @api.model
    def _mg_check_agreement_evidence_type(self, attachment_type, url):
        if attachment_type != 'binary' or url:
            raise ValidationError(_('Upload agreement evidence as stored files. External URL content cannot be frozen or approved.'))

    def _mg_check_binary_agreement_evidence(self, require_content=False):
        self.check_access('read')
        for attachment in self:
            self._mg_check_agreement_evidence_type(attachment.type, attachment.url)
            if require_content:
                content = attachment.raw
                if not content or not attachment.checksum or sha1(content).hexdigest() != attachment.checksum:
                    raise ValidationError(_('Agreement evidence must contain a stored file matching its checksum before submission.'))

    @api.model
    def _mg_agreement_parent(self, model_name, record_id):
        if model_name not in AGREEMENT_MODELS or not record_id:
            return self.env['mg.vessel.agreement']
        source = self.env[model_name].browse(record_id).exists()
        if not source:
            raise ValidationError(_('Agreement evidence must bind to an existing source record.'))
        source.check_access('write')
        return source if model_name == 'mg.vessel.agreement' else source.agreement_id

    def _mg_agreement_sources(self):
        agreements = self.env['mg.vessel.agreement']
        # Fixed attachment binding metadata only, after native original-actor
        # access. No evidence bytes, names or business-party payloads are elevated.
        for attachment in self.sudo().with_context(prefetch_fields=False):
            agreements |= self._mg_agreement_parent(attachment.res_model, attachment.res_id)
        return agreements

    @api.model
    def _mg_touch_agreement_sources(self, agreements):
        if not agreements:
            return
        agreements.check_access('write')
        agreements.lock_for_update()
        if any(record.state not in ('draft', 'rejected') for record in agreements):
            raise AccessError(_('Agreement evidence can only be added or revised before submission.'))
        agreements._approval_touch_content()

    @api.model_create_multi
    def create(self, vals_list):
        agreements = self.env['mg.vessel.agreement']
        for values in vals_list:
            if 'mg_agreement_evidence_frozen' in values:
                raise AccessError(_('Agreement evidence freeze markers are server controlled.'))
            values['mg_agreement_evidence_frozen'] = False
            agreement = self._mg_agreement_parent(
                values.get('res_model', self.env.context.get('default_res_model')),
                values.get('res_id', self.env.context.get('default_res_id')))
            if agreement:
                self._mg_check_agreement_evidence_type(
                    values.get('type', self.env.context.get('default_type', 'binary')),
                    values.get('url', self.env.context.get('default_url')))
                company_id = values.get('company_id', self.env.context.get('default_company_id'))
                if company_id and company_id != agreement.company_id.id:
                    raise ValidationError(_('Agreement evidence must belong to its source company.'))
                values['company_id'] = agreement.company_id.id
            agreements |= agreement
        self._mg_touch_agreement_sources(agreements)
        return super().create(vals_list)

    def write(self, values):
        if 'mg_agreement_evidence_frozen' in values:
            raise AccessError(_('Agreement evidence freeze markers are server controlled.'))
        if 'company_id' in values:
            self.check_access('write')
            agreements = self._mg_agreement_sources()
            if any(record.company_id.id != values['company_id'] for record in agreements):
                raise ValidationError(_('Agreement evidence must remain in its source company.'))
        if EVIDENCE_CONTENT & values.keys() or {'res_model', 'res_id'} & values.keys():
            self.check_access('write')
            self.lock_for_update()
            if any(self.mapped('mg_agreement_evidence_frozen')):
                raise AccessError(_('Submitted agreement evidence cannot be changed. Upload a new version.'))
            agreements = self._mg_agreement_sources()
            if {'res_model', 'res_id'} & values.keys():
                for attachment in self.sudo().with_context(prefetch_fields=False):
                    target = self._mg_agreement_parent(
                        values.get('res_model', attachment.res_model), values.get('res_id', attachment.res_id))
                    if target:
                        company_id = values.get('company_id', attachment.company_id.id)
                        if company_id and company_id != target.company_id.id:
                            raise ValidationError(_('Agreement evidence must belong to its source company.'))
                    agreements |= target
            for attachment in self.sudo().with_context(prefetch_fields=False):
                parent = self._mg_agreement_parent(
                    values.get('res_model', attachment.res_model), values.get('res_id', attachment.res_id))
                if parent:
                    self._mg_check_agreement_evidence_type(
                        values.get('type', attachment.type), values.get('url', attachment.url))
            self._mg_touch_agreement_sources(agreements)
        return super().write(values)

    def unlink(self):
        self.check_access('unlink')
        self.lock_for_update()
        if any(self.mapped('mg_agreement_evidence_frozen')):
            raise AccessError(_('Submitted agreement evidence cannot be deleted.'))
        self._mg_touch_agreement_sources(self._mg_agreement_sources())
        return super().unlink()

    def _mg_freeze_agreement_evidence(self, agreement):
        agreement.ensure_one()
        agreement.check_access('write')
        self.check_access('read')
        self.lock_for_update()
        self._mg_check_binary_agreement_evidence(require_content=True)
        if self._mg_agreement_sources() - agreement:
            raise ValidationError(_('Evidence cannot be frozen for a different agreement version.'))
        # Typed server-private marker write only; never accepts caller fields.
        # Original source write/read authorization was checked above.
        return super(Attachment, self).write({'mg_agreement_evidence_frozen': True})


class AgreementParty(models.Model):
    _inherit = 'mg.vessel.agreement.party'

    def unlink(self):
        self.check_access('unlink')
        # Fixed source-ID existence metadata retains historical document links;
        # source deletion is never authorized through elevated permissions.
        if self.env['ir.attachment'].sudo().search_count([
                ('res_model', '=', self._name), ('res_id', 'in', self.ids),
                ('mg_agreement_evidence_frozen', '=', True)], limit=1):
            raise AccessError(_('Agreement rows with submitted evidence cannot be deleted.'))
        return super().unlink()


class Responsibility(models.Model):
    _inherit = 'mg.vessel.responsibility'

    def unlink(self):
        self.check_access('unlink')
        if self.env['ir.attachment'].sudo().search_count([
                ('res_model', '=', self._name), ('res_id', 'in', self.ids),
                ('mg_agreement_evidence_frozen', '=', True)], limit=1):
            raise AccessError(_('Agreement rows with submitted evidence cannot be deleted.'))
        return super().unlink()


class AgreementAmendment(models.TransientModel):
    _inherit = 'mg.vessel.agreement.amendment'

    company_id = fields.Many2one(related='agreement_id.company_id', store=True, readonly=True)

    @api.model_create_multi
    def create(self, vals_list):
        for values in vals_list:
            agreement_id = values.get('agreement_id', self.env.context.get('default_agreement_id'))
            if agreement_id:
                self.env['mg.vessel.agreement'].browse(agreement_id).check_access('write')
        return super().create(vals_list)

    def write(self, values):
        if values.get('agreement_id'):
            self.env['mg.vessel.agreement'].browse(values['agreement_id']).check_access('write')
        return super().write(values)

    def action_create(self):
        self.check_access('write')
        self.agreement_id.check_access('write')
        return super().action_create()
