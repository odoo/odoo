# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    l10n_ma_vat_withholding = fields.Boolean(related='company_id.l10n_ma_vat_withholding', readonly=False)
