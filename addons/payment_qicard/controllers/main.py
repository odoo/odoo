import base64
import pprint

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding
from werkzeug.exceptions import Forbidden, ServiceUnavailable

from odoo import http
from odoo.exceptions import ValidationError
from odoo.http import request

from odoo.addons.payment.logging import get_payment_logger
from odoo.addons.payment_qicard import const

_logger = get_payment_logger(__name__)


class QiCardController(http.Controller):
    @http.route(const.PAYMENT_RETURN_ROUTE, type="http", auth="public", methods=["GET"])
    def qicard_return_from_payment(self, **data):
        _logger.info("Handling redirection from QiCard with data:\n%s", pprint.pformat(data))
        tx_sudo = request.env["payment.transaction"].sudo().search([
            ("reference", "=", data.get("tx_ref")),
            ("provider_code", "=", "qicard"),
        ])
        if tx_sudo:
            try:
                self._fetch_and_record(tx_sudo)
            except ValidationError:
                _logger.error("Unable to fetch the payment data of transaction %s.", tx_sudo.reference)
        return request.redirect("/payment/status")

    @http.route(const.WEBHOOK_ROUTE, type="http", auth="public", methods=["POST"], csrf=False)
    def qicard_webhook(self):
        data = request.get_json_data()
        _logger.info("Notification received from QiCard with data:\n%s", pprint.pformat(data))

        tx_sudo = request.env["payment.transaction"].sudo()._search_by_reference("qicard", data)
        if tx_sudo:
            public_key = tx_sudo.provider_id.qicard_webhook_public_key
            if public_key:
                self._verify_signature(data, public_key)
                tx_sudo._record(data)
            else:
                # Without a key the notification can't be trusted, so ask QiCard for the status.
                try:
                    self._fetch_and_record(tx_sudo)
                except ValidationError as error:
                    raise ServiceUnavailable from error  # Any non-200 makes QiCard retry later.
        return request.make_json_response("")

    @staticmethod
    def _fetch_and_record(tx_sudo):
        payment_data = tx_sudo._send_api_request("GET", f"payment/{tx_sudo.provider_reference}/status")
        tx_sudo._record(payment_data)

    @staticmethod
    def _verify_signature(data, public_key):
        received_signature = request.httprequest.headers.get("X-Signature")
        if not received_signature:
            _logger.warning("Received payment data with missing signature.")
            raise Forbidden

        amount = data.get("amount")
        if isinstance(amount, float) and amount.is_integer():
            amount = int(amount)  # QiCard signs JavaScript's rendering, which drops a trailing ".0".
        signed_fields = (
            data.get("paymentId"),
            amount and f"{amount}.000",
            data.get("currency"),
            data.get("creationDate"),
            data.get("status"),
        )
        signed_data = "|".join(field or "-" for field in signed_fields)
        try:
            serialization.load_pem_public_key(public_key.encode()).verify(
                base64.b64decode(received_signature),
                signed_data.encode(),
                padding.PKCS1v15(),
                hashes.SHA256(),
            )
        except (InvalidSignature, ValueError):
            _logger.warning("Received payment data with invalid signature.")
            raise Forbidden from None
