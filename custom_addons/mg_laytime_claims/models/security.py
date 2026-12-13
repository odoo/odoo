"""Global original-source scope; calculated statements accept no unsigned uploads."""
from odoo import api, models, _
from odoo.exceptions import AccessError
from odoo.fields import Domain

SOURCE = 'mg.laytime.case'
PROTECTED = {SOURCE, 'mg.laytime.operation', 'mg.laytime.calendar.window',
    'mg.laytime.exception', 'mg.laytime.result'}


class Users(models.Model):
    _inherit = 'res.users'

    def _mg_laytime_domain(self, scope, company_ids=None):
        self.ensure_one()
        companies = company_ids or self.company_ids.ids
        def visible(model_name):
            model = self.env[model_name].with_user(self.id).with_context(active_test=False, allowed_company_ids=companies)
            return model._search(Domain.TRUE).subselect() if model.has_access('read') else []
        if scope == 'source':
            domain = Domain('voyage_id', 'in', visible('mg.voyage')) & Domain('fixture_id', 'in', visible('mg.charter.fixture'))
            if self._mg_cargo_restricted():
                domain &= ~Domain('captured_vessel_ids', 'any!', Domain('active', 'in', [True, False]) & Domain('id', 'not in', self.mg_allowed_vessel_ids.ids))
            return domain
        if scope == 'child':
            return Domain('case_id', 'in', visible(SOURCE))
        if scope in ('request', 'decision'):
            domain = Domain('source_model', '!=', SOURCE) | (Domain('source_model', '=', SOURCE) & Domain('source_id', 'in', visible(SOURCE)))
            return domain if scope == 'request' else Domain('request_id', 'any!', domain)
        if scope == 'audit':
            return Domain('res_model', '!=', SOURCE) | (Domain('res_model', '=', SOURCE) & Domain('res_id', 'in', visible(SOURCE)))
        raise ValueError('Unknown laytime scope')


class Attachment(models.Model):
    _inherit = 'ir.attachment'

    @api.model
    def _mg_maritime_models(self):
        return super()._mg_maritime_models() | PROTECTED

    @api.model_create_multi
    def create(self, vals_list):
        if any(values.get('res_model', self.env.context.get('default_res_model')) in PROTECTED for values in vals_list):
            raise AccessError(_('Reference immutable filed port facts; uploads are not contractual calculation evidence.'))
        return super().create(vals_list)

    def write(self, vals):
        if vals.get('res_model') in PROTECTED:
            raise AccessError(_('Do not rebind uploads to immutable contractual calculations.'))
        return super().write(vals)
