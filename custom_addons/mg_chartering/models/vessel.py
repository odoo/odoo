from odoo import api, fields, models, _


class Vessel(models.Model):
    _inherit = 'mg.vessel'
    mg_fixture_count = fields.Integer(compute='_compute_mg_fixture_count')

    @api.depends_context('uid', 'company')
    def _compute_mg_fixture_count(self):
        source = self.env['mg.charter.fixture']
        for vessel in self:
            vessel.mg_fixture_count = source.search_count([('vessel_ids', 'in', vessel.ids)]) if source.has_access('read') else 0

    def action_mg_charter_fixtures(self):
        self.ensure_one()
        self.check_access('read')
        self.env['mg.charter.fixture'].check_access('read')
        return {'type': 'ir.actions.act_window', 'name': _('Vessel Fixtures'),
            'res_model': 'mg.charter.fixture', 'view_mode': 'list,form',
            'views': [(False, 'list'), (False, 'form')],
            'domain': [('vessel_ids', 'in', self.ids)]}
