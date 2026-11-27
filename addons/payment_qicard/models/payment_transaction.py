from uuid import uuid4

from werkzeug import urls

from odoo import api, models
from odoo.exceptions import ValidationError
from odoo.tools import float_round
from odoo.tools.urls import urljoin

from odoo.addons.payment import utils as payment_utils
from odoo.addons.payment.logging import get_payment_logger
from odoo.addons.payment_qicard import const

_logger = get_payment_logger(__name__)


class PaymentTransaction(models.Model):
    _inherit = "payment.transaction"

    # === BUSINESS METHODS - PRE-PROCESSING === #

    def _get_specific_rendering_values(self, processing_values):
        # EXTENDS payment
        if self.provider_code != "qicard":
            return super()._get_specific_rendering_values(processing_values)

        payload = self._qicard_prepare_payment_request_payload()
        try:
            payment_data = self._send_api_request("POST", "payment", json=payload)
        except ValidationError as error:
            self._set_error(str(error))
            return {}

        # The request id is random, so the payment id is the only link back to the transaction.
        self.provider_reference = payment_data["paymentId"]
        api_url = payment_data["formUrl"]
        return {
            "api_url": api_url,
            "http_method": "get",
            "url_params": payment_utils.extract_url_params(api_url),
        }

    def _qicard_prepare_payment_request_payload(self):
        base_url = self.provider_id.get_base_url()
        return_url_params = urls.url_encode({"tx_ref": self.reference})
        return_url = f"{urljoin(base_url, const.PAYMENT_RETURN_ROUTE)}?{return_url_params}"
        payload = {
            "requestId": str(uuid4()),  # QiCard requires a new UUID for every request.
            "amount": self._qicard_get_rounded_amount(),
            "currency": self.currency_id.name,
            "locale": self.partner_lang or "en_US",
            "finishPaymentUrl": return_url,
            "notificationUrl": urljoin(base_url, const.WEBHOOK_ROUTE),
        }
        if self.token_id:
            payload["paymentData"] = {
                "paymentType": "PAYMENT_TOKEN",
                "paymentToken": self.token_id.provider_ref,
            }
            if self.operation == "offline":
                payload["recurrent"] = True
        elif self.tokenize:
            payload["needPaymentToken"] = True
            payload["tokenType"] = "AUTH"  # The only type that can be charged without the customer.
            if self.operation == "validation":
                payload["nonPaymentOperation"] = True
                del payload["amount"]  # QiCard refuses an amount on a non-payment operation.
        return payload

    def _qicard_get_rounded_amount(self):
        decimal_places = const.CURRENCY_DECIMALS.get(self.currency_id.name, self.currency_id.decimal_places)
        return float_round(self.amount, precision_digits=decimal_places, rounding_method="DOWN")

    def _send_payment_request(self):
        # EXTENDS payment
        if self.provider_code != "qicard":
            super()._send_payment_request()
            return

        payload = self._qicard_prepare_payment_request_payload()
        payment_data = self._send_api_request("POST", "payment", json=payload)
        self._record(payment_data)

    def _send_refund_request(self):
        # EXTENDS payment
        if self.provider_code != "qicard":
            super()._send_refund_request()
            return

        payment_data = self._send_api_request(
            "POST",
            f"payment/{self.source_transaction_id.provider_reference}/refund",
            json={
                "requestId": str(uuid4()),
                "amount": -self._qicard_get_rounded_amount(),  # Refund transactions have a negative amount.
            },
        )
        self._record(payment_data)

    # === BUSINESS METHODS - PROCESSING === #

    @api.model
    def _search_by_reference(self, provider_code, payment_data):
        # EXTENDS payment
        if provider_code != "qicard":
            return super()._search_by_reference(provider_code, payment_data)

        payment_id = payment_data.get("paymentId")
        if not payment_id:
            _logger.warning("Received data with missing payment id.")
            return self

        tx = self.search([("provider_reference", "=", payment_id), ("provider_code", "=", "qicard")])
        if not tx:
            _logger.warning("No transaction found matching payment id %s.", payment_id)
        return tx

    def _apply_updates(self, payment_data):
        # EXTENDS payment
        if self.provider_code != "qicard":
            super()._apply_updates(payment_data)
            return

        if self.operation == "refund":
            self.provider_reference = payment_data.get("refundId")
        else:
            self.provider_reference = payment_data.get("paymentId")

        details = payment_data.get("details") or {}
        payment_system = details.get("paymentSystem") or ""
        payment_method = self.provider_id._get_pm_from_code(
            payment_system.lower(),
            mapping=const.PAYMENT_METHODS_MAPPING,
        )
        self.payment_method_id = payment_method or self.payment_method_id

        status = payment_data.get("status")
        if payment_data.get("canceled"):
            self._set_canceled()
        elif status in const.PAYMENT_STATUS_MAPPING["pending"]:
            self._set_pending()
        elif status in const.PAYMENT_STATUS_MAPPING["done"]:
            self._set_done()
        elif status in const.PAYMENT_STATUS_MAPPING["cancel"]:
            self._set_canceled()
        elif status in const.PAYMENT_STATUS_MAPPING["error"]:
            self._set_error(
                self.env._(
                    "An error occurred during the processing of your payment (status %s)."
                    " Please try again.",
                    status,
                ),
            )
        else:
            _logger.warning(
                "Received data with invalid payment status (%s) for transaction %s.",
                status,
                self.reference,
            )
            self._set_error(self.env._("Unknown payment status: %s", status))

    def _extract_amount_data(self, payment_data):
        # EXTENDS payment
        if self.provider_code != "qicard":
            return super()._extract_amount_data(payment_data)
        currency_code = payment_data.get("currency")
        return {
            "amount": payment_data.get("amount"),
            "currency_code": currency_code,
            "precision_digits": const.CURRENCY_DECIMALS.get(currency_code),
        }

    def _extract_token_values(self, payment_data):
        # EXTENDS payment
        if self.provider_code != "qicard":
            return super()._extract_token_values(payment_data)

        token_data = payment_data.get("paymentToken") or {}
        # Odoo charges saved tokens without the customer too, which only AUTH tokens allow.
        if token_data.get("type") != "AUTH" or not token_data.get("token"):
            _logger.warning(
                "No AUTH token received for transaction %s (got %s); the card is not saved.",
                self.reference,
                token_data.get("type"),
            )
            return {}

        token_values = {"provider_ref": token_data["token"]}
        if masked_pan := (payment_data.get("details") or {}).get("maskedPan"):
            token_values["payment_details"] = masked_pan[-4:]
        return token_values
