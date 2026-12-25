import hashlib

from odoo import fields, models
from odoo.exceptions import ValidationError
from odoo.tools.urls import urljoin

from odoo.addons.payment_flitt import const


class PaymentProvider(models.Model):
    _inherit = "payment.provider"

    code = fields.Selection(selection_add=[("flitt", "Flitt")], ondelete={"flitt": "set default"})
    flitt_merchant_id = fields.Char(string="Flitt Merchant ID", required_if_provider="flitt", copy=False)
    flitt_payment_key = fields.Char(
        string="Flitt Payment Key",
        required_if_provider="flitt",
        copy=False,
        groups="base.group_system",
    )

    # === COMPUTE METHODS === #

    def _compute_feature_support_fields(self):
        # EXTENDS payment
        super()._compute_feature_support_fields()
        self.filtered(lambda p: p.code == "flitt").support_refund = "partial"

    def _get_supported_currencies(self):
        # EXTENDS payment
        supported_currencies = super()._get_supported_currencies()
        if self.code == "flitt":
            supported_currencies = supported_currencies.filtered(
                lambda c: c.name in const.SUPPORTED_CURRENCIES,
            )
        return supported_currencies

    # === CRUD METHODS === #

    def _get_default_payment_method_codes(self):
        # EXTENDS payment
        self.ensure_one()
        if self.code != "flitt":
            return super()._get_default_payment_method_codes()
        return const.DEFAULT_PAYMENT_METHOD_CODES

    # === REQUEST HELPERS === #

    def _build_request_url(self, endpoint, **kwargs):
        # EXTENDS payment
        if self.code != "flitt":
            return super()._build_request_url(endpoint, **kwargs)
        return urljoin("https://pay.flitt.com/api/", endpoint)

    def _parse_response_content(self, response, **kwargs):
        # EXTENDS payment
        if self.code != "flitt":
            return super()._parse_response_content(response, **kwargs)

        content = response.json()["response"]
        # Flitt returns its errors with an HTTP 200 status.
        if content.get("response_status") == "failure":
            raise ValidationError(
                self.env._("The payment provider rejected the request.\n%s", content.get("error_message")),
            )
        return content

    def _flitt_prepare_request_payload(self, data):
        """Add the merchant ID and the signature to the data, in the format expected by Flitt.

        :param dict data: The request parameters.
        :return: The signed payload.
        :rtype: dict
        """
        data = {**data, "merchant_id": self.flitt_merchant_id}
        return {"request": {**data, "signature": self._flitt_calculate_signature(data)}}

    def _flitt_calculate_signature(self, data):
        """Compute the signature of the data sent to or received from Flitt.

        See https://docs.flitt.com/api/building-signature/.

        :param dict data: The data to sign.
        :return: The calculated signature.
        :rtype: str
        """
        excluded_keys = {"signature", "response_signature_string"}
        values = [
            str(value)
            for key, value in sorted(data.items())
            if key not in excluded_keys and value not in {None, ""}  # Zeros must be signed.
        ]
        return hashlib.sha1("|".join([self.flitt_payment_key, *values]).encode()).hexdigest()
