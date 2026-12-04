"""Private stored commercial evidence, permanently frozen on submission.

Only fixed binding metadata is classified under elevation. Source rights,
company checks, evidence bytes and source revisions use the original actor.
Native Sales/CRM attachment sharing remains governed by their native policies.
"""
from hashlib import sha1

from odoo import api, fields, models, _
from odoo.exceptions import AccessError, ValidationError
from odoo.fields import Domain


EVIDENCE_CONTENT = frozenset({
    'name', 'datas', 'raw', 'db_datas', 'store_fname', 'checksum', 'file_size',
    'mimetype', 'url', 'type',
})


class CharterFixture(models.Model):
    _inherit = 'mg.charter.fixture'

    def _mg_commercial_evidence_domain(self):
        self.ensure_one()
        return Domain('res_model', '=', self._name) & Domain('res_id', '=', self.id)

    def _mg_commercial_bound_evidence(self):
        self.ensure_one()
        self.check_access('read')
        return self.env['ir.attachment'].search(self._mg_commercial_evidence_domain()).sorted('id')

    def _approval_material_payload(self):
        payload = super()._approval_material_payload()
        payload['commercial_evidence'] = self._mg_commercial_bound_evidence()._mg_commercial_evidence_payload()
        return payload

    def _submit_approval(self, *args, **kwargs):
        result = super()._submit_approval(*args, **kwargs)
        for fixture in self:
            fixture._mg_commercial_bound_evidence()._mg_freeze_commercial_evidence(fixture)
        return result


class Attachment(models.Model):
    _inherit = 'ir.attachment'

    mg_commercial_evidence_frozen = fields.Boolean(default=False, readonly=True, copy=False)

    @api.model
    def _mg_commercial_source_bindings(self):
        """Typed model-to-parent-field extension point, never caller supplied."""
        return {'mg.charter.fixture': False}

    @api.model
    def _mg_maritime_models(self):
        return super()._mg_maritime_models() | frozenset(self._mg_commercial_source_bindings())

    @api.model
    def _mg_commercial_parent(self, model_name, record_id):
        bindings = self._mg_commercial_source_bindings()
        if model_name not in bindings or not record_id:
            return False
        if type(record_id) is not int or record_id <= 0:
            raise ValidationError(_('Commercial evidence must bind to a valid source identifier.'))
        record = self.env[model_name].browse(record_id).exists()
        if not record:
            raise ValidationError(_('Commercial evidence must bind to an existing source record.'))
        record.check_access('write')
        parent = record[bindings[model_name]] if bindings[model_name] else record
        parent.check_access('write')
        return parent

    def _mg_commercial_sources(self):
        sources = {}
        # Fixed source binding IDs only after native original-actor access;
        # no names, commercial data or evidence bytes are read under sudo.
        for attachment in self.sudo().with_context(prefetch_fields=False):
            parent = self._mg_commercial_parent(attachment.res_model, attachment.res_id)
            if parent:
                sources[parent._name, parent.id] = parent
        return list(sources.values())

    @api.model
    def _mg_touch_commercial_sources(self, sources):
        unique = {(source._name, source.id): source for source in sources if source}
        for key in sorted(unique):
            source = unique[key]
            source.check_access('write')
            source.lock_for_update()
            if source.state not in ('draft', 'rejected'):
                raise AccessError(_('Commercial evidence can only be added or revised before submission.'))
            source._approval_touch_content()

    @api.model
    def _mg_check_commercial_evidence_type(self, attachment_type, url):
        if attachment_type != 'binary' or url:
            raise ValidationError(_('Upload commercial evidence as stored files. External URL content cannot be frozen or approved.'))

    def _mg_check_binary_commercial_evidence(self, require_content=False):
        self.check_access('read')
        for attachment in self:
            self._mg_check_commercial_evidence_type(attachment.type, attachment.url)
            if require_content:
                content = attachment.raw
                if not content or not attachment.checksum or sha1(content).hexdigest() != attachment.checksum:
                    raise ValidationError(_('Commercial evidence must contain a stored file matching its checksum before submission.'))

    def _mg_commercial_evidence_payload(self):
        self._mg_check_binary_commercial_evidence(require_content=True)
        return [
            {'id': attachment.id, 'checksum': attachment.checksum or False,
             'type': attachment.type, 'url': attachment.url or False,
             'res_model': attachment.res_model, 'res_id': attachment.res_id}
            for attachment in self.sorted('id')]

    @api.model_create_multi
    def create(self, vals_list):
        sources = []
        for values in vals_list:
            if 'mg_commercial_evidence_frozen' in values:
                raise AccessError(_('Commercial evidence freeze markers are server controlled.'))
            # Untrusted default_* flags cannot manufacture or remove authority.
            values['mg_commercial_evidence_frozen'] = False
            parent = self._mg_commercial_parent(
                values.get('res_model', self.env.context.get('default_res_model')),
                values.get('res_id', self.env.context.get('default_res_id')))
            if parent:
                self._mg_check_commercial_evidence_type(
                    values.get('type', self.env.context.get('default_type', 'binary')),
                    values.get('url', self.env.context.get('default_url')))
                company_id = values.get('company_id', self.env.context.get('default_company_id'))
                if company_id and company_id != parent.company_id.id:
                    raise ValidationError(_('Commercial evidence must belong to its source company.'))
                values['company_id'] = parent.company_id.id
                sources.append(parent)
        self._mg_touch_commercial_sources(sources)
        return super().create(vals_list)

    def write(self, values):
        if 'mg_commercial_evidence_frozen' in values:
            raise AccessError(_('Commercial evidence freeze markers are server controlled.'))
        content_change = bool(EVIDENCE_CONTENT & values.keys() or {'res_model', 'res_id'} & values.keys())
        if content_change or 'company_id' in values:
            self.check_access('write')
            self.lock_for_update()
            sources = self._mg_commercial_sources()
            if content_change and any(self.mapped('mg_commercial_evidence_frozen')):
                raise AccessError(_('Submitted commercial evidence cannot be changed. Upload evidence for a new revision.'))
            if 'company_id' in values and any(parent.company_id.id != values['company_id'] for parent in sources):
                raise ValidationError(_('Commercial evidence must remain in its source company.'))
            for attachment in self.sudo().with_context(prefetch_fields=False):
                parent = self._mg_commercial_parent(
                    values.get('res_model', attachment.res_model),
                    values.get('res_id', attachment.res_id))
                if parent:
                    company_id = values.get('company_id', attachment.company_id.id)
                    if company_id and company_id != parent.company_id.id:
                        raise ValidationError(_('Commercial evidence must belong to its source company.'))
                    self._mg_check_commercial_evidence_type(
                        values.get('type', attachment.type), values.get('url', attachment.url))
                    sources.append(parent)
            if content_change:
                self._mg_touch_commercial_sources(sources)
        return super().write(values)

    def unlink(self):
        self.check_access('unlink')
        self.lock_for_update()
        if any(self.mapped('mg_commercial_evidence_frozen')):
            raise AccessError(_('Submitted commercial evidence cannot be deleted.'))
        self._mg_touch_commercial_sources(self._mg_commercial_sources())
        return super().unlink()

    def _mg_freeze_commercial_evidence(self, source):
        source.ensure_one()
        source.check_access('write')
        self.check_access('read')
        source.lock_for_update()
        self.lock_for_update()
        self._mg_check_binary_commercial_evidence(require_content=True)
        if any(parent != source for parent in self._mg_commercial_sources()):
            raise ValidationError(_('Evidence cannot be frozen for another commercial source.'))
        # Typed server-private irreversible marker; no caller-selected fields.
        return super(Attachment, self).write({'mg_commercial_evidence_frozen': True})
