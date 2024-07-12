from odoo import models


class AccountPayment(models.Model):
    _inherit = 'account.payment'

    def _l10n_pt_pays_invoice_receipt(self):
        # A PoS session's payment is linked to no invoice: the session says whether it needs a receipt.
        return super()._l10n_pt_pays_invoice_receipt() or bool(
            self.pos_session_id and self.l10n_pt_receipted_by_invoice
        )
