# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import models


class PosConfig(models.Model):
    _inherit = 'pos.config'

    def _has_fiscal_registration(self):
        return self.company_id.l10n_jo_edi_pos_enabled or super()._has_fiscal_registration()
