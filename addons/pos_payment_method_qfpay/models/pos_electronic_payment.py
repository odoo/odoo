import base64
import hashlib
import time
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from odoo import fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.tools import float_compare


class PosElectronicPayment(models.Model):
    _inherit = "pos.electronic.payment"

    qfpay_terminal_ip_address = fields.Char("QFPay Terminal IP Address", copy=False)
    qfpay_pos_key = fields.Char("QFPay POS Key", copy=False, groups="pos_payment_method.group_payment_method_admin")
    qfpay_notification_key = fields.Char("QFPay Notification Key", copy=False, groups="pos_payment_method.group_payment_method_admin")
    qfpay_payment_type = fields.Selection([
        ("card_payment", "Visa/Mastercard"),
        ("wx", "WeChat Pay"),
        ("alipay", "Alipay"),
        ("payme", "PayMe"),
        ("union", "UnionPay QuickPass"),
        ("fps", "FPS"),
        ("octopus", "Octopus"),
        ("unionpay_card", "Unionpay Card"),
        ("amex_card", "American Express Card"),
    ], "QFPay Payment Type", copy=False)

    def _get_terminal_provider_selection(self):
        return super()._get_terminal_provider_selection() + [("qfpay", "QFPay")]

    def _qfpay_is_card_payment_type(self):
        return self.qfpay_payment_type in ["card_payment", "unionpay_card", "amex_card"]

    def _qfpay_sign_request(self, payload: dict):
        key = self.sudo().qfpay_pos_key
        # AES IV is a constant as stated in the documentation
        aes_iv = b"qfpay202306_hjsh"

        # Sort the payload items and format
        payload_items = sorted((k, "" if v is None else v) for k, v in payload.items())
        formatted_payload = ",".join(f"{k}='{v}'" if isinstance(v, str) else f"{k}={v}" for k, v in payload_items)
        formatted_payload = "{" + formatted_payload + "}"

        # Generate Digest
        md5 = hashlib.md5()
        md5.update((formatted_payload + key).encode("utf-8"))
        digest = md5.hexdigest().upper()

        # Prepare the payload to encrypt
        payload_to_encrypt = "{content:" + formatted_payload + ", digest:'" + digest + "'}"

        # Encrypt the payload
        cipher = Cipher(algorithms.AES(key.encode("utf-8")), modes.CBC(aes_iv))
        encryptor = cipher.encryptor()
        padder = padding.PKCS7(128).padder()
        padded_data = padder.update(payload_to_encrypt.encode("utf-8")) + padder.finalize()
        encrypted = encryptor.update(padded_data) + encryptor.finalize()
        return base64.b64encode(encrypted).decode("utf-8")

    def _init_payment_method(self):
        if self.payment_provider != "qfpay":
            return super()._init_payment_method()

        return self.qfpay_terminal_ip_address

    def _start_payment(self, amount: float, currency, extra_args: dict):
        if self.payment_provider != "qfpay":
            return super()._start_payment(amount, currency, extra_args)
        if currency.name != "HKD":
            raise UserError(self.env._("QFPay is only valid for HKD Currency"))

        uuid = extra_args.get("payment_uuid", str(uuid4()))
        trasaction_id = f"{uuid}--{self.id}"
        payload = {
            "func_type": 1001,
            "amt": amount,
            "channel": self.qfpay_payment_type,
            "out_trade_no": trasaction_id,
        }
        if "kiosk_order_id" in extra_args:
            payload |= {
                "wait_card_timeout": 30,
                "camera_id": 1,
            }
        return {
            "transaction_id": trasaction_id,
            "qfpay_payload": self._qfpay_sign_request(payload),
            "metadata": {
                "qfpay_timestamp": time.time(),
                "qfpay_amount": amount,
            },
        }

    def _start_reversal(self, amount: float, currency, original_transaction_id: str, extra_args: dict):
        if self.payment_provider != "qfpay":
            return super()._start_reversal(amount, currency, original_transaction_id, extra_args)

        if self._qfpay_is_card_payment_type() and float_compare(extra_args["metadata"]["qfpay_amount"], amount, currency.decimal_places) != 0:
            raise ValidationError(self.env._("Credit card payments refund must be for the full amount."))

        hk_timezone = timezone(timedelta(hours=8))
        current_datetime_hk = datetime.now(hk_timezone)
        original_payment_datetime = datetime.fromtimestamp(extra_args["metadata"]["qfpay_timestamp"], hk_timezone)
        if current_datetime_hk.date() != original_payment_datetime.date() or current_datetime_hk.hour >= 23:
            raise ValidationError(self.env._("Refunds can only be made on the same day before 23:00 HKT. Use the QFPay portal to perform this refund."))

        payload = {
            "func_type": 1002,
            "orderId": original_transaction_id,
            "refund_amount": amount,
        }
        return {
            "transaction_id": f"{original_transaction_id}/refund",
            "qfpay_payload": self._qfpay_sign_request(payload),
        }

    def _cancel_transaction(self, transaction_id: str) -> dict:
        if self.payment_provider != "qfpay":
            return super()._cancel_transaction(transaction_id)

        return {
            "qfpay_payload": self._qfpay_sign_request({"func_type": 5001}),
        }
