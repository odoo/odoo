# Part of Odoo. See LICENSE file for full copyright and licensing details.

import hashlib

from odoo import fields, models
from odoo.exceptions import ValidationError
from odoo.tools import urls

from odoo.addons.payment_sslcommerz import const


class PaymentProvider(models.Model):
    _inherit = "payment.provider"

    code = fields.Selection(
        selection_add=[("sslcommerz", "SSLCOMMERZ")], ondelete={"sslcommerz": "set default"}
    )
    sslcommerz_store_id = fields.Char(
        string="SSLCOMMERZ Store ID", required_if_provider="sslcommerz", copy=False
    )
    sslcommerz_store_password = fields.Char(
        string="SSLCOMMERZ Store Password",
        required_if_provider="sslcommerz",
        copy=False,
        groups="base.group_system",
    )

    # === COMPUTE METHODS === #

    def _get_supported_currencies(self):
        """Override of `payment` to return the supported currencies."""
        supported_currencies = super()._get_supported_currencies()
        if self.code == "sslcommerz":
            supported_currencies = supported_currencies.filtered(
                lambda c: c.name in const.SUPPORTED_CURRENCIES
            )
        return supported_currencies

    # === CRUD METHODS === #

    def _get_default_payment_method_codes(self):
        """Override of `payment` to return the default payment method codes."""
        self.ensure_one()
        if self.code != "sslcommerz":
            return super()._get_default_payment_method_codes()
        return const.DEFAULT_PAYMENT_METHOD_CODES

    # === BUSINESS METHODS === #

    def _sslcommerz_calculate_signature(self, payment_data):
        """Calculate the signature of the payment data sent by SSLCOMMERZ.

        The signed fields are listed in `verify_key`. They are signed together with the MD5 hash of
        the store password, sorted by key and joined in query format.

        :param dict payment_data: The payment data sent by SSLCOMMERZ.
        :return: The calculated signature, or None if the reference or the status is not signed.
        :rtype: str | None
        """
        self.ensure_one()

        # The sender chooses the signed fields, and their values are joined without escaping, so a
        # signed field can be moved into the value of another one. Requiring the reference and the
        # status to be signed prevents replacing them with unsigned values.
        signed_keys = payment_data.get("verify_key", "").split(",")
        if not {"tran_id", "status"}.issubset(signed_keys):
            return None

        signed_data = {key: payment_data.get(key, "") for key in signed_keys}
        signed_data["store_passwd"] = hashlib.md5(
            self.sslcommerz_store_password.encode()
        ).hexdigest()
        signing_string = "&".join(f"{key}={value}" for key, value in sorted(signed_data.items()))
        return hashlib.md5(signing_string.encode()).hexdigest()

    # === REQUEST HELPERS === #

    def _build_request_url(self, endpoint, **kwargs):
        """Override of `payment` to build the request URL."""
        if self.code != "sslcommerz":
            return super()._build_request_url(endpoint, **kwargs)

        if self.is_live:
            api_url = const.PAYMENT_API_LIVE_URL
        else:
            api_url = const.PAYMENT_API_TEST_URL
        return urls.urljoin(api_url, endpoint)

    def _parse_response_content(self, response, **kwargs):
        """Override of `payment` to parse the response content."""
        if self.code != "sslcommerz":
            return super()._parse_response_content(response, **kwargs)

        response_content = response.json()

        if response_content.get("status") == "FAILED":
            raise ValidationError(response_content.get("failedreason"))

        return response_content
