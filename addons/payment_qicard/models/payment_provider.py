from odoo import fields, models
from odoo.tools.urls import urljoin

from odoo.addons.payment_qicard import const


class PaymentProvider(models.Model):
    _inherit = "payment.provider"

    code = fields.Selection(
        selection_add=[("qicard", "QiCard")],
        ondelete={"qicard": "set default"},
    )
    qicard_username = fields.Char(string="QiCard Username", required_if_provider="qicard", copy=False)
    qicard_password = fields.Char(
        string="QiCard Password",
        required_if_provider="qicard",
        copy=False,
        groups="base.group_system",
    )
    qicard_terminal_id = fields.Char(string="QiCard Terminal ID", required_if_provider="qicard", copy=False)
    qicard_webhook_public_key = fields.Text(
        string="QiCard Webhook Public Key",
        help="The PEM-encoded public key used to verify the signature of QiCard's notifications."
        " When empty, the payment status is fetched from QiCard instead.",
        copy=False,
    )

    # === COMPUTE METHODS === #

    def _compute_feature_support_fields(self):
        # EXTENDS payment
        super()._compute_feature_support_fields()
        self.filtered(lambda p: p.code == "qicard").update({
            "support_refund": "partial",
            "support_tokenization": True,
        })

    def _get_supported_currencies(self):
        # EXTENDS payment
        supported_currencies = super()._get_supported_currencies()
        if self.code == "qicard":
            supported_currencies = supported_currencies.filtered(
                lambda c: c.name in const.SUPPORTED_CURRENCIES,
            )
        return supported_currencies

    # === CRUD METHODS === #

    def _get_default_payment_method_codes(self):
        # EXTENDS payment
        self.ensure_one()
        if self.code != "qicard":
            return super()._get_default_payment_method_codes()
        return const.DEFAULT_PAYMENT_METHOD_CODES

    # === REQUEST HELPERS === #

    def _build_request_url(self, endpoint, **kwargs):
        # EXTENDS payment
        if self.code != "qicard":
            return super()._build_request_url(endpoint, **kwargs)

        if self.is_live:
            api_url = ""  # TODO: QiCard's production URL.
        else:
            api_url = "https://uat-sandbox-3ds-api.qi.iq/api/v1/"
        return urljoin(api_url, endpoint)

    def _build_request_headers(self, method, endpoint, payload, **kwargs):
        # EXTENDS payment
        if self.code != "qicard":
            return super()._build_request_headers(method, endpoint, payload, **kwargs)
        return {"X-Terminal-Id": self.qicard_terminal_id}

    def _build_request_auth(self, **kwargs):
        # EXTENDS payment
        if self.code != "qicard":
            return super()._build_request_auth(**kwargs)
        return self.qicard_username, self.qicard_password

    def _parse_response_error(self, response):
        # EXTENDS payment
        if self.code != "qicard":
            return super()._parse_response_error(response)

        error = response.json().get("error", {})
        # QiCard's docs return the message under `description`, its API spec under `message`.
        return error.get("description") or error.get("message")
