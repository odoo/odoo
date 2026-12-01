# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import models


class PosConfig(models.Model):
    _inherit = 'pos.config'

    def _is_payment_edit_locked(self):
        # The refund and the replacement order would be linked to the consolidated MyInvois document of the original order
        return self.company_id.country_id.code == 'MY' or super()._is_payment_edit_locked()
