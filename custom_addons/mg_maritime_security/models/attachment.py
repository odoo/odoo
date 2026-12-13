from odoo import api, models, _
from odoo.exceptions import AccessError, ValidationError
from odoo.fields import Domain


MARITIME_MODELS = frozenset({
    'mg.vessel', 'mg.vessel.history', 'mg.vessel.certificate',
    'mg.vessel.crew.assignment', 'mg.vessel.hold', 'mg.vessel.hatch', 'mg.vessel.crane',
    'mg.voyage', 'mg.voyage.leg', 'mg.voyage.event', 'mg.voyage.cargo',
    'mg.voyage.noon.report', 'mg.approval.request', 'mg.approval.decision',
    'mg.approval.policy', 'mg.approval.policy.version',
    'maintenance.equipment', 'maintenance.request',
})
BINDING_FIELDS = {'res_model', 'res_id', 'res_field', 'public', 'access_token', 'company_id'}


def _maritime_source(env, model_name, record_id):
    """Classify only relationship IDs, never elevate attachment bytes/names."""
    if model_name not in env['ir.attachment']._mg_maritime_models() or not record_id or model_name not in env:
        return False
    if model_name in ('maintenance.equipment', 'maintenance.request'):
        record = env[model_name].sudo().browse(record_id).exists()
        if not record:
            return False
        equipment = record if model_name == 'maintenance.equipment' else record.equipment_id
        return bool(equipment.mg_vessel_id)
    return True


class Attachment(models.Model):
    _inherit = 'ir.attachment'

    @api.model
    def _mg_maritime_models(self):
        """Server-private extension point for higher-level maritime domains."""
        return MARITIME_MODELS

    @api.model
    def _mg_visible_attachment_parents(self, model_name):
        """Original-actor source query; extensions may include archived evidence.

        Keep ACL and global company/vessel rules. This never elevates file bytes
        or makes a public context flag an authorization mechanism.
        """
        return self.env[model_name]._search(Domain.TRUE)

    def _mg_maritime_source_map(self):
        # The native attachment implementation similarly reads SECURITY_FIELDS
        # under elevation before checking the original actor's parent access.
        return {attachment.id: (attachment.res_model, attachment.res_id)
                for attachment in self.sudo().with_context(prefetch_fields=False)
                if _maritime_source(self.env, attachment.res_model, attachment.res_id)}

    def _check_access(self, operation):
        result = super()._check_access(operation)
        if self.env.su or not self:
            return result
        forbidden = result[0] if result else self.browse()
        sources = self._mg_maritime_source_map()
        parent_operation = 'write' if operation in ('create', 'unlink') else operation
        for attachment_id, (model_name, record_id) in sources.items():
            parent = self.env[model_name].browse(record_id)
            if not parent.has_access(parent_operation):
                forbidden |= self.browse(attachment_id)
        if forbidden:
            message = self.env._('The source maritime record is outside your authorized vessel access.')
            return forbidden, lambda: AccessError(message)
        return result

    @api.model
    def _search(self, domain, offset=0, limit=None, order=None, *, active_test=True, bypass_access=False):
        if (not self.env.su and not bypass_access
                and self.env.user.has_group('mg_maritime_security.group_vessel_restricted')
                and not self.env.user.has_group('mg_maritime_security.group_fleet_wide')):
            # Also filter legacy public attachments, which Odoo normally grants
            # directly in SQL before evaluating parent checks. Subqueries apply
            # the normal parent ACL/rules without materializing business data.
            maritime_models = self._mg_maritime_models()
            alternatives = [Domain('res_model', 'not in', sorted(maritime_models))]
            for model_name in sorted(maritime_models):
                if model_name not in self.env:
                    continue
                model = self.env[model_name]
                if model.has_access('read'):
                    visible = self._mg_visible_attachment_parents(model_name)
                    alternatives.append(Domain('res_model', '=', model_name) & Domain('res_id', 'in', visible))
                if model_name in ('maintenance.equipment', 'maintenance.request'):
                    field = 'mg_vessel_id' if model_name == 'maintenance.equipment' else 'equipment_id.mg_vessel_id'
                    unrelated = model.sudo()._search(Domain(field, '=', False))
                    alternatives.append(Domain('res_model', '=', model_name) & Domain('res_id', 'in', unrelated))
            domain = Domain(domain) & Domain.OR(alternatives)
        return super()._search(domain, offset=offset, limit=limit, order=order,
                               active_test=active_test, bypass_access=bypass_access)

    @api.model_create_multi
    def create(self, vals_list):
        for values in vals_list:
            model_name = values.get('res_model', self.env.context.get('default_res_model'))
            record_id = values.get('res_id', self.env.context.get('default_res_id'))
            if _maritime_source(self.env, model_name, record_id):
                if values.get('public', self.env.context.get('default_public', False)) or values.get('access_token', self.env.context.get('default_access_token')):
                    raise AccessError(_('Maritime evidence must be private and cannot use shared access tokens.'))
                values.update(public=False, access_token=False, res_model=model_name, res_id=record_id)
        return super().create(vals_list)

    def _mg_is_certificate_evidence(self):
        # Existence-only lookup across explicit attachment IDs; no source
        # metadata/content is exposed to a user without certificate ACLs.
        return bool(self.env['mg.vessel.certificate'].sudo().search_count([
            ('attachment_ids', 'in', self.ids)], limit=1))

    def write(self, values):
        content_fields = {'name', 'datas', 'raw', 'db_datas', 'store_fname', 'checksum',
                          'file_size', 'mimetype', 'url', 'type'}
        if content_fields & values.keys():
            self.check_access('write')
            self.lock_for_update()
            if self._mg_is_certificate_evidence():
                raise AccessError(_('Certificate evidence bytes are immutable. Upload a new attachment.'))
        if BINDING_FIELDS & values.keys():
            self.check_access('write')
            self.lock_for_update()
            sources = self._mg_maritime_source_map()
            for attachment in self:
                prior = sources.get(attachment.id)
                target_model = values.get('res_model', attachment.res_model)
                target_id = values.get('res_id', attachment.res_id)
                target_is_maritime = _maritime_source(self.env, target_model, target_id)
                if prior:
                    if any(key in values and (values[key] or False) != (attachment[key] or False)
                           for key in ('res_model', 'res_id', 'res_field', 'company_id')):
                        raise AccessError(_('Maritime evidence cannot be rebound to another record. Upload separate evidence.'))
                if prior or target_is_maritime:
                    if values.get('public') or values.get('access_token'):
                        raise AccessError(_('Maritime evidence cannot be published or shared by access token.'))
                    values = dict(values, public=False, access_token=False)
        return super().write(values)

    def unlink(self):
        self.check_access('unlink')
        self.lock_for_update()
        if self._mg_is_certificate_evidence():
            raise AccessError(_('Attachments referenced by vessel certificates cannot be deleted.'))
        return super().unlink()

    def _can_return_content(self, field_name=None, access_token=None):
        if self._mg_maritime_source_map() and not self.env.su:
            self.check_access('read')
            return True
        return super()._can_return_content(field_name=field_name, access_token=access_token)


class Binary(models.AbstractModel):
    _inherit = 'ir.binary'

    def _find_record(self, xmlid=None, res_model='ir.attachment', res_id=None,
                     access_token=None, field=None):
        record = super()._find_record(xmlid=xmlid, res_model=res_model, res_id=res_id,
                                      access_token=access_token, field=field)
        # Native limited binary tokens are accepted *before* _can_return_content
        # and may return sudo. Reapply the original actor's authorization before
        # any bytes reach the stream, including previously issued valid tokens.
        original = record.with_env(self.env)
        maritime = (_maritime_source(self.env, original._name, original.id)
                    if original._name != 'ir.attachment' else bool(original._mg_maritime_source_map()))
        if maritime and not self.env.su:
            original.check_access('read')
            return original
        return record


class Certificate(models.Model):
    _inherit = 'mg.vessel.certificate'

    def _mg_bind_private_evidence(self):
        for certificate in self:
            for attachment in certificate.attachment_ids:
                attachment.check_access('write')
                attachment.lock_for_update()
                metadata = attachment.sudo().with_context(prefetch_fields=False)
                if metadata.public or metadata.access_token:
                    raise AccessError(_('Certificate evidence must be private and must not have a shared token.'))
                if metadata.company_id and metadata.company_id != certificate.company_id:
                    raise ValidationError(_('Certificate evidence must belong to the certificate company.'))
                if metadata.res_model and metadata.res_id:
                    expected = {('mg.vessel', certificate.vessel_id.id), ('mg.vessel.certificate', certificate.id)}
                    if (metadata.res_model, metadata.res_id) not in expected:
                        raise ValidationError(_('Evidence is already bound to a different maritime record.'))
                    # Touch row under lock: concurrent rebinding or publication
                    # cannot overlook this new evidence relationship.
                    attachment.write({'public': False, 'access_token': False})
                else:
                    attachment.write({'res_model': 'mg.vessel.certificate', 'res_id': certificate.id,
                                      'company_id': certificate.company_id.id,
                                      'public': False, 'access_token': False})

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        records._mg_bind_private_evidence()
        return records

    def write(self, values):
        result = super().write(values)
        if {'attachment_ids', 'vessel_id', 'company_id'} & values.keys():
            self._mg_bind_private_evidence()
        return result
