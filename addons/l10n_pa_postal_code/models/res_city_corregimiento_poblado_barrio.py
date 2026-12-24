# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import models


class L10n_PaResCityCorregimientoPobladoBarrio(models.Model):
    _name = 'l10n_pa.res.city.corregimiento.poblado.barrio'
    _inherit = ['l10n_pa.res.city.corregimiento.poblado.barrio', 'l10n_pa.boundary.mixin']
