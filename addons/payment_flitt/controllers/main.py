import pprint

from odoo import http
from odoo.exceptions import ValidationError
from odoo.http import request

from odoo.addons.payment import utils as payment_utils
from odoo.addons.payment.logging import get_payment_logger
from odoo.addons.payment_flitt import const

_logger = get_payment_logger(__name__)


class FlittController(http.Controller):
    # The session is not saved because the session cookie is missing from cross-site POST requests.
    @http.route(
        const.PAYMENT_RETURN_ROUTE,
        type="http",
        auth="public",
        methods=["GET", "POST"],
        csrf=False,
        save_session=False,
    )
    def flitt_return_from_checkout(self, **data):
        _logger.info("Handling redirection from Flitt with data:\n%s", pprint.pformat(data))
        tx_sudo = request.env["payment.transaction"].sudo()._search_by_reference("flitt", data)
        if tx_sudo:
            # The redirection data come from the browser, so the status is fetched from Flitt.
            payload = tx_sudo.provider_id._flitt_prepare_request_payload({"order_id": tx_sudo.reference})
            try:
                payment_data = tx_sudo._send_api_request("POST", "status/order_id", json=payload)
            except ValidationError:
                _logger.error("Unable to fetch the payment data of transaction %s.", tx_sudo.reference)
            else:
                tx_sudo._record(payment_data)
        return request.redirect("/payment/status")

    @http.route(const.WEBHOOK_ROUTE, type="http", auth="public", methods=["POST"], csrf=False)
    def flitt_webhook(self):
        data = request.get_json_data()
        _logger.info("Notification received from Flitt with data:\n%s", pprint.pformat(data))
        tx_sudo = request.env["payment.transaction"].sudo()._search_by_reference("flitt", data)
        if tx_sudo:
            expected_signature = tx_sudo.provider_id._flitt_calculate_signature(data)
            payment_utils.verify_signature(data.get("signature"), expected_signature)
            tx_sudo._record(data)
        return request.make_json_response("")
