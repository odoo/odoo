# Part of Odoo. See LICENSE file for full copyright and licensing details.

import pprint

from odoo import api, models
from odoo.exceptions import UserError, ValidationError

from odoo.addons.payment import utils as payment_utils
from odoo.addons.payment.logging import get_payment_logger
from odoo.addons.payment_authorize import const
from odoo.addons.payment_authorize.models.authorize_request import AuthorizeAPI

_logger = get_payment_logger(__name__)


class PaymentTransaction(models.Model):
    _inherit = "payment.transaction"

    def _get_specific_processing_values(self, processing_values):
        """Override of payment to return an access token as provider-specific processing values.

        Note: self.ensure_one() from `_get_processing_values`

        :param dict processing_values: The generic processing values of the transaction
        :return: The dict of provider-specific processing values
        :rtype: dict
        """
        if self.provider_code != "authorize":
            return super()._get_specific_processing_values(processing_values)

        return {
            "access_token": payment_utils.generate_access_token(
                self.id, processing_values["partner_id"], scope="payment_authorize-payment"
            )
        }

    def _authorize_create_transaction_request(self, opaque_data):
        """Create an Authorize.Net payment transaction request.

        Note: self.ensure_one()

        :param dict opaque_data: The payment details obfuscated by Authorize.Net
        :return:
        """
        self.ensure_one()

        authorize_API = AuthorizeAPI(self.provider_id)
        if self.provider_id.capture_manually or self.operation == "validation":
            return authorize_API.authorize(self, opaque_data=opaque_data)

        return authorize_API.auth_and_capture(self, opaque_data=opaque_data)

    def _send_payment_request(self):
        """Override of `payment` to send a payment request to Authorize."""
        if self.provider_code != "authorize":
            return super()._send_payment_request()

        authorize_API = AuthorizeAPI(self.provider_id)
        if self.provider_id.capture_manually:
            res_content = authorize_API.authorize(self, token=self.token_id)
            _logger.info(
                "authorize request response for transaction %s:\n%s",
                self.reference,
                pprint.pformat(res_content),
            )
        else:
            res_content = authorize_API.auth_and_capture(self, token=self.token_id)
            _logger.info(
                "auth_and_capture request response for transaction %s:\n%s",
                self.reference,
                pprint.pformat(res_content),
            )
        self._record({"response": res_content})

    def _send_refund_request(self):
        """Override of `payment` to send a refund request to Authorize."""
        if self.provider_code != "authorize":
            return super()._send_refund_request()

        authorize_api = AuthorizeAPI(self.provider_id)
        tx_details = authorize_api.get_transaction_details(
            self.source_transaction_id.provider_reference
        )
        if "err_code" in tx_details:  # Could not retrieve the transaction details.
            self.with_context(
                payment_safe_write=True  # The API call is idempotent
            )._set_error(
                self.env._(
                    "Could not retrieve the transaction details. (error code: %(error_code)s;"
                    " error_details: %(error_message)s)",
                    error_code=tx_details["err_code"],
                    error_message=tx_details.get("err_msg"),
                )
            )
            # Post-process immediately, as the state change skipped the processing cron
            self._try_post_process()
            return None

        tx_status = tx_details.get("transaction", {}).get("transactionStatus")
        if tx_status in const.TRANSACTION_STATUS_MAPPING["voided"]:
            # The payment has been voided from Authorize.net side before we could refund it.
            self.with_context(
                payment_safe_write=True  # The API call is idempotent
            )._set_canceled(extra_allowed_states=("done",))
            # Post-process immediately, as the state change skipped the processing cron
            self._try_post_process()
        elif tx_status in const.TRANSACTION_STATUS_MAPPING["refunded"]:
            # The payment has been refunded from Authorize.net side before we could refund it. We
            # create a refund tx on Odoo to reflect the move of the funds.
            self.with_context(
                payment_safe_write=True  # The API call is idempotent
            )._set_done()
            # Post-process immediately, as the state change skipped the processing cron
            self._try_post_process()
        elif any(
            tx_status in const.TRANSACTION_STATUS_MAPPING[k] for k in ("authorized", "captured")
        ):
            if tx_status in const.TRANSACTION_STATUS_MAPPING["authorized"]:
                source_amount = self.source_transaction_id.amount
                if self.currency_id.compare_amounts(source_amount, -self.amount) != 0:
                    # Voids can't be partial
                    err_msg = self.env._(
                        "This payment can be partially refunded once Authorize.net has settled it"
                        " (usually within 24 hours). Until then, only a full refund is possible."
                    )
                    raise UserError(err_msg)

                # The payment has not been settled on Authorize.net yet. It must be voided rather
                # than refunded. Since the funds have not moved yet, we don't create a refund tx.
                res_content = authorize_api.void(self.source_transaction_id.provider_reference)
            else:
                # The payment has been settled on Authorize.net side. We can refund it.
                rounded_amount = round(self.amount, self.currency_id.decimal_places)
                res_content = authorize_api.refund(
                    self.source_transaction_id.provider_reference, rounded_amount, tx_details
                )
            _logger.info(
                "refund request response for transaction %s:\n%s",
                self.reference,
                pprint.pformat(res_content),
            )
            data = {"reference": self.reference, "response": res_content}
            self._record(data)
        else:
            err_msg = self.env._(
                "The transaction is not in a status to be refunded."
                " (status: %(status)s, details: %(message)s)",
                status=tx_status,
                message=tx_details.get("messages", {}).get("message"),
            )
            _logger.warning(err_msg)
            self.with_context(
                payment_safe_write=True  # The API call is idempotent
            )._set_error(err_msg)
            # Post-process immediately, as the state change skipped the processing cron
            self._try_post_process()

    def _send_capture_request(self):
        """Override of `payment` to send a capture request to Authorize."""
        if self.provider_code != "authorize":
            return super()._send_capture_request()

        authorize_API = AuthorizeAPI(self.provider_id)
        rounded_amount = round(self.amount, self.currency_id.decimal_places)
        res_content = authorize_API.capture(
            self.source_transaction_id.provider_reference, rounded_amount
        )
        _logger.info(
            "capture request response for transaction %s:\n%s",
            self.reference,
            pprint.pformat(res_content),
        )
        self._record({"response": res_content})

    def _send_void_request(self):
        """Override of `payment` to send a void request to Authorize."""
        if self.provider_code != "authorize":
            return super()._send_void_request()

        authorize_API = AuthorizeAPI(self.provider_id)
        res_content = authorize_API.void(self.source_transaction_id.provider_reference)
        _logger.info(
            "void request response for transaction %s:\n%s",
            self.reference,
            pprint.pformat(res_content),
        )
        self._record({"response": res_content})

    @api.model
    def _extract_reference(self, provider_code, payment_data):
        """Override of `payment` to extract the reference from the payment data.

        This override only supports the webhook flow because server-to-server request responses
        do not include the transaction reference.
        """
        if provider_code != "authorize":
            return super()._extract_reference(provider_code, payment_data)
        return payment_data.get("payload", {}).get("invoiceNumber")

    def _apply_updates(self, payment_data):
        """Override of `payment` to update the transaction based on the payment data."""
        if self.provider_code != "authorize":
            return super()._apply_updates(payment_data)

        response_content = payment_data.get("response")

        # Update the provider reference.
        self.provider_reference = response_content.get("x_trans_id")

        # Update the payment method.
        payment_method_code = response_content.get("payment_method_code", "").lower()
        payment_method = self.provider_id._get_pm_from_code(
            payment_method_code, mapping=const.PAYMENT_METHODS_MAPPING
        )
        self.payment_method_id = payment_method or self.payment_method_id

        # Update the payment state.
        status_code = response_content.get("x_response_code", "3")
        if status_code == "1":  # Approved
            status_type = response_content.get("x_type").lower()
            if status_type in ("auth_capture", "prior_auth_capture"):
                self._set_done()
            elif status_type == "auth_only":
                self._set_authorized()
                if self.tokenize:
                    self._tokenize(payment_data)  # Tokenize before voiding
                if self.operation == "validation":
                    self._void()  # In last step because it processes the response.
            elif status_type == "void":
                # - If operation is refund, we are in a child transaction created in _refund(),
                #   and having the void status means the payment was voided instead of refunded,
                #   because the payment was not settled yet. In this case, we should mark the
                #   refund transaction as done, since we are in the child transaction.
                # - For validation transactions, they are authorized and then voided:
                #   If the void went through, the validation transaction is confirmed.
                if self.operation in ["validation", "refund"]:
                    self._set_done()
                else:
                    self._set_canceled(extra_allowed_states=("done",))
            elif status_type == "refund" and self.operation == "refund":
                self._set_done()
        elif status_code == "2":  # Declined
            self._set_canceled(state_message=response_content.get("x_response_reason_text"))
        elif status_code == "4":  # Held for Review
            self._set_pending()
        else:  # Error / Unknown code
            error_code = response_content.get("x_response_reason_text")
            _logger.info(
                "Received data with invalid status (%(status)s) and error code (%(err)s) for "
                "transaction %(ref)s.",
                {"status": status_code, "err": error_code, "ref": self.reference},
            )
            self._set_error(
                self.env._(
                    'Received data with status code "%(status)s" and error code "%(error)s".',
                    status=status_code,
                    error=error_code,
                )
            )

    def _extract_amount_data(self, payment_data):
        """Override of `payment` to extract the amount and currency from the payment data."""
        if self.provider_code != "authorize":
            return super()._extract_amount_data(payment_data)

        try:
            tx_details = AuthorizeAPI(self.provider_id).get_transaction_details(
                payment_data.get("response", {}).get("x_trans_id")
            )
        except ValidationError:
            return None  # Skip the validation
        if "err_code" in tx_details:  # Transaction details are missing when an API error occurs.
            return None  # Skip the validation

        amount = tx_details.get("transaction", {}).get("authAmount")
        # Authorize supports only one currency per account.
        currency = self.provider_id.available_currency_ids  # The currency is still linked.
        return {"amount": float(amount), "currency_code": currency.name}

    def _extract_token_values(self, payment_data):
        """Override of `payment` to extract the token values from the payment data."""
        if self.provider_code != "authorize":
            return super()._extract_token_values(payment_data)

        if self.token_id:
            return {}

        authorize_API = AuthorizeAPI(self.provider_id)
        cust_profile = authorize_API.create_customer_profile(
            self.partner_id, self.provider_reference
        )
        _logger.info(
            "create_customer_profile request response for transaction %s:\n%s",
            self.reference,
            pprint.pformat(cust_profile),
        )
        if not cust_profile or "payment_profile_id" not in cust_profile:  # Failed to fetch data.
            return {}

        return {
            "payment_details": cust_profile.get("payment_details"),
            "provider_ref": cust_profile["payment_profile_id"],
            "authorize_profile": cust_profile.get("profile_id"),
        }
