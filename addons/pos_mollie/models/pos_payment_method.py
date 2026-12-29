import logging
import re

from odoo import Command, _, api, fields, models
from odoo.exceptions import AccessError, ValidationError
from odoo.tools import hash_sign

from odoo.addons.payment_mollie import const

_logger = logging.getLogger(__name__)


class PosPaymentMethod(models.Model):
    _inherit = "pos.payment.method"

    def _get_terminal_provider_selection(self):
        return super()._get_terminal_provider_selection() + [("mollie", "Mollie")]

    def _allowed_actions_in_self_order(self):
        return super()._allowed_actions_in_self_order() + ["mollie_create_payment", "mollie_cancel_payment", "mollie_get_payment"]

    mollie_terminal_id = fields.Char("Mollie Terminal ID", copy=False)
    mollie_payment_provider_id = fields.Many2one(
        "payment.provider",
        domain=[("code", "=", "mollie")],
        compute="_compute_mollie_payment_provider_id",
        store=True,
        readonly=False,
    )

    @api.depends("payment_provider", "company_id")
    def _compute_mollie_payment_provider_id(self):
        Provider = self.env["payment.provider"].sudo()
        for method in self:
            if method.payment_provider != "mollie" or not method.company_id:
                method.mollie_payment_provider_id = False
                continue
            # A branch company may use the provider of a parent company.
            providers = Provider.search([
                ("code", "=", "mollie"),
                *Provider._check_company_domain(method.company_id),
            ])
            own_provider = providers.filtered(lambda p: p.company_id == method.company_id)
            method.mollie_payment_provider_id = (own_provider or providers)[:1]

    def action_mollie_open_provider(self):
        self.ensure_one()
        return self.mollie_payment_provider_id._get_records_action()

    def _check_mollie_access(self, pos_session_id=None, payment_id=None):
        if not self.env.su and not self.env.user.has_group("point_of_sale.group_pos_user"):
            raise AccessError(_("You do not have the necessary permissions to access this payment."))
        if payment_id is not None and not re.fullmatch(r"tr_.+", payment_id):
            raise ValidationError(_("Invalid Mollie payment ID."))
        if pos_session_id is not None:
            pos_session = self.env["pos.session"].browse(pos_session_id).exists()
            if not pos_session or pos_session.state == "closed" or self not in pos_session.config_id.payment_method_ids:
                raise ValidationError(_("This payment method is not available in an open session of this Point of Sale."))

    def mollie_create_payment(self, amount: float, payment_uuid: str, pos_session_id: int):
        self.ensure_one()
        self._check_mollie_access(pos_session_id)

        if not self.sudo().mollie_payment_provider_id.mollie_api_key:
            raise ValidationError(_("Please set the API key on the Mollie payment provider before making a payment."))

        user_lang = self.env.context.get("lang")
        currency = self.journal_id.currency_id or self.company_id.currency_id
        payload = {
            "payment_uuid": payment_uuid,
            "payment_method_id": self.id,
            "pos_session_id": pos_session_id,
        }
        signed_payload = hash_sign(self.sudo().env, "pos_mollie", payload, expiration_hours=27)  # Mollie webhooks can retry for up to 26 hours
        payment_request = {
            "amount": {
                "currency": currency.name,
                "value": f"{amount:.{currency.decimal_places}f}"
            },
            "locale": user_lang if user_lang in const.SUPPORTED_LOCALES else "en_US",
            "description": f"pos_session_id={pos_session_id},payment_uuid={payment_uuid}",
            "redirectUrl": f"{self.get_base_url()}",  # Not used for POS payments but required by Mollie API
            "webhookUrl": f"{self.get_base_url()}/pos_mollie/webhook?payload={signed_payload}",
            "method": "pointofsale",
            "terminalId": self.mollie_terminal_id,
            "metadata": payload,
        }
        response = self.sudo().mollie_payment_provider_id._send_api_request("POST", "/payments", json=payment_request)
        return self._parse_mollie_payment(response)

    def mollie_create_refund(self, original_payment_id: str, amount: float, payment_uuid: str, pos_session_id: int):
        self.ensure_one()
        self._check_mollie_access(pos_session_id, original_payment_id)
        self._fetch_mollie_payment(original_payment_id)

        currency = self.journal_id.currency_id or self.company_id.currency_id
        payment_request = {
            "amount": {
                "currency": currency.name,
                "value": f"{amount:.{currency.decimal_places}f}"
            },
            "description": f"pos_session_id={pos_session_id},payment_uuid={payment_uuid}",
        }
        response = self.sudo().mollie_payment_provider_id._send_api_request("POST", f"/payments/{original_payment_id}/refunds", json=payment_request)
        return self._parse_mollie_payment(response)

    def mollie_cancel_payment(self, payment_id: str, pos_session_id: int):
        self.ensure_one()
        self._check_mollie_access(pos_session_id, payment_id)
        self._fetch_mollie_payment(payment_id, pos_session_id)
        response = self.sudo().mollie_payment_provider_id._send_api_request("DELETE", f"/payments/{payment_id}")
        return self._parse_mollie_payment(response)

    def _mollie_display_notification(self, message, level, reload=False):
        notification = {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "type": level,
                "message": message,
                "className": "text-prewrap o_line_clamp_10",
            },
        }
        if reload:
            notification['params']["next"] = {"type": "ir.actions.client", "tag": "soft_reload"}
        return notification

    def action_mollie_test(self):
        """ Test if the terminal appears in the list of connected devices on Mollie API """
        self.ensure_one()
        self._check_mollie_access()
        provider = self.sudo().mollie_payment_provider_id
        if not (self.mollie_terminal_id and provider.mollie_api_key):
            raise ValidationError(_('Please set Mollie credentials for the terminal id and api key %s.', provider.display_name))
        response = provider._send_api_request("GET", f"/terminals/{self.mollie_terminal_id}")
        values = {key: response.get(key) for key in ("description", "status", "mode", "brand", "model", "serialNumber", "currency")}
        message = _(
            "%(description)s\n"
            "Status: %(status)s\n"
            "Mode: %(mode)s\n"
            "Brand: %(brand)s\n"
            "Model: %(model)s\n"
            "Serial Number: %(serialNumber)s\n"
            "Supported currency: %(currency)s",
            **values,
        )
        return self._mollie_display_notification(message, "success" if values["status"] == "active" else "warning")

    def action_mollie_connect_terminal(self):
        """ Used to detect all of the connected terminals and set one of them to the payment method. """
        self.ensure_one()
        self._check_mollie_access()
        provider = self.sudo().mollie_payment_provider_id
        if not provider.mollie_api_key:
            raise ValidationError(_('Please set Mollie credentials for the api key %s.', provider.display_name))
        response = provider._send_api_request("GET", "/terminals")
        connected_terminals = response.get('_embedded', {}).get("terminals", [])
        _logger.debug("Connected Mollie Terminals Response: %s", response)
        if not connected_terminals:
            return self._mollie_display_notification(_("No terminals were detected on the Mollie account. Please check the connection and try again."), "warning")
        if len(connected_terminals) == 1:
            connected_tid = connected_terminals[0].get("id")
            if connected_tid and connected_tid == self.mollie_terminal_id:
                return self._mollie_display_notification(_("Detected terminal '%s' is already connected to this payment method.", connected_tid), "info")
            if connected_tid and not self.mollie_terminal_id:
                self.mollie_terminal_id = connected_tid
                return self._mollie_display_notification(_("Detected terminal '%s' has been connected to this payment method.", connected_tid), "success", reload=True)

        def _get_terminal_name(terminal):
            return (terminal.get("description") or "Demo Description") + " " + (terminal.get("brand") or "Demo Brand") + " " + (terminal.get("model") or "Demo Model") + " " + (terminal.get("serialNumber") or "Demo S/N")
        wizard = self.env["pos.mollie.terminal.wizard"].create({
            "payment_method_id": self.id,
            "line_ids": [Command.create({
                "name": _get_terminal_name(terminal),
                "terminal_id": terminal.get("id"),
            }) for terminal in connected_terminals if terminal.get("id")],
        })
        current_line = wizard.line_ids.filtered(lambda line: line.terminal_id == self.mollie_terminal_id)
        wizard.terminal_line_id = current_line or wizard.line_ids[:1]
        return {
            "type": "ir.actions.act_window",
            "name": _("Discovered Mollie terminals"),
            "res_model": "pos.mollie.terminal.wizard",
            "res_id": wizard.id,
            "view_mode": "form",
            "views": [(False, "form")],
            "target": "new",
        }

    def mollie_get_payment(self, payment_id: str, pos_session_id: int, payment_uuid: str | None = None):
        self.ensure_one()
        self._check_mollie_access(pos_session_id, payment_id)
        response = self._fetch_mollie_payment(payment_id, pos_session_id, payment_uuid)
        return self._parse_mollie_payment(response)

    def _fetch_mollie_payment(self, payment_id, pos_session_id=None, payment_uuid=None):
        response = self.sudo().mollie_payment_provider_id._send_api_request("GET", f"/payments/{payment_id}")
        self._check_mollie_metadata(response, pos_session_id, payment_uuid)
        return response

    def _check_mollie_metadata(self, payment_info, pos_session_id=None, payment_uuid=None):
        metadata = payment_info.get("metadata")
        if (
            not isinstance(metadata, dict)
            or metadata.get("payment_method_id") != self.id
            or (pos_session_id is not None and metadata.get("pos_session_id") != pos_session_id)
            or (payment_uuid is not None and metadata.get("payment_uuid") != payment_uuid)
        ):
            raise ValidationError(_("This Mollie payment does not belong to this Point of Sale."))

    def _parse_mollie_payment(self, payment_info):
        def _get_dict(data, *keys):
            *path, last_key = keys
            for key in path:
                data = data.get(key) or {}
            return data.get(last_key)

        result = {
            'payment_id': payment_info["id"],
            'status': payment_info["status"],
            # Only set in test mode, to simulate the terminal
            'test_terminal_url': _get_dict(payment_info, "_links", "changePaymentState", "href"),
        }
        if result['status'] == "paid":
            result |= {
                'card_type': _get_dict(payment_info, "details", "cardFunding"),
                'card_no': _get_dict(payment_info, "details", "cardNumber"),
                'card_brand': _get_dict(payment_info, "details", "cardLabel"),
            }
        elif result['status'] in ['expired', 'failed', 'canceled']:
            result |= {
                'status_reason': payment_info.get("statusReason"),
            }
        return result
