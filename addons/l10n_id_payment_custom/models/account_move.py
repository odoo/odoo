# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import models


class AccountMove(models.Model):
    _inherit = 'account.move'

    def _generate_qr_code(self, silent_errors=False):
        # EXTENDS l10n_id: avoid a second payment, by using the QR code of the transaction being paid
        if self.env.context.get('is_online_qr') and (tx_sudo := self.get_portal_last_transaction()):
            if tx_sudo._l10n_id_is_registering_qris_payment():
                return None
            if tx_sudo._l10n_id_is_awaiting_qris_payment():
                return tx_sudo._get_custom_qr_code()
        return super()._generate_qr_code(silent_errors)
