from odoo import models


class ResCompany(models.Model):
    _inherit = "res.company"

    def _l10n_pt_stock_action_check_hash_integrity(self):
        return self.env.ref('l10n_pt_stock.action_l10n_pt_stock_report_hash_integrity').report_action(self.id)
