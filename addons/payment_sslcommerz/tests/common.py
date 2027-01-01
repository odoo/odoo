# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.addons.payment.tests.common import PaymentCommon


class SSLCommerzCommon(PaymentCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.sslcommerz = cls._prepare_provider(
            "sslcommerz",
            update_values={
                "sslcommerz_store_id": "test_store",
                "sslcommerz_store_password": "test_password",
            },
        )
        cls.provider = cls.sslcommerz

        cls.payment_data = {
            "tran_id": cls.reference,
            "status": "VALID",
            "val_id": "260101012345",
            "bank_tran_id": "230101012345",
            "currency_amount": cls.amount,
            "currency_type": cls.currency.name,
            "verify_key": "status,tran_id,val_id",
        }
        cls.payment_data["verify_sign"] = cls.sslcommerz._sslcommerz_calculate_signature(
            cls.payment_data
        )
