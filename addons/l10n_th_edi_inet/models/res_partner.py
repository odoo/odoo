# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, fields, models


class ResPartner(models.Model):
    _inherit = 'res.partner'

    l10n_th_subdistrict_id = fields.Many2one(
        comodel_name='l10n_th.subdistrict',
        string="Sub-district",
        domain="[('state_id', '=?', state_id)]",
    )

    @api.onchange('l10n_th_subdistrict_id')
    def _onchange_l10n_th_subdistrict_id(self):
        if self.l10n_th_subdistrict_id:
            self.state_id = self.l10n_th_subdistrict_id.state_id
