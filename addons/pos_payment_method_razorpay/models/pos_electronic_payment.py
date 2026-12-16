import logging
from uuid import uuid4

from odoo import fields, models
from odoo.exceptions import UserError, ValidationError

from .razorpay_pos_request import RazorpayPosRequest

_logger = logging.getLogger(__name__)


class PosElectronicPayment(models.Model):
    _inherit = "pos.electronic.payment"

    razorpay_tid = fields.Char(string="Razorpay Device Serial No", help="Device Serial No \n ex: 7000012300")
    razorpay_allowed_payment_modes = fields.Selection(selection=[("all", "All"), ("card", "Card"), ("upi", "UPI"), ("bharatqr", "BHARATQR")], default="all", help="Choose allow payment mode: \n All/Card/UPI or QR")
    razorpay_username = fields.Char(string="Razorpay Username", help="Username(Device Login) \n ex: 1234500121")
    razorpay_api_key = fields.Char(string="Razorpay API Key", help="Used when connecting to Razorpay: https://razorpay.com/docs/payments/dashboard/account-settings/api-keys/", groups="pos_payment_method.group_payment_method_admin")
    razorpay_test_mode = fields.Boolean(string="Razorpay Test Mode", default=False, help="Turn it on when in Test Mode")

    def _get_terminal_provider_selection(self):
        return super()._get_terminal_provider_selection() + [("razorpay", "Razorpay")]

    def _razorpay_get_details_from_transaction(self, response: dict):
        return {
            "transaction_id": response.get("txnId"),
            "payment_method_authcode": response.get("authCode"),
            "card_no": response.get("cardLastFourDigit"),
            "payment_ref_no": response.get("externalRefNumber"),
            "payment_method_payment_mode": response.get("paymentMode"),
            "card_type": response.get("paymentCardType"),
            "card_brand": response.get("paymentCardBrand"),
            "cardholder_name": response.get("nameOnCard", "").replace("/", ""),
            "payment_method_issuer_bank": response.get("acquirerCode"),
        }

    def _razorpay_get_refund_details(self, amount: float, original_transaction_id: str):
        razorpay = RazorpayPosRequest(self)
        body = {
            **razorpay._razorpay_get_request_parameters(),
            "origP2pRequestId": original_transaction_id,
        }
        status_response = razorpay._call_razorpay(endpoint="status", payload=body)
        if not status_response.get("success") or status_response.get("errorCode"):
            raise ValidationError(self.env._("Razorpay refund failed, original payment not found."))

        settlement_status = status_response.get("settlementStatus")
        payment_status = status_response.get("status")
        transaction_id = status_response.get("txnId")
        if settlement_status == "SETTLED" and payment_status == "AUTHORIZED":
            return "refund", transaction_id
        if settlement_status == "PENDING" and payment_status == "AUTHORIZED":
            if amount < status_response.get("amount", amount):
                raise ValidationError(self.env._("A partial refund is not allowed because the transaction has not yet been settled."))
            return "void", transaction_id
        if settlement_status == "SETTLED" and payment_status == "VOIDED":
            raise ValidationError(self.env._("Related transaction has already been voided. Please try using another payment method."))
        if settlement_status == "SETTLED" and payment_status == "AUTHORIZED_REFUNDED":
            raise ValidationError(self.env._("Related transaction has already been refunded. Please try using another payment method."))
        raise ValidationError(self.env._("Unknown payment status %(status)s (%(settled)s). Please try using another payment method.", status=payment_status, settled=settlement_status))

    def _start_payment(self, amount: float, currency, extra_args: dict):
        if self.payment_provider != "razorpay":
            return super()._start_payment(amount, currency, extra_args)
        if currency.name != "INR":
            raise UserError(self.env._("Razorpay terminals are only valid for INR currency."))

        razorpay = RazorpayPosRequest(self)
        body = {
            **razorpay._razorpay_get_payment_request_body(payment_mode=True),
            "amount": amount,
            "externalRefNumber": extra_args.get("payment_uuid") or str(uuid4()),
        }
        response = razorpay._call_razorpay(endpoint="pay", payload=body)

        if response.get("success") and not response.get("errorCode"):
            return {"transaction_id": response["p2pRequestId"]}

        default_error_msg = self.env._("Razorpay payment failed for an unknown reason.")
        error = response.get("errorMessage") or default_error_msg
        return {"error": str(error)}

    def _start_reversal(self, amount: float, currency, original_transaction_id: str, extra_args: dict):
        if self.payment_provider != "razorpay":
            return super()._start_reversal(amount, currency, original_transaction_id, extra_args)

        refund_type, transaction_id = self._razorpay_get_refund_details(amount, original_transaction_id)

        razorpay = RazorpayPosRequest(self)
        request_body = razorpay._razorpay_get_request_parameters()
        if refund_type == "refund":
            request_body.update({
                "amount": amount,
                "originalTransactionId": transaction_id,
                "externalRefNumber": extra_args.get("payment_uuid") or str(uuid4()),
            })
        else:
            request_body.update({
                "txnId": transaction_id,
            })
        endpoint = "unified/refund" if refund_type == "refund" else "void"
        response = razorpay._call_razorpay(endpoint=endpoint, payload=request_body)

        if response.get("success") and not response.get("errorCode"):
            return {
                "status": "paid",
                **self._razorpay_get_details_from_transaction(response),
            }

        default_error_msg = self.env._("Razorpay refund failed for an unknown reason.")
        error = response.get("errorMessage") or default_error_msg
        return {"error": str(error)}

    def _cancel_transaction(self, transaction_id: str):
        if self.payment_provider != "razorpay":
            return super()._cancel_transaction(transaction_id)

        razorpay = RazorpayPosRequest(self)
        body = {
            **razorpay._razorpay_get_payment_request_body(payment_mode=False),
            "origP2pRequestId": transaction_id,
        }
        response = razorpay._call_razorpay(endpoint="cancel", payload=body)

        if response.get("success") and not response.get("errorCode"):
            return {}

        default_error_msg = self.env._("Razorpay cancellation failed for an unknown reason.")
        errorMessage = response.get("errorMessage") or default_error_msg
        return {"error": str(errorMessage)}

    def _get_transaction_status(self, transaction_id: str):
        if self.payment_provider != "razorpay":
            return super()._get_transaction_status(transaction_id)

        razorpay = RazorpayPosRequest(self)
        body = {
            **razorpay._razorpay_get_request_parameters(),
            "origP2pRequestId": transaction_id,
        }
        response = razorpay._call_razorpay(endpoint="status", payload=body)

        if response.get("success") and not response.get("errorCode"):
            payment_status = response.get("status")
            payment_message_code = response.get("messageCode")
            if payment_status == "AUTHORIZED" and payment_message_code == "P2P_DEVICE_TXN_DONE":
                return {
                    "status": "paid",
                    **self._razorpay_get_details_from_transaction(response),
                }
            if payment_status in ["VOIDED", "AUTHORIZED_REFUNDED"] and payment_message_code == "P2P_DEVICE_TXN_DONE":
                return {
                    "status": "paid",
                }
            if payment_status == "FAILED" or payment_message_code == "P2P_DEVICE_CANCELED":
                return {"status": "failed", "error": str(response.get("message", self.env._("Razorpay transaction has failed.")))}
            if payment_message_code in ["P2P_DEVICE_RECEIVED", "P2P_DEVICE_SENT", "P2P_STATUS_QUEUED"]:
                return {"status": "pending"}

        default_error_msg = self.env._("Failed to fetch Razorpay payment status.")
        error = response.get("errorMessage") or default_error_msg
        return {"error": str(error)}
