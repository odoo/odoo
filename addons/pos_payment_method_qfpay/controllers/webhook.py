import hashlib
import json
import logging

from odoo.http import Controller, request, route
from odoo.tools import consteq

_logger = logging.getLogger(__name__)


class QfPayNotificationController(Controller):
    @route("/qfpay/notify", type="http", auth="public", methods=["POST"], csrf=False, save_session=False)
    def qfpay_notify(self, **kwargs):
        """
        Endpoint to receive QFPay asynchronous payment/refund notifications.
        Verifies signature and returns "SUCCESS" if valid.
        """
        raw_body = request.httprequest.get_data()
        data = json.loads(raw_body.decode('utf-8'))

        _logger.info("Received QFPay notification: %s", data)

        # Retrieve the payment method to verify the signature
        # Be careful, at this point we have not yet verified the signature
        trade_no = data.get("orig_out_trade_no", data.get("out_trade_no"))
        try:
            electronic_payment_id = trade_no.split("--")[-1]
        except ValueError:
            _logger.warning("QFpay invalid out_trade_no format")
            return None
        qfpay_pm_sudo = request.env["pos.electronic.payment"].sudo().browse(int(electronic_payment_id))
        if not qfpay_pm_sudo.exists() or not qfpay_pm_sudo.qfpay_notification_key:
            _logger.warning("QFPay payment method does not have a notification key set")
            return None

        sign_str = raw_body + qfpay_pm_sudo.qfpay_notification_key.encode()
        computed_sign = hashlib.md5(sign_str).hexdigest().upper()

        if not consteq(computed_sign, request.httprequest.headers.get("X-QF-SIGN", "")):
            _logger.warning("QFPay notification signature mismatch")
            return None

        # We have verified the signature we can trust the data
        if data["status"] == "1":
            result = {
                "status": "paid",
                "payment_ref_no": data["chnlsn"],
                "final_transaction_id": data["syssn"],
            }
        else:
            result = {
                "status": "failed",
                "error": self.env._("QFPay payment failed. Please try again or use a different payment method."),
            }

        transaction_id = f"{data["orig_syssn"]}/refund" if data["notify_type"] == "refund" else trade_no
        qfpay_pm_sudo._notify(transaction_id, result)

        return "SUCCESS"
