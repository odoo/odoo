# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    module_l10n_kr_edi_barobill = fields.Boolean(string="Korean e-Invoicing (Barobill)")

    def action_l10n_kr_activate_edi_barobill(self):
        module = self.env['ir.module.module']._get('l10n_kr_edi_barobill').sudo(False)
        if module:
            self._install_modules(module)
        return {'type': 'ir.actions.client', 'tag': 'reload'}
