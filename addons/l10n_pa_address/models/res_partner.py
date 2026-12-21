# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, fields, models


class ResPartner(models.Model):
    _inherit = 'res.partner'

    l10n_pa_poblado = fields.Many2one(
        comodel_name='l10n_pa.res.city.corregimiento.poblado',
        string='Poblado',
        ui_domain="[('corregimiento_id', '=?', l10n_pa_corregimiento)]",
        help='Poblados are the populated places of a corregimiento.',
    )
    l10n_pa_barrio = fields.Many2one(
        comodel_name='l10n_pa.res.city.corregimiento.poblado.barrio',
        string='Barrio',
        ui_domain="[('poblado_id', '=?', l10n_pa_poblado)]",
        help='Barrios are the neighborhoods of a poblado.',
    )

    @api.onchange('l10n_pa_corregimiento')
    def _onchange_l10n_pa_corregimiento(self):
        super()._onchange_l10n_pa_corregimiento()
        if self.l10n_pa_poblado and self.l10n_pa_poblado.corregimiento_id != self.l10n_pa_corregimiento:
            self.l10n_pa_poblado = False

    @api.onchange('l10n_pa_poblado')
    def _onchange_l10n_pa_poblado(self):
        if self.l10n_pa_poblado:
            self.l10n_pa_corregimiento = self.l10n_pa_poblado.corregimiento_id
        if self.l10n_pa_barrio and self.l10n_pa_barrio.poblado_id != self.l10n_pa_poblado:
            self.l10n_pa_barrio = False

    @api.onchange('l10n_pa_barrio')
    def _onchange_l10n_pa_barrio(self):
        if self.l10n_pa_barrio:
            self.l10n_pa_poblado = self.l10n_pa_barrio.poblado_id
