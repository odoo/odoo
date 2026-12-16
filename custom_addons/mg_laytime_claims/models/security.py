"""Global original-source scope; calculated statements accept no unsigned uploads."""
from odoo import api, models, _
from odoo.exceptions import AccessError, UserError
from odoo.fields import Domain

SOURCE = 'mg.laytime.case'
PROTECTED = {SOURCE, 'mg.laytime.operation', 'mg.laytime.calendar.window',
    'mg.laytime.exception', 'mg.laytime.result', 'mg.maritime.claim',
    'mg.maritime.claim.agreement', 'mg.maritime.claim.event', 'mg.maritime.claim.review'}


class Voyage(models.Model):
    _inherit = 'mg.voyage'

    def write(self, vals):
        if {'fixture_id', 'vessel_id', 'company_id'} & vals.keys():
            self.check_access('write'); self.lock_for_update()
            changed = self.filtered(lambda record: any(name in vals and vals[name] != record[name].id
                for name in ('fixture_id', 'vessel_id', 'company_id')))
            # Existence-only historical dependency metadata; no inaccessible
            # statement terms or identities are returned to the caller.
            if changed and self.env[SOURCE].sudo().with_context(active_test=False, prefetch_fields=False).search_count([
                    ('voyage_id', 'in', changed.ids)], limit=1):
                raise UserError(_('Preserve the commercial source and vessel of a voyage with contractual laytime history.'))
        return super().write(vals)


class PortCall(models.Model):
    _inherit = 'mg.voyage.port.call'

    def write(self, vals):
        if {'port_id', 'voyage_id', 'company_id'} & vals.keys():
            self.check_access('write')
            # Match first-operation creation: voyage integrity row before port
            # row, so source rebinding cannot invert the lock order.
            self.voyage_id._mg_touch_operations()
            self.lock_for_update()
            changed = self.filtered(lambda record: any(name in vals and vals[name] != record[name].id
                for name in ('port_id', 'voyage_id', 'company_id')))
            if changed and self.env['mg.laytime.operation'].sudo().with_context(prefetch_fields=False).search_count([
                    ('port_call_id', 'in', changed.ids)], limit=1):
                raise UserError(_('Preserve port and voyage identities referenced by contractual laytime history.'))
        return super().write(vals)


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


CLAIM = 'mg.maritime.claim'


class ClaimUsers(models.Model):
    _inherit = 'res.users'

    def _mg_claim_domain(self, scope, company_ids=None):
        self.ensure_one()
        companies = company_ids or self.company_ids.ids
        def visible(name):
            model = self.env[name].with_user(self.id).with_context(active_test=False, allowed_company_ids=companies)
            return model._search(Domain.TRUE).subselect() if model.has_access('read') else []
        if scope == 'source':
            result = Domain('voyage_id', 'in', visible('mg.voyage')) & (
                Domain('laytime_case_id', '=', False) | Domain('laytime_case_id', 'in', visible(SOURCE)))
            if self._mg_cargo_restricted():
                result &= ~Domain('captured_vessel_ids', 'any!', Domain('active', 'in', [True, False]) & Domain('id', 'not in', self.mg_allowed_vessel_ids.ids))
            return result
        if scope == 'child':
            return Domain('claim_id', 'in', visible(CLAIM))
        if scope == 'finance':
            return Domain('claim_id', 'in', visible(CLAIM)) & Domain('invoice_id', 'in', visible('account.move'))
        if scope in ('request', 'decision'):
            domain = Domain('source_model', 'not in', [CLAIM, 'mg.maritime.claim.agreement']) | (
                Domain('source_model', '=', CLAIM) & Domain('source_id', 'in', visible(CLAIM))) | (
                Domain('source_model', '=', 'mg.maritime.claim.agreement') & Domain('source_id', 'in', visible('mg.maritime.claim.agreement')))
            return domain if scope == 'request' else Domain('request_id', 'any!', domain)
        if scope == 'audit':
            return Domain('res_model', 'not in', [CLAIM, 'mg.maritime.claim.agreement']) | (
                Domain('res_model', '=', CLAIM) & Domain('res_id', 'in', visible(CLAIM))) | (
                Domain('res_model', '=', 'mg.maritime.claim.agreement') & Domain('res_id', 'in', visible('mg.maritime.claim.agreement')))
        raise ValueError('Unknown claim scope')


class ClaimVoyage(models.Model):
    _inherit = 'mg.voyage'

    def write(self, vals):
        if {'fixture_id', 'vessel_id', 'company_id'} & vals.keys():
            self.check_access('write')
            self.lock_for_update()
            changed = self.filtered(lambda rec: any(k in vals and vals[k] != rec[k].id
                for k in ('fixture_id', 'vessel_id', 'company_id')))
            if changed and self.env[CLAIM].sudo().with_context(active_test=False, prefetch_fields=False).search_count([
                    ('voyage_id', 'in', changed.ids)], limit=1):
                raise UserError(_('Preserve voyage identities with commercial claim history.'))
        return super().write(vals)
