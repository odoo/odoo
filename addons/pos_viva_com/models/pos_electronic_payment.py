import logging

import requests

from odoo import models

from odoo.addons.pos_payment_method_viva_com.models.pos_electronic_payment import (
    get_viva_com_session,
)

_logger = logging.getLogger(__name__)


class PosElectronicPayment(models.Model):
    _inherit = "pos.electronic.payment"

    def _viva_com_get_transactions(self, transaction_id: str):
        """
        Retrieve all transactions with the given id from Viva.com
        """
        self.ensure_one()
        endpoint = f"{self._viva_com_webhook_get_endpoint()}/api/transactions/{transaction_id}"
        session = get_viva_com_session()
        try:
            resp = session.get(
                endpoint,
                auth=(self.viva_com_merchant_id, self.sudo().viva_com_api_key),
                timeout=10,
            )
            resp.raise_for_status()
            return resp.json().get('Transactions') or []
        except requests.exceptions.RequestException as e:
            _logger.warning("Failed to retrieve Viva.com transactions %s: %s", transaction_id, e)
            return []

    def _get_transaction_status(self, transaction_id: str) -> dict:
        if self.payment_provider != "viva_com" or not transaction_id.startswith("app2app"):
            return super()._get_transaction_status(transaction_id)

        transaction_id = transaction_id.split("/")[1]
        transactions = self._viva_com_get_transactions(transaction_id)
        if not transactions:
            return {"status": "failed", "error": self.env._("Viva.com transaction not found.")}

        transaction = transactions[0]
        if transaction["StatusId"] == "F":  # Finished
            return {
                "status": "paid",
                "card_no": transaction.get("CreditCard", {}).get("Number"),
                "card_brand": transaction.get("CreditCard", {}).get("CardType", {}).get("Name"),
                "tip_amount": transaction["TipAmount"],
            }

        if transaction["StatusId"] in ["R", "E", "X"]:  # Refunded, Error, Cancelled
            return {"status": "failed", "error": self.env._("The payment failed or was cancelled.")}

        return {"status": "pending"}
