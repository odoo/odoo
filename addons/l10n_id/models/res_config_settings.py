# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import fields, models
from odoo.tools import SQL
from odoo.tools.sql import column_exists, create_column


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    module_l10n_id_pajakio = fields.Boolean("Install Pajak.io Integration")

    def set_values(self):
        super().set_values()
        # Once installed, the module only knows about the opt-in per company: fill its column
        # before the install, the company the user was on is unknown afterwards. The column may
        # be left over from an attempt that did not install the module, so reset every company.
        if self.module_l10n_id_pajakio and "l10n_id_pajakio_enabled" not in self.env["res.company"]._fields:
            if not column_exists(self.env.cr, "res_company", "l10n_id_pajakio_enabled"):
                create_column(self.env.cr, "res_company", "l10n_id_pajakio_enabled", "bool")
            self.env.cr.execute(SQL(
                "UPDATE res_company SET l10n_id_pajakio_enabled = (id = %s)",
                self.company_id.id,
            ))
