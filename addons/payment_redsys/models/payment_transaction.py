# Part of Odoo. See LICENSE file for full copyright and licensing details.

import base64
import json

from odoo import api, fields, models
from odoo.tools.urls import urljoin

from odoo.addons.payment import utils as payment_utils
from odoo.addons.payment.const import COUNTRY_NUMERIC_CODES
from odoo.addons.payment.logging import get_payment_logger
from odoo.addons.payment_redsys import const
from odoo.addons.payment_redsys.controllers.main import RedsysController

_logger = get_payment_logger(__name__)


class PaymentTransaction(models.Model):
    _inherit = "payment.transaction"

    @api.model_create_multi
    def create(self, vals_list):
        """Override of `payment` to set the Redsys-specific `provider_reference`."""
        transactions = super().create(vals_list)
        for tx in transactions.filtered(lambda t: t.provider_code == "redsys"):
            tx.with_context(
                # The transaction was just created; no concurrent write is possible
                payment_safe_write=True
            ).provider_reference = tx.reference
        return transactions

    def _compute_reference(self, provider_code, prefix=None, separator="-", **kwargs):
        """Override of `payment` to ensure that Redsys' requirements for references are satisfied.

        Redsys' requirements for transaction are as follows:
        - References can only be made of alphanumeric characters.
        - References must be minimum 9 characters and at most 12 characters long.

        :param str provider_code: The code of the provider handling the transaction.
        :param str prefix: The custom prefix used to compute the full reference.
        :param str separator: The custom separator used to separate the prefix from the suffix.
        :return: The unique reference for the transaction.
        :rtype: str
        """
        if provider_code != "redsys":
            return super()._compute_reference(
                provider_code, prefix=prefix, separator=separator, **kwargs
            )

        # Generate the prefix as the timestamp of the current time (10 chars).
        # This leaves just enough room for the separator and the suffix in case of collisions.
        prefix = str(int(fields.Datetime.now().timestamp()))[-10:]

        return super()._compute_reference(provider_code, prefix=prefix, separator="S", **kwargs)

    def _get_specific_rendering_values(self, processing_values):
        """Override of `payment` to return Redsys-specific rendering values.

        Note: self.ensure_one() from `_get_processing_values`.

        :param dict processing_values: The generic processing values of the transaction.
        :return: The dict of provider-specific rendering values.
        :rtype: dict
        """
        if self.provider_code != "redsys":
            return super()._get_specific_rendering_values(processing_values)

        return {
            "api_url": self.provider_id._build_request_url("/realizarPago"),
            "url_params": self._redsys_prepare_request_payload(),
        }

    def _send_payment_request(self):
        """Override of `payment` to send a payment request to Redsys."""
        if self.provider_code != "redsys":
            return super()._send_payment_request()

        payment_data = self._send_api_request(
            "POST", "/rest/trataPeticionREST", json=self._redsys_prepare_request_payload()
        )
        self._record(payment_data)

    def _redsys_prepare_request_payload(self):
        """Prepare the Redsys request payload with encoded merchant parameters and signature.

        :return: The payload to be sent to Redsys.
        :rtype: dict
        """
        merchant_parameters = self._redsys_prepare_merchant_parameters()
        encoded_merchant_parameters = base64.b64encode(
            json.dumps(merchant_parameters).encode()
        ).decode()
        signature = self.provider_id._redsys_calculate_signature(
            encoded_merchant_parameters, self.reference, self.provider_id.redsys_secret_key
        )
        return {
            "Ds_MerchantParameters": encoded_merchant_parameters,
            "Ds_Signature": signature,
            "Ds_SignatureVersion": "HMAC_SHA256_V1",
        }

    def _redsys_prepare_merchant_parameters(self):
        """Create the merchant parameters payload based on the transaction values.

        :return: The merchant parameters.
        :rtype: str
        """
        converted_amount = self.provider_id._to_minor_currency_units(self.amount, self.currency_id)
        base_url = self.provider_id.get_base_url()
        return_url = urljoin(base_url, RedsysController._return_url)
        webhook_url = urljoin(base_url, RedsysController._webhook_url)
        emv3ds_payload = {
            "billAddrCity": self.billing_partner_id.city,
            "billAddrCountry": COUNTRY_NUMERIC_CODES.get(
                self.billing_partner_id.country_id.code, ""
            ),
            "billAddrLine1": self.billing_partner_id.street,
            "billAddrPostCode": self.billing_partner_id.zip,
            "cardholderName": self.billing_partner_id.name,
            "email": self.billing_partner_id.email,
        }
        if self.billing_partner_id.state_id.code:
            emv3ds_payload["billAddrState"] = self.billing_partner_id.state_id.code
        merchant_parameters = {
            "DS_MERCHANT_AMOUNT": str(converted_amount),
            "DS_MERCHANT_CURRENCY": self.currency_id.iso_numeric,
            "DS_MERCHANT_MERCHANTCODE": self.provider_id.redsys_merchant_code,
            "DS_MERCHANT_TERMINAL": self.provider_id.redsys_merchant_terminal,
            "DS_MERCHANT_ORDER": self.reference,
            "DS_MERCHANT_MERCHANTURL": webhook_url,
            "DS_MERCHANT_TRANSACTIONTYPE": "0",  # Authorization
            "DS_MERCHANT_URLOK": return_url,
            "DS_MERCHANT_URLKO": return_url,
            "DS_MERCHANT_PAYMETHODS": const.PAYMENT_METHODS_MAPPING.get(
                self.payment_method_id.code, "C"
            ),
            'DS_MERCHANT_EMV3DS': emv3ds_payload
        }
        if self.tokenize:
            merchant_parameters.update({
                "DS_MERCHANT_COF_INI": "S",
                "DS_MERCHANT_COF_TYPE": "R",
                "DS_MERCHANT_IDENTIFIER": "REQUIRED",
            })
        elif self.token_id:
            merchant_parameters.update({
                "DS_MERCHANT_COF_TYPE": "R",
                "DS_MERCHANT_DIRECTPAYMENT": "true",
                "DS_MERCHANT_EXCEP_SCA": "MIT",
                "DS_MERCHANT_IDENTIFIER": self.token_id.provider_ref,
            })
        language_code = payment_utils.get_language_code(
            self.env.lang or "", const.LANGUAGE_CODES_MAPPING, fallback=None
        )
        if language_code:
            merchant_parameters["DS_MERCHANT_CONSUMERLANGUAGE"] = language_code
        return merchant_parameters

    @api.model
    def _extract_reference(self, provider_code, payment_data):
        """Override of `payment` to extract the reference from the payment data."""
        if provider_code != "redsys":
            return super()._extract_reference(provider_code, payment_data)
        return payment_data.get("Ds_Order")

    def _apply_updates(self, payment_data):
        """Override of `payment' to update the transaction based on the payment data."""
        if self.provider_code != "redsys":
            return super()._apply_updates(payment_data)

        # Update the payment method.
        card_brand = payment_data.get("Ds_Card_Brand")
        payment_method = self.provider_id._get_pm_from_code(
            card_brand, mapping=const.PAYMENT_METHODS_MAPPING
        )
        self.payment_method_id = payment_method or self.payment_method_id

        # Update the payment state.
        status_code = payment_data["Ds_Response"]
        if status_code in const.PAYMENT_STATUS_MAPPING["done"]:
            self._set_done()
        elif status_code in const.PAYMENT_STATUS_MAPPING["cancel"]:
            self._set_canceled()
        elif status_code in const.PAYMENT_STATUS_MAPPING["error"]:
            self._set_error(const.ERROR_CODE_MAPPING[status_code])
        else:
            _logger.warning("Received invalid payment status (%s).", status_code)
            self._set_error(self.env._("Unknown status code: %s", status_code))

    def _extract_amount_data(self, payment_data):
        """Override of `payment` to extract the amount and currency from the payment data."""
        if self.provider_code != "redsys":
            return super()._extract_amount_data(payment_data)

        amount = self.provider_id._to_major_currency_units(
            float(payment_data.get("Ds_Amount", 0)), self.currency_id
        )
        currency = (
            self
            .env["res.currency"]
            .search([("iso_numeric", "=", payment_data.get("Ds_Currency"))], limit=1)
            .name
        )
        return {"amount": amount, "currency_code": currency}

    def _extract_token_values(self, payment_data):
        """Override of `payment` to return token data based on Redsys payment data."""
        if self.provider_code != "redsys":
            return super()._extract_token_values(payment_data)

        return {
            "provider_ref": payment_data.get("Ds_Merchant_Identifier"),
            "payment_details": payment_data.get("Ds_Card_Number", "")[-4:],
        }
