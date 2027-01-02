"""Typed scenario assumptions; all revision authority is enforced on the model."""
from math import isfinite

from odoo import api, fields, models, _
from odoo.exceptions import ValidationError


class VoyageEstimateRevision(models.TransientModel):
    _name = 'mg.voyage.estimate.revision'
    _description = 'Create a Commercial Voyage Forecast or Scenario'

    estimate_id = fields.Many2one('mg.voyage.estimate', required=True, ondelete='cascade')
    revision_kind = fields.Selection([('forecast', 'Revised Forecast'), ('scenario', 'Scenario')],
        required=True, default='scenario')
    estimate_date = fields.Date(required=True, default=fields.Date.context_today)
    reason = fields.Text(required=True)
    fuel_price_factor = fields.Float(required=True, default=1.0)
    duration_factor = fields.Float(required=True, default=1.0)
    distance_factor = fields.Float(required=True, default=1.0)
    cargo_factor = fields.Float(required=True, default=1.0)
    freight_factor = fields.Float(required=True, default=1.0)

    @api.constrains('fuel_price_factor', 'duration_factor', 'distance_factor', 'cargo_factor', 'freight_factor')
    def _check_factors(self):
        if any(not isfinite(wizard[name]) or wizard[name] <= 0 for wizard in self
               for name in ('fuel_price_factor', 'duration_factor', 'distance_factor', 'cargo_factor', 'freight_factor')):
            raise ValidationError(_('Every scenario factor must be finite and positive.'))

    def action_create(self):
        self.ensure_one()
        self.check_access('read')
        self._check_factors()
        revised = self.estimate_id._create_revision(self.revision_kind, self.estimate_date, self.reason,
            self.fuel_price_factor, self.duration_factor, self.distance_factor, self.cargo_factor, self.freight_factor)
        return {'type': 'ir.actions.act_window', 'name': revised.display_name,
            'res_model': 'mg.voyage.estimate', 'res_id': revised.id, 'view_mode': 'form',
            'views': [(False, 'form')], 'target': 'current'}
