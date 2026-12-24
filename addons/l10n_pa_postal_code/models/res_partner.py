# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, models

from odoo.addons.l10n_pa_postal_code.tools.postal_code import decode_postal_code, is_in_panama


class ResPartner(models.Model):
    _inherit = 'res.partner'

    @api.model
    def _l10n_pa_locate_postal_code(self, code):
        """Resolve a Panamanian postal code to its corregimiento, poblado and barrio.

        :return: ``(corregimiento, poblado, barrio, warning)``, the records being
            empty when the code does not fall within one, and ``warning`` an
            onchange warning when the code cannot be resolved to a corregimiento.
        """
        Corregimiento = self.env['l10n_pa.res.city.corregimiento']
        Poblado = self.env['l10n_pa.res.city.corregimiento.poblado']
        Barrio = self.env['l10n_pa.res.city.corregimiento.poblado.barrio']
        decoded = decode_postal_code(code)
        if not decoded or not is_in_panama(decoded.lat, decoded.lng):
            return Corregimiento, Poblado, Barrio, {
                'title': self.env._("Invalid postal code"),
                'message': self.env._("“%(code)s” is not a postal code of Panama.", code=code),
            }
        corregimiento = Corregimiento._l10n_pa_find_by_point(decoded.lat, decoded.lng)
        if not corregimiento:
            return Corregimiento, Poblado, Barrio, {
                'title': self.env._("Corregimiento not found"),
                'message': self.env._("The postal code %(code)s does not fall within any corregimiento.", code=code),
            }
        poblado = Poblado._l10n_pa_find_by_point(decoded.lat, decoded.lng, [('corregimiento_id', '=', corregimiento.id)])
        barrio = poblado and Barrio._l10n_pa_find_by_point(decoded.lat, decoded.lng, [('poblado_id', '=', poblado.id)])
        return corregimiento, poblado, barrio or Barrio, None

    @api.onchange('zip')
    def _onchange_l10n_pa_zip(self):
        if self.country_code != 'PA' or not self.zip:
            return None
        corregimiento, poblado, barrio, warning = self._l10n_pa_locate_postal_code(self.zip)
        if warning:
            return {'warning': warning}
        self.city_id = corregimiento.city_id
        self.l10n_pa_corregimiento = corregimiento
        self.l10n_pa_poblado = poblado
        self.l10n_pa_barrio = barrio
        return None
