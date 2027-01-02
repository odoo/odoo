from odoo.addons.payment.tests.common import PaymentCommon


class FlittCommon(PaymentCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        cls.flitt = cls._prepare_provider(
            "flitt",
            update_values={"flitt_merchant_id": "1549901", "flitt_payment_key": "test"},
        )
        cls.provider = cls.flitt
        cls.payment_method = cls.env.ref("payment_flitt.payment_method_card")
        cls.payment_method_id = cls.payment_method.id
        cls.payment_method_code = cls.payment_method.code
        cls.currency = cls._enable_currency("GEL")
        cls.amount = 10.2

        cls.payment_data = {
            "order_id": cls.reference,
            "payment_id": 1041125701,
            "order_status": "approved",
            "response_status": "success",
            "response_description": "",
            "amount": "1020",
            "currency": "GEL",
            "card_type": "MasterCard",
            "reversal_amount": "0",
        }
        cls.refund_data = {
            "order_id": cls.reference,
            "reverse_status": "approved",
            "response_status": "success",
            "reversal_amount": "1020",
            "transaction_id": "2314896553",
        }
