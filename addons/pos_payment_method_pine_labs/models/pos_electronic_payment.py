import logging
from uuid import uuid4

from odoo import fields, models
from odoo.exceptions import UserError

from .pine_labs_pos_request import call_pine_labs

_logger = logging.getLogger(__name__)


class PosElectronicPayment(models.Model):
    _inherit = "pos.electronic.payment"

    pine_labs_merchant = fields.Char(string="Pine Labs Merchant ID", help="A merchant id issued directly to the merchant by Pine Labs.", copy=False)
    pine_labs_store = fields.Char(string="Pine Labs Store ID", help="A store id issued directly to the merchant by Pine Labs.", copy=False)
    pine_labs_client = fields.Char(string="Pine Labs Client ID", help="A client id issued directly to the merchant by Pine Labs.", copy=False)
    pine_labs_security_token = fields.Char(string="Pine Labs Security Token", help="A security token issued directly to the merchant by Pine Labs.", groups="pos_payment_method.group_payment_method_admin")
    pine_labs_allowed_payment_mode = fields.Selection(
        selection=[("all", "All"), ("card", "Card"), ("upi", "UPI")],
        string="Pine Labs Allowed Payment Modes",
        help="Accepted payment modes by Pine Labs for transactions.")
    pine_labs_test_mode = fields.Boolean(string="Pine Labs Test Mode", help="Test Pine Labs transaction process.")

    def _get_terminal_provider_selection(self):
        return super()._get_terminal_provider_selection() + [("pine_labs", "Pine Labs")]

    def _start_payment(self, amount: float, currency, extra_args: dict):
        if self.payment_provider != "pine_labs":
            return super()._start_payment(amount, currency, extra_args)

        if currency.name != "INR":
            raise UserError(self.env._("Pine Labs terminals are only valid for INR currency."))

        amount_units = self._convert_amount_to_units(amount, currency)
        body = {
            "Amount": amount_units,
            "TransactionNumber": extra_args.get("payment_uuid") or str(uuid4()),
            "SequenceNumber": 1,
        }
        response = call_pine_labs(payment_method=self, endpoint="UploadBilledTransaction", payload=body)
        if response.get("ResponseCode") == 0 and response.get("ResponseMessage") == "APPROVED":
            return {
                "transaction_id": f"{response["PlutusTransactionReferenceID"]}/{amount_units}",
            }

        default_error = self.env._("Pine Labs payment failed for an unknown reason.")
        error = response.get("ResponseMessage") or response.get("errorMessage") or default_error
        return {"error": error}

    def _cancel_transaction(self, transaction_id: str):
        if self.payment_provider != "pine_labs":
            return super()._cancel_transaction(transaction_id)

        ref_id, amount = transaction_id.split("/")
        body = {
            "Amount": amount,
            "PlutusTransactionReferenceID": ref_id,
            "TakeToHomeScreen": True,
            "ConfirmationRequired": True,
        }
        response = call_pine_labs(payment_method=self, endpoint="CancelTransactionForced", payload=body)
        if response.get("ResponseCode") == 0 and response.get("ResponseMessage") == "APPROVED":
            return {}

        default_error = self.env._("Pine Labs cancellation failed for an unknown reason.")
        error = response.get("ResponseMessage") or response.get("errorMessage") or default_error
        return {"error": error}

    def _get_transaction_status(self, transaction_id: str):
        if self.payment_provider != "pine_labs":
            return super()._get_transaction_status(transaction_id)

        ref_id = transaction_id.split("/", maxsplit=1)[0]
        body = {"PlutusTransactionReferenceID": ref_id}
        response = call_pine_labs(payment_method=self, endpoint="GetCloudBasedTxnStatus", payload=body)
        response_code = response.get("ResponseCode")

        if response_code == 0:
            transaction_data = {d["Tag"]: d["Value"] for d in response["TransactionData"]}
            return {
                "status": "paid",
                "final_transaction_id": ref_id,
                "payment_method_issuer_bank": transaction_data.get("Acquirer Name"),
                "payment_method_authcode": transaction_data.get("ApprovalCode"),
                "cardholder_name": transaction_data.get("Card Holder Name"),
                "card_no": transaction_data.get("Card Number", "")[-4:],
                "card_brand": transaction_data.get("Card Type"),
                "payment_method_payment_mode": transaction_data.get("PaymentMode"),
            }

        if response_code == 1001:
            return {"status": "pending"}

        if response_code:
            return {
                "status": "failed",
                "error": response.get("ResponseMessage"),
            }

        default_error = self.env._("Pine Labs status request failed for an unknown reason.")
        error = response.get("errorMessage") or default_error
        return {"error": error}
