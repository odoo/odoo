"""Original-actor source, approval and artifact scope."""
from odoo import api, fields, models, _
from odoo.exceptions import AccessError, ValidationError
from odoo.fields import Domain

SOURCE = 'mg.maritime.document'
CONTENT = {'name', 'raw', 'datas', 'db_datas', 'store_fname', 'checksum', 'file_size',
    'mimetype', 'type', 'url', 'public', 'access_token', 'company_id', 'res_model', 'res_id', 'res_field',
    'create_uid', 'create_date', 'write_uid', 'write_date'}


class Users(models.Model):
    _inherit = 'res.users'

    def _mg_document_domain(self, scope, company_ids=None):
        self.ensure_one()
        companies = company_ids or self.company_ids.ids
        def visible(model_name):
            model = self.env[model_name].with_user(self.id).with_context(active_test=False, allowed_company_ids=companies)
            return model._search(Domain.TRUE).subselect() if model.has_access('read') else []
        if scope == 'source':
            result = (Domain('vessel_id', 'in', visible('mg.vessel'))
                & (Domain('voyage_id', '=', False) | Domain('voyage_id', 'in', visible('mg.voyage')))
                & (Domain('port_call_id', '=', False) | Domain('port_call_id', 'in', visible('mg.voyage.port.call')))
                & (Domain('shipment_id', '=', False) | Domain('shipment_id', 'in', visible('mg.shipment'))))
            if self._mg_cargo_restricted():
                result &= ~Domain('captured_vessel_ids', 'any!',
                    Domain('active', 'in', [True, False]) & Domain('id', 'not in', self.mg_allowed_vessel_ids.ids))
            return result
        if scope in ('request', 'decision'):
            result = Domain('source_model', '!=', SOURCE) | (
                Domain('source_model', '=', SOURCE) & Domain('source_id', 'in', visible(SOURCE)))
            return result if scope == 'request' else Domain('request_id', 'any!', result)
        if scope == 'shipment_document':
            return Domain('controlled_document_id', '=', False) | Domain('controlled_document_id', 'in', visible(SOURCE))
        raise ValueError('Unknown controlled document scope')


class Attachment(models.Model):
    _inherit = 'ir.attachment'

    mg_controlled_frozen = fields.Boolean(readonly=True, copy=False)

    @api.model
    def _mg_maritime_models(self):
        return super()._mg_maritime_models() | {SOURCE}

    @api.model
    def _mg_visible_attachment_parents(self, model_name):
        if model_name == SOURCE:
            return self.env[SOURCE].with_context(active_test=False)._search(Domain.TRUE)
        return super()._mg_visible_attachment_parents(model_name)

    @api.model_create_multi
    def create(self, vals_list):
        if 'default_mg_controlled_frozen' in self.env.context:
            raise AccessError(_('Artifact freeze provenance is server controlled.'))
        for values in vals_list:
            if 'mg_controlled_frozen' in values:
                raise AccessError(_('Artifact freeze provenance is server controlled.'))
            if values.get('res_model', self.env.context.get('default_res_model')) == SOURCE:
                identifier = values.get('res_id', self.env.context.get('default_res_id'))
                if type(identifier) is not int or identifier <= 0:
                    raise ValidationError(_('A controlled artifact needs a saved document.'))
                document = self.env[SOURCE].browse(identifier).exists()
                document.check_access('write')
                if not document or document.state != 'approved' or not document.rendering:
                    raise AccessError(_('Controlled artifacts are created only by native issuance.'))
                if values.get('type', 'binary') != 'binary' or values.get('url'):
                    raise ValidationError(_('A controlled artifact must contain stored PDF bytes.'))
                values.update(company_id=document.company_id.id, public=False, access_token=False)
        return super().create(vals_list)

    def _mg_freeze_controlled_document(self, source):
        source.ensure_one(); source.check_access('write'); self.check_access('write')
        if source._name != SOURCE or source.state != 'approved' or not source.rendering:
            raise AccessError(_('Only the active issuance action may freeze its artifact.'))
        if any(file.res_model != SOURCE or file.res_id != source.id for file in self):
            raise ValidationError(_('The artifact must retain the exact controlled source.'))
        return super().write({'mg_controlled_frozen': True})

    def write(self, vals):
        if 'mg_controlled_frozen' in vals:
            raise AccessError(_('Artifact freeze provenance is server controlled.'))
        if vals.get('res_model') == SOURCE:
            # A generic pre-existing file cannot become an issued artifact by
            # rebinding through the native attachment API.
            self.check_access('write')
            raise AccessError(_('Controlled artifacts are created only by native issuance.'))
        if CONTENT & vals.keys():
            self.check_access('write'); self.lock_for_update()
            if any(self.mapped('mg_controlled_frozen')):
                raise AccessError(_('Issued document bytes and bindings are permanent.'))
        return super().write(vals)

    def unlink(self):
        self.check_access('unlink'); self.lock_for_update()
        if any(self.mapped('mg_controlled_frozen')):
            raise AccessError(_('Issued document artifacts cannot be deleted.'))
        return super().unlink()
