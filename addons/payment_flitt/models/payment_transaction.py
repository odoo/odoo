from odoo import api, models
from odoo.exceptions import ValidationError
from odoo.tools.urls import urljoin

from odoo.addons.payment import utils as payment_utils
from odoo.addons.payment.logging import get_payment_logger
from odoo.addons.payment_flitt import const

_logger = get_payment_logger(__name__)


class PaymentTransaction(models.Model):
    _inherit = "payment.transaction"

    # === BUSINESS METHODS - PRE-PROCESSING === #

    def _get_specific_rendering_values(self, processing_values):
        # EXTENDS payment
        if self.provider_code != "flitt":
            return super()._get_specific_rendering_values(processing_values)

        payload = self.provider_id._flitt_prepare_request_payload(self._flitt_prepare_order_data())
        try:
            order_data = self._send_api_request("POST", "checkout/url", json=payload)
        except ValidationError as error:
            self._set_error(str(error))
            return {}

        self.provider_reference = order_data["payment_id"]
        checkout_url = order_data["checkout_url"]
        return {
            "api_url": checkout_url,
            "http_method": "get",
            "url_params": payment_utils.extract_url_params(checkout_url),
        }

    def _flitt_prepare_order_data(self):
        base_url = self.provider_id.get_base_url()
        return {
            "order_id": self.reference,
            "order_desc": self.reference,
            "amount": self.provider_id._to_minor_currency_units(self.amount, self.currency_id),
            "currency": self.currency_id.name,
            "payment_systems": "card",  # Hide the bank and installment payments, which are not supported.
            "response_url": urljoin(base_url, const.PAYMENT_RETURN_ROUTE),
            "server_callback_url": urljoin(base_url, const.WEBHOOK_ROUTE),
            "delayed": "N",  # Return the customer to Odoo after a declined attempt.
            "lang": (self.partner_lang or "")[:2],
            "sender_email": self.partner_email or "",
        }

    def _send_refund_request(self):
        # EXTENDS payment
        if self.provider_code != "flitt":
            super()._send_refund_request()
            return

        payload = self.provider_id._flitt_prepare_request_payload({
            "order_id": self.source_transaction_id.reference,
            # Refund transactions have a negative amount.
            "amount": self.provider_id._to_minor_currency_units(-self.amount, self.currency_id),
            "currency": self.currency_id.name,
            # Without it, Flitt refunds the customer twice if the request is replayed.
            "reverse_id": payment_utils.generate_idempotency_key(self),
        })
        refund_data = self._send_api_request("POST", "reverse/order_id", json=payload)
        self._record(refund_data)

    # === BUSINESS METHODS - PROCESSING === #

    @api.model
    def _extract_reference(self, provider_code, payment_data):
        # EXTENDS payment
        if provider_code != "flitt":
            return super()._extract_reference(provider_code, payment_data)
        return payment_data.get("order_id")

    def _apply_updates(self, payment_data):
        # EXTENDS payment
        if self.provider_code != "flitt":
            super()._apply_updates(payment_data)
            return

        if self.operation == "refund":
            self.provider_reference = payment_data.get("transaction_id")
            status = payment_data.get("reverse_status")
        else:
            status = payment_data.get("order_status")

        card_type = payment_data.get("card_type") or ""
        payment_method = self.provider_id._get_pm_from_code(
            card_type.lower(),
            mapping=const.PAYMENT_METHODS_MAPPING,
        )
        self.payment_method_id = payment_method or self.payment_method_id

        if status in const.PAYMENT_STATUS_MAPPING["pending"]:
            self._set_pending()
        elif status in const.PAYMENT_STATUS_MAPPING["done"]:
            self._set_done()
        elif status in const.PAYMENT_STATUS_MAPPING["cancel"]:
            self._set_canceled()
        elif status in const.PAYMENT_STATUS_MAPPING["error"]:
            self._set_error(
                self.env._("Reason: %s", payment_data.get("response_description") or status),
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
        if self.provider_code != "flitt":
            return super()._extract_amount_data(payment_data)

        if self.operation == "refund":
            minor_amount = payment_data.get("reversal_amount")
            currency_code = self.currency_id.name  # Flitt's refund response has no currency.
        else:
            minor_amount = payment_data.get("amount")
            currency_code = payment_data.get("currency")
        amount = self.provider_id._to_major_currency_units(float(minor_amount or 0), self.currency_id)
        return {"amount": amount, "currency_code": currency_code}
