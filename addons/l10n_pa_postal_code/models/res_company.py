# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, models


class ResCompany(models.Model):
    _inherit = 'res.company'

    @api.onchange('zip')
    def _onchange_l10n_pa_zip(self):
        if self.country_code != 'PA' or not self.zip:
            return None
        corregimiento, poblado, barrio, warning = self.env['res.partner']._l10n_pa_locate_postal_code(self.zip)
        if warning:
            return {'warning': warning}
        self.city = corregimiento.city_id.name
        self.state_id = corregimiento.city_id.state_id
        self.l10n_pa_corregimiento = corregimiento
        self.l10n_pa_poblado = poblado
        self.l10n_pa_barrio = barrio
        return None
