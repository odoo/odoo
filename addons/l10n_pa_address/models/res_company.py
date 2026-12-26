# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import fields, models


class ResCompany(models.Model):
    _inherit = 'res.company'

    l10n_pa_poblado = fields.Many2one(related='partner_id.l10n_pa_poblado', readonly=False)
    l10n_pa_barrio = fields.Many2one(related='partner_id.l10n_pa_barrio', readonly=False)
