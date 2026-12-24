# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import models


class L10n_PaResCityCorregimientoPoblado(models.Model):
    _name = 'l10n_pa.res.city.corregimiento.poblado'
    _inherit = ['l10n_pa.res.city.corregimiento.poblado', 'l10n_pa.boundary.mixin']
