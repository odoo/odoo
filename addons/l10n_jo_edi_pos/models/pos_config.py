# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import models


class PosConfig(models.Model):
    _inherit = 'pos.config'

    def _is_payment_edit_locked(self):
        # The refund would reach JoFotara without the mandatory return reason
        return self.company_id.l10n_jo_edi_pos_enabled or super()._is_payment_edit_locked()
