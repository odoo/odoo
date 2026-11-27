from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from odoo.addons.payment.tests.common import PaymentCommon


class QiCardCommon(PaymentCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        cls.private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        public_key = cls.private_key.public_key().public_bytes(
            serialization.Encoding.PEM,
            serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        cls.qicard = cls._prepare_provider(
            "qicard",
            update_values={
                "qicard_username": "mock-username",
                "qicard_password": "mock-password",
                "qicard_terminal_id": "mock-terminal-id",
                "qicard_webhook_public_key": public_key.decode(),
            },
        )
        cls.provider = cls.qicard
        cls.payment_method = cls.env.ref("payment_qicard.payment_method_card")
        cls.payment_method_id = cls.payment_method.id
        cls.payment_method_code = cls.payment_method.code
        cls.currency = cls._enable_currency("IQD")
        cls.amount = 3000.0

        cls.payment_id = "f2bb43a8-488a-4281-977b-5b3418fc3c67"
        cls.payment_data = {
            "requestId": "4256ab83-de74-450f-b442-8fb995458243",
            "paymentId": cls.payment_id,
            "status": "SUCCESS",
            "canceled": False,
            "amount": cls.amount,
            "currency": "IQD",
            "creationDate": "2025-02-26T17:13:51",
            "details": {"paymentSystem": "MASTER_CARD", "maskedPan": "521372******8582"},
        }
