# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.tests import tagged

from odoo.addons.payment_sslcommerz.tests.common import SSLCommerzCommon


@tagged("post_install", "-at_install")
class TestPaymentProvider(SSLCommerzCommon):
    def test_signature_calculation_for_incoming_data(self):
        """Test that the signature is calculated from the signed fields and the store password."""
        calculated_signature = self.sslcommerz._sslcommerz_calculate_signature(self.payment_data)
        self.assertEqual(calculated_signature, "f96870aac050566489ae1c51d8f6e873")
