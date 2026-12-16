# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import models

from odoo.addons.payment_loyalty import const


class AccountMove(models.Model):
    _inherit = "account.move"

    def _compute_authorized_transaction_ids(self):
        """Override of `account_payment` to not ask to capture the loyalty card holds.

        The confirmation of the orders that the holds pay captures them.
        """
        super()._compute_authorized_transaction_ids()
        for invoice in self:
            invoice.authorized_transaction_ids = invoice.authorized_transaction_ids.filtered(
                lambda tx: tx.provider_code not in const.PROVIDER_CODES
            )
