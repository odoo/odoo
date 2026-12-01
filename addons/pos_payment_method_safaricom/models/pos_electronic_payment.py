import base64
from datetime import datetime
from uuid import uuid4

import requests
import requests.auth

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.tools import hash_sign

TIMEOUT = 10


class PosElectronicPayment(models.Model):
    _inherit = "pos.electronic.payment"

    safaricom_consumer_key = fields.Char(string="Consumer Key")
    safaricom_consumer_secret = fields.Char(string="Consumer Secret", groups="pos_payment_method.group_payment_method_admin")
    safaricom_business_short_code = fields.Char(string="Business Short Code")
    safaricom_till_number = fields.Char(string="Till number")
    safaricom_paybill_number = fields.Char(string="Paybill number")
    safaricom_passkey = fields.Char(string="Passkey", help="The passkey is used to generate the password for the STK Push", groups="pos_payment_method.group_payment_method_admin")
    safaricom_test_mode = fields.Boolean(string="Test Mode", help="Use sandbox environment")
    safaricom_payment_type = fields.Selection(
        selection=[("mpesa_express", "M-PESA Express"), ("lipa_na_mpesa", "Lipa na M-PESA")],
        string="Payment Type",
        default="mpesa_express",
    )
    safaricom_identifier_type = fields.Selection(
        selection=[("paybill", "Paybill number"), ("till", "Till number")],
        string="Identifier Type",
        default="till",
    )

    def _get_terminal_provider_selection(self):
        return super()._get_terminal_provider_selection() + [("safaricom", "M-Pesa")]

    def _is_supported_in_kiosk(self):
        if self.payment_provider == "safaricom":
            return False
        return super()._is_supported_in_kiosk()

    @api.model_create_multi
    def create(self, vals_list):
        """Override create to automatically register URLs for Lipa na M-PESA payment methods"""
        payment_methods = super().create(vals_list)

        for payment_method in payment_methods:
            if (payment_method.payment_provider == "safaricom" and payment_method.safaricom_payment_type == "lipa_na_mpesa"):
                payment_method.safaricom_lipa_na_mpesa_register_urls()

        return payment_methods

    def safaricom_mark_transaction_used(self, transaction_id: int):
        self._check_access()
        self.ensure_one()

        transaction = self.env["transaction.lipa.na.mpesa"].browse(transaction_id)
        if transaction.exists():
            transaction.unlink()

    def safaricom_lipa_na_mpesa_register_urls(self):
        """
        Register C2B URLs for Lipa na M-PESA
        The ValidationURL is the URL that will be called to validate the payment before charges the customer if business has activated it.
        The ConfirmationURL is the URL that will be called when the payment is successful or unsuccessful.
        The ResponseType is set to Completed to charge the customer even if the ValidationURL returns an error or is unreachable.

        This is a one-time API call. URLs should only be registered once unless force_register is True.
        """
        self._check_access()
        self.ensure_one()

        base_url = self.get_base_url()
        base_url = base_url.replace("http://", "https://")
        access_token = self._safaricom_get_bearer_token()

        payload_hash = {
            "payment_method_id": self.id,
        }
        signed_hash_payload = hash_sign(self.sudo().env, "pos_safaricom", payload_hash)
        shortcode = self.safaricom_paybill_number if self.safaricom_identifier_type == "paybill" else self.safaricom_till_number

        payload = {
            "ShortCode": shortcode,
            "ResponseType": "Completed",
            "ValidationURL": f"{base_url}/c2b/validation/callback?payload={signed_hash_payload}",
            "ConfirmationURL": f"{base_url}/c2b/confirmation/callback?payload={signed_hash_payload}",
        }

        headers = {
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
        }

        try:
            response = requests.post(
                self._safaricom_get_lipa_na_mpesa_register_endpoint(),
                json=payload,
                headers=headers,
                timeout=TIMEOUT,
            )
            result = response.json()
        except (requests.exceptions.RequestException, ValueError):
            raise UserError(self.env._("Failed to register URLs. Check your credentials and try again."))

        if result.get("ResponseCode") != "00000000":
            raise UserError(self.env._("Failed to register URLs: %s", result.get("errorMessage")))

    def _safaricom_get_express_stkpush_endpoint(self):
        """STK Push endpoint"""
        if self.safaricom_test_mode:
            return "https://sandbox.safaricom.co.ke/mpesa/stkpush/v1/processrequest"
        return "https://api.safaricom.co.ke/mpesa/stkpush/v1/processrequest"

    def _safaricom_get_oauth_endpoint(self):
        """OAuth endpoint to get access token"""
        if self.safaricom_test_mode:
            return "https://sandbox.safaricom.co.ke/oauth/v1/generate?grant_type=client_credentials"
        return "https://api.safaricom.co.ke/oauth/v1/generate?grant_type=client_credentials"

    def _safaricom_get_lipa_na_mpesa_register_endpoint(self):
        if self.safaricom_test_mode:
            return "https://sandbox.safaricom.co.ke/mpesa/c2b/v2/registerurl"
        return "https://api.safaricom.co.ke/mpesa/c2b/v2/registerurl"

    def _safaricom_get_qr_code_endpoint(self):
        if self.safaricom_test_mode:
            return "https://sandbox.safaricom.co.ke/mpesa/qrcode/v1/generate"
        return "https://api.safaricom.co.ke/mpesa/qrcode/v1/generate"

    def _safaricom_get_bearer_token(self):
        """Get OAuth access token"""
        if not self.safaricom_consumer_key or not self.sudo().safaricom_consumer_secret:
            raise UserError(self.env._("Consumer Key and Consumer Secret are required for Safaricom M-Pesa"))

        try:
            consumer_key = self.safaricom_consumer_key.strip()
            consumer_secret = self.sudo().safaricom_consumer_secret.strip()

            auth = requests.auth.HTTPBasicAuth(consumer_key, consumer_secret)
            response = requests.get(self._safaricom_get_oauth_endpoint(), auth=auth, timeout=TIMEOUT)

            response.raise_for_status()

            data = response.json()
            access_token = data.get("access_token")

            if not access_token:
                raise UserError(self.env._("Failed to retrieve access token from Safaricom"))

            return access_token

        except requests.exceptions.RequestException:
            raise UserError(self.env._("Failed to retrieve access token from Safaricom"))

    def _safaricom_get_password(self, timestamp: str):
        """Generate password for STK Push"""
        return base64.b64encode(f"{self.safaricom_business_short_code}{self.sudo().safaricom_passkey}{timestamp}".encode()).decode()

    def _safaricom_format_phone_number(self, phone: str):
        """Format phone number to Safaricom format (254XXXXXXXXX)"""
        phone = "".join(filter(str.isdigit, phone)).lstrip("0")

        # Add country code if not present
        if not phone.startswith("254"):
            phone = "254" + phone
        return phone

    def _safaricom_notify_stk_callback(self, stk_callback: dict):
        """Parse an STK Push callback and notify"""
        result_desc = stk_callback.get("ResultDesc")
        checkout_request_id = stk_callback.get("CheckoutRequestID")
        merchant_request_id = stk_callback.get("MerchantRequestID")
        payment_successful = (stk_callback.get("ResultCode") == 0)
        callback_metadata = stk_callback.get("CallbackMetadata", {})
        metadata = {item["Name"]: item.get("Value") for item in callback_metadata.get("Item", []) if "Name" in item}

        if payment_successful:
            result = {
                "status": "paid",
                "final_transaction_id": metadata.get("MpesaReceiptNumber"),
                "card_type": "M-Pesa",
                "cardholder_name": str(metadata.get("PhoneNumber", "")),
            }
        else:
            result = {
                "error": result_desc,
                "status": "failed",
            }

        transaction_id = f"{checkout_request_id}/{merchant_request_id}"
        self._notify(transaction_id, result)

    def _safaricom_create_payment_transaction(self, trans_id: str, trans_amount: str, msisdn: str, name: str):
        """Create a payment transaction for the payment"""
        if (self.env["transaction.lipa.na.mpesa"].search([("trans_id", "=", trans_id)])):
            return

        self.env["transaction.lipa.na.mpesa"].create({
            "trans_id": trans_id,
            "name": name,
            "number": msisdn,
            "amount": int(float(trans_amount)),
            "received_at": datetime.now(),
        })

    def _safaricom_mpesa_express_payment(self, amount: float, extra_args: dict) -> dict:
        access_token = self._safaricom_get_bearer_token()
        timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
        password = self._safaricom_get_password(timestamp)

        phone_number = extra_args.get("phone_number", "")
        if "partner_id" in extra_args and not phone_number:
            partner = self.env["res.partner"].browse(extra_args["partner_id"]).exists()
            if partner and partner.phone:
                phone_number = partner.phone

        if not phone_number:
            return {"error": self.env._("A phone number is required to make an M-Pesa express payment. Please use format: 2547XXXXXXXX.")}

        phone_number = self._safaricom_format_phone_number(phone_number)

        signed_hash_payload = hash_sign(self.sudo().env, "pos_safaricom", {"payment_method_id": self.id}, expiration_hours=6)

        transactionType, party_b = ("CustomerPayBillOnline", self.safaricom_paybill_number) if self.safaricom_identifier_type == "paybill" else ("CustomerBuyGoodsOnline", self.safaricom_till_number)
        account_ref = extra_args.get("order_number") or extra_args.get("order_uuid") or "POS Payment"
        trans_desc = f"Payment for {extra_args["order_number"]}" if "order_number" in extra_args else "POS Payment"

        payload = {
            "BusinessShortCode": self.safaricom_business_short_code,
            "Password": password,
            "Timestamp": timestamp,
            "TransactionType": transactionType,
            "Amount": round(amount),
            "PartyA": phone_number,
            "PartyB": party_b,
            "PhoneNumber": phone_number,
            "CallBackURL": f"{self.get_base_url()}/pos_safaricom/callback?payload={signed_hash_payload}",
            "AccountReference": account_ref,
            "TransactionDesc": trans_desc,
        }
        headers = {
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
        }

        try:
            response = requests.post(
                self._safaricom_get_express_stkpush_endpoint(),
                json=payload,
                headers=headers,
                timeout=TIMEOUT,
            )

            result = response.json()
        except (requests.exceptions.RequestException, ValueError) as e:
            return {"error": e}

        if result.get("ResponseCode") == "0":
            return {
                "transaction_id": f"{result["CheckoutRequestID"]}/{result["MerchantRequestID"]}",
            }

        return {
            "error": result.get("errorMessage") or result.get("CustomerMessage", self.env._("Payment request failed")),
        }

    def _safaricom_generate_qr_code(self, amount: float, extra_args: dict):
        """Generate QR Code for Lipa na M-PESA with all informations needed to pay"""

        access_token = self._safaricom_get_bearer_token()
        cpi = self.safaricom_paybill_number if self.safaricom_identifier_type == "paybill" else self.safaricom_till_number
        ref_no = extra_args.get("payment_uuid") or str(uuid4())
        # In the prod environment, a RefNo longer than 25 chars is rejected with no error message.
        ref_no = ref_no[:25]

        payload = {
            "MerchantName": self.company_id.name,
            "RefNo": ref_no,
            "Amount": round(amount),
            "TrxCode": "BG",
            "CPI": cpi,
            "Size": "300",
        }

        headers = {
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
        }

        try:
            response = requests.post(
                self._safaricom_get_qr_code_endpoint(),
                json=payload,
                headers=headers,
                timeout=TIMEOUT,
            )
            result = response.json()
        except (requests.exceptions.RequestException, ValueError) as e:
            return {"error": e}

        qr_code = result.get("QRCode")
        if not qr_code:
            return {"error": result.get("errorMessage", self.env._("No QR Code in response (status %s)", response.status_code))}

        return {"transaction_id": ref_no, "qr_code_img": f"data:image/png;base64,{qr_code}"}

    def _init_payment_method(self):
        if self.payment_provider != "safaricom":
            return super()._init_payment_method()

        return {
            "safaricom_payment_type": self.safaricom_payment_type,
        }

    def _start_payment(self, amount: float, currency, extra_args: dict) -> dict:
        if self.payment_provider != "safaricom":
            return super()._start_payment(amount, currency, extra_args)

        if self.safaricom_payment_type == "mpesa_express":
            return self._safaricom_mpesa_express_payment(amount, extra_args)
        return self._safaricom_generate_qr_code(amount, extra_args)
