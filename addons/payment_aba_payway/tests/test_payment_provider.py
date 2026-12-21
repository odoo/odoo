# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.exceptions import ValidationError
from odoo.fields import Command
from odoo.tests import tagged

from odoo.addons.payment_aba_payway import const
from odoo.addons.payment_aba_payway.tests.common import AbaPaywayCommon


@tagged("post_install", "-at_install")
class TestPaymentProvider(AbaPaywayCommon):
    def test_not_available_for_unsupported_currencies(self):
        """Test that the provider is not available for unsupported currencies."""
        available_providers = self.env["payment.provider"]._find_available_providers(
            self.company_id, self.partner.id, self.amount, currency_id=self.env.ref("base.AFN").id
        )
        self.assertNotIn(self.provider, available_providers)

    def test_khr_amounts_have_no_decimals(self):
        """Test that KHR amounts have no decimals, unlike what ISO 4217 specifies."""
        self.assertEqual(self.provider._get_currency_decimals(self.currency), 0)

    def test_unsupported_currency_cannot_be_selected(self):
        """Test that selecting a currency not supported by ABA PayWay is prevented."""
        with self.assertRaises(ValidationError):
            self.provider.available_currency_ids = [Command.set(self.env.ref("base.AFN").ids)]

    def test_empty_currencies_cannot_be_selected(self):
        """Test that unselecting all currencies, which means all currencies, is prevented."""
        with self.assertRaises(ValidationError):
            self.provider.available_currency_ids = [Command.clear()]

    def test_signature_calculation_for_outgoing_data(self):
        """Test that the calculated signature matches the expected signature for outgoing data."""
        calculated_signature = self.provider._aba_payway_calculate_signature(
            {
                "req_time": "20260923120000",
                "merchant_id": self.provider.aba_payway_merchant_id,
                "tran_id": self.reference,
                "payment_option": const.PAYMENT_METHODS_MAPPING["card"],
                "amount": "2213",
                "currency": self.currency.name,
                "return_url": "https://example.com/payment/aba_payway/webhook",
                "skip_success_page": 1,
                "continue_success_url": "https://example.com/payment/status",
                "payment_gate": "0",  # Not signed
                "lifetime": 3,
            },
            keys=const.SIGNATURE_KEYS["purchase"],
        )
        self.assertEqual(
            calculated_signature,
            "iJyspOZl8VszQKQuJNpveegvn/IlsSfirGjriZeRtreE4lGU4N0rqltGlCwBEXvoiVm7GJSZ9gD4/"
            "8XymYUBpA==",
        )

    def test_signature_calculation_for_webhook_data(self):
        """Test that the calculated signature matches the expected signature for webhook data."""
        calculated_signature = self.provider._aba_payway_calculate_signature(
            self.webhook_data, keys=sorted(self.webhook_data)
        )
        self.assertEqual(calculated_signature, self.webhook_signature)
