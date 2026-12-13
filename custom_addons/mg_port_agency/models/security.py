"""Finite source domains and permanent stored-evidence protection."""
from odoo import api, fields, models, _
from odoo.exceptions import AccessError, ValidationError
from odoo.fields import Domain
from .agency import MODELS

CONTENT = frozenset({'name', 'datas', 'raw', 'db_datas', 'store_fname', 'checksum',
    'file_size', 'mimetype', 'type', 'url', 'res_model', 'res_id', 'res_field',
    'company_id', 'public', 'access_token', 'create_uid', 'create_date', 'write_uid', 'write_date'})
AUDIT = frozenset({'create_uid', 'create_date', 'write_uid', 'write_date'})


class Users(models.Model):
    _inherit = 'res.users'

    def _mg_agency_domain(self, scope, company_ids=None):
        self.ensure_one()
        voyage = self._mg_voyage_scope_domain('voyage', company_ids)
        assets = Domain.TRUE
        if (self.has_group('mg_maritime_security.group_vessel_restricted')
                and not self.has_group('mg_maritime_security.group_fleet_wide')):
            assets = ~Domain('captured_vessel_ids', 'any!',
                Domain('active', 'in', [True, False]) & Domain('id', 'not in', self.mg_allowed_vessel_ids.ids))
        source = Domain('port_call_id', 'any!', Domain('voyage_id', 'any!', voyage)) & assets
        if scope == 'source':
            return source
        if scope in ('pda_line', 'advance'):
            domain = Domain('pda_id', 'any!', source)
        elif scope in ('fda_line', 'invoice', 'review'):
            domain = Domain('fda_id', 'any!', source)
        elif scope in ('request', 'decision'):
            choices = [Domain('source_model', 'not in', sorted(MODELS))]
            for name in sorted(MODELS):
                model = self.env[name].with_user(self.id).with_context(active_test=False,
                    allowed_company_ids=company_ids or self.company_ids.ids)
                visible = model._search(Domain.TRUE).subselect() if model.has_access('read') else []
                choices.append(Domain('source_model', '=', name) & Domain('source_id', 'in', visible))
            request = Domain.OR(choices)
            return request if scope == 'request' else Domain('request_id', 'any!', request)
        else:
            raise ValueError('Unknown agency scope')
        if scope in ('advance', 'invoice', 'review'):
            def visible(model_name):
                model = self.env[model_name].with_user(self.id).with_context(
                    allowed_company_ids=company_ids or self.company_ids.ids)
                return model._search(Domain.TRUE).subselect() if model.has_access('read') else []
            if scope == 'invoice':
                domain &= Domain('invoice_id', 'in', visible('account.move'))
            elif scope == 'advance':
                domain &= Domain('payment_id', 'in', visible('account.payment'))
            else:
                domain &= (~Domain('invoice_ids', 'any!', ~Domain('id', 'in', visible('account.move')))
                           & ~Domain('payment_ids', 'any!', ~Domain('id', 'in', visible('account.payment'))))
        return domain


class Attachment(models.Model):
    _inherit = 'ir.attachment'

    mg_agency_frozen = fields.Boolean(readonly=True, copy=False, default=False)

    @api.model
    def _mg_maritime_models(self):
        return super()._mg_maritime_models() | MODELS | {'mg.port.accounting.review',
            'mg.port.agent.advance', 'mg.port.invoice.reference'}

    @api.model
    def _mg_visible_attachment_parents(self, model_name):
        if model_name in MODELS:
            return self.env[model_name].with_context(active_test=False)._search(Domain.TRUE)
        return super()._mg_visible_attachment_parents(model_name)

    @api.model
    def _mg_agency_source(self, model_name, identifier):
        if model_name not in MODELS or not identifier:
            return False
        if type(identifier) is not int or identifier <= 0:
            raise ValidationError(_('Select an existing agency evidence source.'))
        source = self.env[model_name].browse(identifier).exists()
        if not source:
            raise ValidationError(_('Agency evidence requires a saved source.'))
        source.check_access('write')
        # File membership changes serialize with submission over the source
        # row. An uploader with an older Draft snapshot cannot append evidence
        # after another transaction has committed a frozen approval snapshot.
        source._approval_touch_content()
        if source.state not in ('draft', 'rejected'):
            raise AccessError(_('Add agency evidence only to a permitted draft.'))
        return source

    def _mg_freeze_agency(self):
        self.check_access('read')
        for file in self:
            # Typed source submission already checked original-actor file bytes.
            if file.res_model not in MODELS:
                raise ValidationError(_('Only agency-source evidence uses this freeze marker.'))
            self.env[file.res_model].browse(file.res_id).check_access('write')
        return super(Attachment, self).write({'mg_agency_frozen': True})

    @api.model_create_multi
    def create(self, vals_list):
        if 'default_mg_agency_frozen' in self.env.context:
            raise AccessError(_('Evidence freeze provenance is server controlled.'))
        for values in vals_list:
            if 'mg_agency_frozen' in values:
                raise AccessError(_('Evidence freeze provenance is server controlled.'))
            source = self._mg_agency_source(values.get('res_model', self.env.context.get('default_res_model')),
                values.get('res_id', self.env.context.get('default_res_id')))
            if source:
                if AUDIT & values.keys() or any('default_' + name in self.env.context for name in AUDIT):
                    raise AccessError(_('Agency provenance and approval evidence are server controlled.'))
                if values.get('type', self.env.context.get('default_type', 'binary')) != 'binary' or values.get('url', self.env.context.get('default_url')):
                    raise ValidationError(_('Agency evidence must contain stored binary bytes.'))
                if values.get('company_id') and values['company_id'] != source.company_id.id:
                    raise ValidationError(_('Evidence company must match its agency source.'))
                values['company_id'] = source.company_id.id
        return super().create(vals_list)

    def write(self, vals):
        if 'mg_agency_frozen' in vals:
            raise AccessError(_('Evidence freeze provenance is server controlled.'))
        if CONTENT & vals.keys():
            self.check_access('write'); self.lock_for_update()
            if any(self.mapped('mg_agency_frozen')):
                raise AccessError(_('Captured agency evidence is permanent. Preserve its original bytes and binding.'))
            # Relationship metadata only. Original source authorization follows
            # for both old and new bindings; file content is never elevated.
            for file in self.sudo().with_context(prefetch_fields=False):
                old = self._mg_agency_source(file.res_model, file.res_id)
                new = self._mg_agency_source(vals.get('res_model', file.res_model), vals.get('res_id', file.res_id))
                if (old or new) and AUDIT & vals.keys():
                    raise AccessError(_('Agency provenance and approval evidence are server controlled.'))
                for source in (old, new):
                    if source and ('company_id' in vals and vals['company_id'] != source.company_id.id):
                        raise ValidationError(_('Evidence company must match its agency source.'))
                if (old or new) and (vals.get('type', file.type) != 'binary' or vals.get('url', file.url)):
                    raise ValidationError(_('Agency evidence must contain stored binary bytes.'))
        return super().write(vals)

    def unlink(self):
        self.check_access('unlink'); self.lock_for_update()
        if any(self.mapped('mg_agency_frozen')):
            raise AccessError(_('Captured agency evidence cannot be deleted.'))
        for file in self.sudo().with_context(prefetch_fields=False):
            self._mg_agency_source(file.res_model, file.res_id)
        return super().unlink()
