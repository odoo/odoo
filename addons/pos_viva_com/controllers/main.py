import logging
import urllib.parse

from odoo import http
from odoo.http import request

_logger = logging.getLogger(__name__)


class PosVivaComController(http.Controller):
    @http.route('/pos_viva_com/<int:config_id>/abort/<string:order_uuid>', type='http', auth='public', methods=['GET'])
    def viva_abort_callback(self, config_id, order_uuid, **kwargs):
        result = kwargs.get('status')
        _logger.info('received abort callback from Viva.com with result %s', result)

        pos_order = request.env['pos.order'].sudo().search([
            ('uuid', '=', order_uuid),
            ('config_id', '=', config_id),
        ], limit=1)
        if not pos_order:
            return "Order not found"

        dynamicLink = self._create_dynamic_link(f"/pos/ui/{config_id}/payment/{order_uuid}")
        return request.redirect(dynamicLink, local=False)

    @http.route('/pos_viva_com/<int:config_id>/order/<string:order_uuid>/payment/<string:payment_uuid>', type='http', auth='public', methods=['GET'])
    def viva_payment_callback(self, config_id, order_uuid, payment_uuid, **kwargs):
        result = kwargs.get('status')
        transaction_id = kwargs.get('transactionId')

        _logger.info('received payment callback from Viva.com with result %s', result)

        pos_payment = request.env['pos.payment'].sudo().search([
            ('uuid', '=', payment_uuid),
        ], limit=1)
        if not pos_payment:
            _logger.warning("Payment with UUID '%s' not found, ignoring Viva.com callback", payment_uuid)
            return None

        if pos_payment.payment_status != "waitingCard":
            _logger.warning("Unexpected payment line status '%s', ignoring Viva.com callback", pos_payment.payment_status)
            return None

        electronic_payment = pos_payment.payment_method_id.electronic_payment_id
        if not electronic_payment or electronic_payment.payment_provider != "viva_com":
            _logger.warning("No Viva.com payment method on payment line, ignoring Viva.com callback")
            return None

        if result == "success":
            pos_payment.write({
                "transaction_id": f"app2app/{transaction_id}",
            })
        else:
            pos_payment.write({
                "payment_status": "retry",
            })

        dynamic_link = self._create_dynamic_link(f"/pos/ui/{config_id}/payment/{order_uuid}")
        return request.redirect(dynamic_link, local=False)

    # Create a redirect link which should open the Odoo mobile app if it is installed
    def _create_dynamic_link(self, redirect_path):
        base_url = request.env['ir.config_parameter'].sudo().get_str('web.base.url')
        original_link = f"{base_url}{redirect_path}"
        redirect_base = "https://redirect-url.email/"
        url_params = urllib.parse.urlencode({
            'link': original_link,
        })
        return f"{redirect_base}?{url_params}"
