from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError


class PosElectronicPayment(models.Model):
    _inherit = "pos.electronic.payment"

    stripe_payment_provider_id = fields.Many2one("payment.provider", domain=[("code", "=", "stripe")], readonly=False, store=True, index=True, compute="_compute_stripe_payment_provider_id")
    stripe_secret_key = fields.Char(related="stripe_payment_provider_id.stripe_secret_key", related_sudo=False, groups="pos_payment_method.group_payment_method_admin")
    stripe_serial_number = fields.Char(help="[Serial number of the Stripe terminal], for example: WSC513105011295", copy=False)
    stripe_ask_customer_for_tip = fields.Boolean("Ask For Tips on Terminal")

    def _get_terminal_provider_selection(self):
        return super()._get_terminal_provider_selection() + [("stripe", "Stripe")]

    def _show_test_button(self):
        if self.payment_provider != "stripe":
            return super()._show_test_button()

        return True

    @api.depends("payment_provider", "company_id")
    def _compute_stripe_payment_provider_id(self):
        payment_provider_sudo = self.env["payment.provider"].sudo()
        for method in self:
            if method.payment_provider != "stripe" or not method.company_id:
                method.stripe_payment_provider_id = False
                continue
            # A branch company may use the provider of a parent company.
            providers = payment_provider_sudo.search([
                ("code", "=", "stripe"),
                *payment_provider_sudo._check_company_domain(method.company_id),
            ])
            own_provider = providers.filtered(lambda p: p.company_id == method.company_id)
            method.stripe_payment_provider_id = (own_provider or providers)[:1]

    @api.onchange("stripe_secret_key")
    def _onchange_stripe_secret_key(self):
        for record in self:
            if record.stripe_payment_provider_id:
                record.stripe_payment_provider_id.stripe_secret_key = record.stripe_secret_key

    def _get_payment_method_details_from_stripe_payment(self, payment_intent: dict) -> dict:
        charge_id = payment_intent["latest_charge"]
        charge = next(charge for charge in payment_intent["charges"]["data"] if charge["id"] == charge_id)
        payment_type = charge["payment_method_details"]["type"]
        return charge["payment_method_details"][payment_type]

    def _init_payment_method(self):
        if self.payment_provider != "stripe":
            return super()._init_payment_method()
        response = self.stripe_payment_provider_id.sudo()._send_api_request("POST", "terminal/connection_tokens")
        return {
            "token": response["secret"],
        }

    def _start_payment(self, amount: float, currency, extra_args: dict):
        if self.payment_provider != "stripe":
            return super()._start_payment(amount, currency, extra_args)

        allow_tips = bool(extra_args.get("allow_tips") and self.stripe_ask_customer_for_tip)
        params = [
            ("currency", currency.name),
            ("amount", self._convert_amount_to_units(amount, currency)),
            ("payment_method_types[]", "card_present"),
            ("capture_method", "manual" if extra_args.get("allow_adjustments") else "automatic_async"),
            ("metadata[allow_tips]", "true" if allow_tips else ""),
        ]

        if currency.name == "AUD" and self.env.company.country_code == "AU" and extra_args.get("allow_adjustments"):
            # See https://stripe.com/docs/terminal/payments/regional?integration-country=AU
            # This parameter overrides "capture_method": "manual" above.
            params.append(("payment_method_options[card_present][capture_method]", "manual_preferred"))
        if currency.name == "CAD" and self.env.company.country_code == "CA":
            params.append(("payment_method_types[]", "interac_present"))

        response = self.stripe_payment_provider_id.sudo()._send_api_request("POST", "payment_intents", data=params)
        return {
            "transaction_id": response["id"],
            "client_secret": response["client_secret"],
            "terminal_serial_number": self.stripe_serial_number,
            "allow_tips": allow_tips,
        }

    def _adjust_payment(self, amount: float, currency, transaction_id: str, extra_args: dict):
        if self.payment_provider != "stripe":
            return super()._adjust_payment(amount, currency, transaction_id, extra_args)

        return {
            **self._capture_payment(amount, currency, transaction_id, extra_args),
            "metadata": {"can_be_adjusted": False},
        }

    def _capture_payment(self, amount: float, currency, transaction_id: str, extra_args: dict):
        if self.payment_provider != "stripe":
            return super()._capture_payment(amount, currency, transaction_id, extra_args)

        data = {
            "amount_to_capture": self._convert_amount_to_units(amount, currency),
        }

        self.stripe_payment_provider_id.sudo()._send_api_request("POST", f"payment_intents/{transaction_id}/capture", data=data)
        return {"status": "paid", "transaction_id": transaction_id}

    def _start_reversal(self, amount: float, currency, original_transaction_id: str, extra_args: dict):
        if self.payment_provider != "stripe":
            return super()._start_reversal(amount, currency, original_transaction_id, extra_args)

        params = [
            ("payment_intent", original_transaction_id),
            ("amount", self._convert_amount_to_units(amount, currency)),
        ]

        response = self.stripe_payment_provider_id.sudo()._send_api_request("POST", "refunds", data=params)
        if response["status"] == "succeeded":
            return {"transaction_id": response["id"], "status": "paid"}
        if response["status"] in ["failed", "canceled"]:
            return {"transaction_id": response["id"], "status": "failed"}
        return {"transaction_id": response["id"], "status": "pending"}

    def _get_transaction_status(self, transaction_id: str):
        if self.payment_provider != "stripe":
            return super()._get_transaction_status(transaction_id)

        response = self.stripe_payment_provider_id.sudo()._send_api_request("GET", f"payment_intents/{transaction_id}")
        if response["status"] in ("requires_capture", "succeeded"):
            payment_details = self._get_payment_method_details_from_stripe_payment(response)
            tip = response["amount_details"].get("tip", {}).get("amount", 0)
            currency = self.env["res.currency"].search([("name", "=ilike", response["currency"])], limit=1)
            return {
                "status": "paid",
                "card_type": payment_details["brand"],
                "tip_amount": self._convert_units_to_amount(tip, currency),
                "metadata": {
                    "requires_capture": response["status"] == "requires_capture",
                    "can_be_adjusted": response["status"] == "requires_capture" and payment_details["overcapture_supported"],
                },
            }
        if response["status"] == "canceled":
            return {"status": "failed"}
        return {
            "status": "pending",
            "stripe_status": response["status"],
            "client_secret": response["client_secret"],
            "terminal_serial_number": self.stripe_serial_number,
            "allow_tips": bool(response["metadata"].get("allow_tips")),
        }

    def _test_payment_method(self):
        if self.payment_provider != "stripe":
            return super()._test_payment_method()

        is_simulated = self.stripe_serial_number == "SIMULATOR"
        params = {"limit": 1} if is_simulated else {"limit": 1, "serial_number": self.stripe_serial_number}
        try:
            readers = self.stripe_payment_provider_id.sudo()._send_api_request("GET", "terminal/readers", params=params)
        except ValidationError as error:
            raise UserError(self.env._("Stripe connection failed: %s", error.args[0])) from error

        if is_simulated:
            message, notification_type = self.env._("Connected to Stripe (simulated terminal)."), "success"
        elif readers.get("data"):
            status = readers["data"][0].get("status")
            message = self.env._("Connected to Stripe. Terminal status: %s.", status)
            notification_type = "success" if status == "online" else "warning"
        else:
            raise UserError(self.env._("No terminal with serial number %s is registered on this Stripe account.", self.stripe_serial_number))

        return {"message": message, "type": notification_type}
