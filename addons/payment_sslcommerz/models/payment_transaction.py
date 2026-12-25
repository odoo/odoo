# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, models
from odoo.exceptions import ValidationError
from odoo.tools import urls

from odoo.addons.payment import utils as payment_utils
from odoo.addons.payment.logging import get_payment_logger
from odoo.addons.payment_sslcommerz import const

_logger = get_payment_logger(__name__, const.SENSITIVE_KEYS)


class PaymentTransaction(models.Model):
    _inherit = "payment.transaction"

    @api.model
    def _compute_reference(self, provider_code, prefix=None, separator="-", **kwargs):
        """Override of `payment` to ensure that SSLCOMMERZ's requirements for references are
        satisfied.

        SSLCOMMERZ's requirements for transaction are as follows:
        - References must be unique at provider level for a given store.
          This is satisfied by singularizing the prefix with the current datetime. If two
          transactions are created simultaneously, `_compute_reference` ensures the uniqueness of
          references by suffixing a sequence number.
        - References must be at most 30 characters long.

        :param str provider_code: The code of the provider handling the transaction.
        :param str prefix: The custom prefix used to compute the full reference.
        :param str separator: The custom separator used to separate the prefix from the suffix.
        :return: The unique reference for the transaction.
        :rtype: str
        """
        if provider_code != "sslcommerz":
            return super()._compute_reference(
                provider_code, prefix=prefix, separator=separator, **kwargs
            )

        if not prefix:
            # If no prefix is provided, it could mean that a module has passed a kwarg intended
            # for the `_compute_reference_prefix` method, as it is only called if the prefix is
            # empty. We call it manually here because singularizing the prefix would generate a
            # default value if it was empty, hence preventing the method from ever being called
            # and the transaction from receiving a reference named after the related document.
            prefix = self.sudo()._compute_reference_prefix(separator, **kwargs) or None
        prefix = payment_utils.singularize_reference_prefix(
            prefix=prefix, separator=separator, max_length=30
        )

        return super()._compute_reference(
            provider_code, prefix=prefix, separator=separator, **kwargs
        )

    def _get_specific_rendering_values(self, processing_values):
        """Override of `payment` to return SSLCOMMERZ-specific rendering values.

        Note: `self.ensure_one()` from :meth:`_get_processing_values`

        :param dict processing_values: The generic processing values of the transaction.
        :return: The provider-specific processing values.
        :rtype: dict
        """
        if self.provider_code != "sslcommerz":
            return super()._get_specific_rendering_values(processing_values)

        payload = self._sslcommerz_prepare_session_payload()
        try:
            session_data = self._send_api_request("POST", "/gwprocess/v4/api.php", data=payload)
        except ValidationError as error:
            self._set_error(str(error))
            return {}

        api_url = session_data["GatewayPageURL"]
        return {
            "api_url": api_url,
            "http_method": "get",
            "url_params": payment_utils.extract_url_params(api_url),
        }

    def _sslcommerz_prepare_session_payload(self):
        """Create the payload for the hosted checkout session request.

        :return: The request payload
        :rtype: dict
        """
        self.ensure_one()
        base_url = self.provider_id.get_base_url()
        return_url = urls.urljoin(base_url, const.PAYMENT_RETURN_ROUTE)
        pm_code = self.payment_method_code
        return {
            "store_id": self.provider_id.sslcommerz_store_id,
            "store_passwd": self.provider_id.sslcommerz_store_password,
            "total_amount": self.amount,
            "currency": self.currency_id.name,
            "tran_id": self.reference,
            "success_url": return_url,
            "fail_url": return_url,
            "cancel_url": return_url,
            "ipn_url": urls.urljoin(base_url, const.IPN_ROUTE),
            "cus_name": (self.partner_name or "")[:50],
            "cus_email": self.partner_email or "",
            "cus_add1": (self.partner_address or "")[:50],
            "cus_city": (self.partner_city or "")[:50],
            "cus_postcode": (self.partner_zip or "")[:30],
            "cus_country": (self.partner_country_id.name or "")[:50],
            "cus_phone": (self.partner_phone or "")[:20],
            "shipping_method": "NO",
            "product_name": "Odoo Product",
            "product_category": "general",
            "product_profile": "non-physical-goods",
            "multi_card_name": const.PAYMENT_METHODS_MAPPING.get(pm_code, pm_code),
        }

    @api.model
    def _extract_reference(self, provider_code, payment_data):
        """Override of `payment` to extract the reference from the payment data."""
        if provider_code != "sslcommerz":
            return super()._extract_reference(provider_code, payment_data)

        return payment_data["tran_id"]

    def _extract_amount_data(self, payment_data):
        """Override of `payment` to extract the amount and currency from the payment data."""
        if self.provider_code != "sslcommerz":
            return super()._extract_amount_data(payment_data)

        return {
            "amount": float(payment_data["currency_amount"]),
            "currency_code": payment_data["currency_type"],
        }

    def _apply_updates(self, payment_data):
        """Override of `payment` to update the transaction based on the payment data."""
        if self.provider_code != "sslcommerz":
            return super()._apply_updates(payment_data)

        self.provider_reference = payment_data.get("bank_tran_id")
        card_brand = (payment_data.get("card_brand") or "").lower()
        payment_method = self.provider_id._get_pm_from_code(
            card_brand, mapping=const.PAYMENT_METHODS_RESPONSE_MAPPING
        )
        self.payment_method_id = payment_method or self.payment_method_id
        status = payment_data["status"]
        if status in const.PAYMENT_STATUS_MAPPING["done"]:
            self._set_done()
        elif status in const.PAYMENT_STATUS_MAPPING["cancel"]:
            self._set_canceled()
        elif status in const.PAYMENT_STATUS_MAPPING["error"]:
            self._set_error(self.env._("The payment failed with status: %s", status))
        else:
            _logger.warning(
                "Received data with invalid payment status (%s) for transaction %s.",
                status,
                self.reference,
            )
            self._set_error(self.env._("Unknown payment status: %s", status))
