from odoo import api, fields, models, _


class Vessel(models.Model):
    _inherit = 'mg.vessel'
    mg_estimate_count = fields.Integer(compute='_compute_mg_estimate_count')

    @api.depends_context('uid', 'company')
    def _compute_mg_estimate_count(self):
        source = self.env['mg.voyage.estimate']
        for vessel in self:
            vessel.mg_estimate_count = source.search_count([('vessel_id', '=', vessel.id)]) if source.has_access('read') else 0

    def action_mg_voyage_estimates(self):
        self.ensure_one()
        self.check_access('read')
        self.env['mg.voyage.estimate'].check_access('read')
        return {'type': 'ir.actions.act_window', 'name': _('Vessel Commercial Studies'),
            'res_model': 'mg.voyage.estimate', 'view_mode': 'list,form',
            'views': [(False, 'list'), (False, 'form')],
            'domain': [('vessel_id', '=', self.id)]}
