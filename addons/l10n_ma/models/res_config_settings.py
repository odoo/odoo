# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    l10n_ma_vat_withholding = fields.Boolean(related='company_id.l10n_ma_vat_withholding', readonly=False)
    # The certificate of the company sets the VAT its customers withhold.
    l10n_ma_tax_certificate_date = fields.Date(related='company_id.partner_id.l10n_ma_tax_certificate_date', readonly=False)
    l10n_ma_tax_certificate = fields.Binary(related='company_id.partner_id.l10n_ma_tax_certificate', readonly=False, compute_sudo=False)
    l10n_ma_tax_certificate_filename = fields.Char(related='company_id.partner_id.l10n_ma_tax_certificate_filename', readonly=False)
