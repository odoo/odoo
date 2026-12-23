# Part of Odoo. See LICENSE file for full copyright and licensing details.

import pprint

from odoo import http
from odoo.http import request
from odoo.tools import str2bool

from odoo.addons.payment import utils as payment_utils
from odoo.addons.payment.logging import get_payment_logger

_logger = get_payment_logger(__name__)


class XenditController(http.Controller):
    _webhook_url = "/payment/xendit/webhook"
    _return_url = "/payment/xendit/return"

    @http.route(_webhook_url, type="http", methods=["POST"], auth="public", csrf=False)
    def xendit_webhook(self):
        """Process the payment data sent by Xendit to the webhook.

        :return: The 'accepted' string to acknowledge the notification.
        """
        data = request.get_json_data()
        _logger.info("Notification received from Xendit with data:\n%s", pprint.pformat(data))

        # Real webhooks are wrapped in an envelope; unwrap before processing.
        event = None
        if "event" in data and "data" in data:
            event = data["event"]
            data = data["data"]

        tx_sudo = self.env["payment.transaction"].sudo()._search_by_reference("xendit", data)
        if tx_sudo:
            received_token = request.httprequest.headers.get("x-callback-token")
            expected_token = tx_sudo.provider_id.xendit_webhook_token
            payment_utils.verify_signature(received_token, expected_token)
            if event == "payment_token.activation":
                # Recorded in its envelope to be told apart from payment data upon processing.
                tx_sudo._record({"event": event, "data": data})
            else:
                tx_sudo._record(data)

        return request.make_json_response(["accepted"], status=200)

    @http.route(_return_url, type="http", methods=["GET"], auth="public")
    def xendit_return(self, tx_ref=None, success=False, access_token=None, **_data):
        """Set the transaction to pending upon a successful return from Xendit, until the webhook
        notification confirms its status."""
        if access_token and str2bool(success, default=False):
            tx_sudo = (
                self
                .env["payment.transaction"]
                .sudo()
                .search(
                    [
                        ("provider_code", "=", "xendit"),
                        ("reference", "=", tx_ref),
                        ("state", "=", "draft"),
                    ],
                    limit=1,
                )
            )
            if tx_sudo and payment_utils.check_access_token(
                access_token, tx_sudo.id, tx_sudo.amount, scope="payment_xendit-return"
            ):
                tx_sudo._record({"status": "PENDING"})
        return request.redirect("/payment/status")
