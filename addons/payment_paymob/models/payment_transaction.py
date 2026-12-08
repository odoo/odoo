# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, models
from odoo.exceptions import ValidationError
from odoo.tools import urls

from odoo.addons.payment import utils as payment_utils
from odoo.addons.payment.logging import get_payment_logger
from odoo.addons.payment_paymob import const
from odoo.addons.payment_paymob.controllers.main import PaymobController

_logger = get_payment_logger(__name__)


class PaymentTransaction(models.Model):
    _inherit = "payment.transaction"

    @api.model
    def _compute_reference(self, provider_code, prefix=None, separator="-", **kwargs):
        """Override of `payment` to ensure that Paymob references are unique.

        :param str provider_code: The code of the provider handling the transaction.
        :param str prefix: The custom prefix used to compute the full reference.
        :param str separator: The custom separator used to separate the prefix from the suffix.
        :return: The unique reference for the transaction.
        :rtype: str
        """
        if provider_code == "paymob":
            if not prefix:
                # If no prefix is provided, it could mean that a module has passed a kwarg intended
                # for the `_compute_reference_prefix` method, as it is only called if the prefix is
                # empty. We call it manually here because singularizing the prefix would generate a
                # default value if it was empty, hence preventing the method from ever being called
                # and the transaction from receiving a reference named after the related document.
                prefix = self.sudo()._compute_reference_prefix(separator, **kwargs) or None
            prefix = payment_utils.singularize_reference_prefix(prefix=prefix, separator=separator)

        return super()._compute_reference(
            provider_code, prefix=prefix, separator=separator, **kwargs
        )

    def _get_specific_rendering_values(self, processing_values):
        """Override of `payment` to return Paymob-specific rendering values.

        Note: self.ensure_one() from `_get_processing_values`

        :param dict processing_values: The generic and specific processing values of the
                                       transaction.
        :return: The dict of provider-specific rendering values.
        :rtype: dict
        """
        if self.provider_code != "paymob":
            return super()._get_specific_rendering_values(processing_values)

        payload = self._paymob_prepare_payment_request_payload()
        try:
            payment_data = self._send_api_request(
                "POST", "/v1/intention/", json=payload, is_client_request=True
            )
        except ValidationError as error:
            self._set_error(str(error))
            return {}

        self.provider_reference = payment_data["intention_order_id"]
        paymob_client_secret = payment_data.get("client_secret")

        paymob_url = self.provider_id._paymob_get_api_url()
        api_url = f"{paymob_url}/unifiedcheckout/"
        url_params = {
            "publicKey": self.provider_id.paymob_public_key,
            "clientSecret": paymob_client_secret,
        }
        return {"api_url": api_url, "http_method": "get", "url_params": url_params}

    def _paymob_prepare_payment_request_payload(self):
        """Create the payload for the payment request based on the transaction values.

        :return: The request payload.
        :rtype: dict
        """
        partner_first_name, partner_last_name = payment_utils.split_partner_name(self.partner_name)
        payment_method_codes = [self.payment_method_code]

        # If the user selects the Oman Net Payment Method to pay, Integration ID for both Card and
        # Oman Net Integrations should be passed in the Intention API. The transaction will fail if
        # you only pass Oman Net Integration ID.
        if self.payment_method_code == "omannet":
            payment_method_codes.append("card")

        # Suffix to all payment methods with the environment.
        environment = "live" if self.provider_id.is_live else "test"
        payment_method_codes = [
            f"{code.replace('_', '')}{environment}" for code in payment_method_codes
        ]

        base_url = self.get_base_url()
        redirect_url = urls.urljoin(base_url, PaymobController._return_url)
        webhook_url = urls.urljoin(base_url, PaymobController._webhook_url)

        return {
            "special_reference": self.reference,
            "amount": payment_utils.to_minor_currency_units(self.amount, self.currency_id),
            "currency": self.currency_id.name,
            "payment_methods": payment_method_codes,
            "notification_url": webhook_url,
            "redirection_url": redirect_url,
            "billing_data": {
                "first_name": partner_first_name or partner_last_name or "",
                "last_name": partner_last_name or "",
                "email": self.partner_email or "",
                "street": self.partner_address or "",
                "state": self.partner_state_id.name or "",
                "phone_number": (self.partner_phone or "").replace(" ", ""),
                "country": self.partner_country_id.code or "",
            },
            **self._paymob_prepare_items_payload(),
        }

    def _paymob_prepare_items_payload(self):
        """Prepare the items of the intention request payload.

        :return: The Paymob-formatted items payload.
        :rtype: dict
        """
        line_items = self._get_line_items().values()
        if any(line_item["total"] < 0 for line_item in line_items) or any(
            not line_item["name"] for line_item in line_items
        ):
            return {}

        items = []
        total_amount = 0
        for line_item in line_items:
            line_amount = payment_utils.to_minor_currency_units(
                line_item["total"], self.currency_id
            )
            quantity = line_item["quantity"]
            unit_amount = round(line_amount / quantity) if quantity else 0
            if quantity < 1 or quantity != int(quantity) or unit_amount * quantity != line_amount:
                # Force the quantity to 1, priced at the line total, for non-whole quantities
                # or when the rounded unit amount does not add up to the total.
                quantity, unit_amount = 1, line_amount
            total_amount += line_amount
            item = {
                "name": line_item["name"][:50],
                "amount": unit_amount,
                "quantity": int(quantity),
            }
            if description := line_item["description"]:
                item["description"] = description[:255]
            items.append(item)

        amount = payment_utils.to_minor_currency_units(self.amount, self.currency_id)
        if not items or total_amount != amount:  # Partial payment or rounding mismatch.
            return {}
        return {"items": items}

    @api.model
    def _extract_reference(self, provider_code, payment_data):
        """Override of `payment` to extract the reference from the payment data."""
        if provider_code != "paymob":
            return super()._extract_reference(provider_code, payment_data)
        return payment_data.get("merchant_order_id")

    def _apply_updates(self, payment_data):
        """Override of `payment` to update the transaction based on the payment data."""
        if self.provider_code != "paymob":
            return super()._apply_updates(payment_data)

        # Update the payment state.
        if payment_data.get("pending") == "true":
            self._set_pending()
        elif payment_data.get("success") == "true":
            self._set_done()
        else:
            _logger.info(
                "Received data with unsuccessful payment status for transaction %s.", self.reference
            )
            message = payment_data.get("data.message")
            self._set_error(self.env._("Reason: %s", message))

    def _extract_amount_data(self, payment_data):
        """Override of payment to extract the amount and currency from the payment data."""
        if self.provider_code != "paymob":
            return super()._extract_amount_data(payment_data)

        amount_cents = float(payment_data.get("amount_cents"))
        amount = payment_utils.to_major_currency_units(amount_cents, self.currency_id)
        currency_code = payment_data.get("currency")
        precision_digits = None
        if payment_data.get("source_data.sub_type") == "Visa":
            precision_digits = const.VISA_CURRENCY_DECIMALS.get(self.currency_id.name)
        return {
            "amount": amount,
            "currency_code": currency_code,
            "precision_digits": precision_digits,
        }
