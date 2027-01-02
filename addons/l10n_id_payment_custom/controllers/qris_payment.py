# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import http
from odoo.http import request

from odoo.addons.payment import utils as payment_utils


class L10nIdQrisPaymentController(http.Controller):

    @http.route('/l10n_id_payment_custom/qris/status/<int:tx_id>', type='jsonrpc', auth='public', replica=True)
    def l10n_id_qris_transaction_status(self, tx_id, access_token=None):
        """ Tell whether the page displaying the QR code, which polls this route, must be reloaded. """
        if not payment_utils.check_access_token(access_token, tx_id, scope='l10n_id_qris_status'):
            return False
        tx_sudo = request.env['payment.transaction'].sudo().browse(tx_id).exists()
        if tx_sudo.state == 'pending':
            return tx_sudo._l10n_id_must_refresh_qr_code()
        # Reloading the page before the end of the post-processing could make the latter fail
        return tx_sudo.is_post_processed
