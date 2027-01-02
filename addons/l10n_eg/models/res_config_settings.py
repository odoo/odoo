from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    l10n_eg_dual_language_invoice = fields.Boolean(related='company_id.l10n_eg_dual_language_invoice', readonly=False)

    def set_values(self):
        super().set_values()
        if self.l10n_eg_dual_language_invoice:
            self.env['res.lang']._activate_and_install_lang('ar_001')
