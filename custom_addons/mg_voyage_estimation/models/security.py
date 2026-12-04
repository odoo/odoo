"""Estimates, revisions and approval snapshots retain their complete fixture scope."""
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError
from odoo.fields import Domain


class Users(models.Model):
    _inherit = 'res.users'

    def _mg_charter_scope_domain(self, scope):
        if scope not in ('estimate', 'child', 'wizard', 'estimate_request', 'estimate_decision'):
            return super()._mg_charter_scope_domain(scope)
        self.ensure_one()
        if (not self.has_group('mg_maritime_security.group_vessel_restricted')
                or self.has_group('mg_maritime_security.group_fleet_wide')):
            return Domain.TRUE
        estimate = (Domain('vessel_id', 'in', self.mg_allowed_vessel_ids.ids)
            & Domain('fixture_id', 'any!', super()._mg_charter_scope_domain('fixture')))
        request = (Domain('mg_voyage_estimate_id', '=', False)
            | Domain('mg_voyage_estimate_id', 'any!', estimate))
        if scope == 'estimate': return estimate
        if scope in ('child', 'wizard'): return Domain('estimate_id', 'any!', estimate)
        if scope == 'estimate_request': return request
        return Domain('request_id', 'any!', request)


class ApprovalRequest(models.Model):
    _inherit = 'mg.approval.request'
    mg_voyage_estimate_id = fields.Many2one('mg.voyage.estimate', readonly=True,
        copy=False, check_company=True, ondelete='restrict', index=True)

    @api.model
    def _capture(self, source, values):
        return super()._capture(source, dict(values,
            mg_voyage_estimate_id=source.id if source._name == 'mg.voyage.estimate' else False))

    @api.constrains('source_model', 'source_id', 'mg_voyage_estimate_id')
    def _check_estimate_source(self):
        for request in self:
            if ((request.source_model == 'mg.voyage.estimate' and request.mg_voyage_estimate_id.id != request.source_id)
                    or (request.source_model != 'mg.voyage.estimate' and request.mg_voyage_estimate_id)):
                raise ValidationError(_('Estimate approval history must bind to its actual study source.'))


class Revision(models.TransientModel):
    _inherit = 'mg.voyage.estimate.revision'
    company_id = fields.Many2one(related='estimate_id.company_id', store=True, readonly=True)

    @api.model_create_multi
    def create(self, vals_list):
        for values in vals_list:
            record_id = values.get('estimate_id', self.env.context.get('default_estimate_id'))
            if record_id: self.env['mg.voyage.estimate'].browse(record_id).check_access('write')
        return super().create(vals_list)

    def write(self, values):
        if values.get('estimate_id'):
            self.env['mg.voyage.estimate'].browse(values['estimate_id']).check_access('write')
        return super().write(values)
