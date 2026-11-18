# Part of Odoo. See LICENSE file for full copyright and licensing details.

from unittest.mock import patch
from zoneinfo import ZoneInfo

from odoo.tests import tagged
from odoo.tools import urls

from odoo.addons.payment_ecpay import const
from odoo.addons.payment_ecpay.tests.common import EcpayCommon


@tagged("post_install", "-at_install")
class TestPaymentTransaction(EcpayCommon):
    def test_reference_uses_only_alphanumeric_chars(self):
        """The computed reference must be alphanumeric."""
        reference = self.env["payment.transaction"]._compute_reference(provider_code="ecpay")
        self.assertRegex(reference, r"^[a-zA-Z0-9]+$")

    def test_reference_length_is_at_most_20_chars(self):
        """The computed reference must be at most 20 characters long."""
        reference = self.env["payment.transaction"]._compute_reference(provider_code="ecpay")
        self.assertTrue(len(reference) <= 20)

    def test_no_item_missing_from_rendering_values(self):
        """Test that the rendered values are conform to the transaction fields."""
        # Create a transaction with known values
        localhost_url = "http://127.0.0.1:8069"
        self.env["ir.config_parameter"].sudo().set_str("web.base.url", localhost_url)

        tx = self._create_transaction(
            "redirect", payment_method_id=self.provider._get_pm_from_code("card").id
        )
        # The ignored payment methods are computed from the mapping
        all_payment_methods = {
            item for methods in const.PAYMENT_METHODS_MAPPING.values() for item in methods
        }
        ignored_payment_methods = "#".join(
            all_payment_methods.difference(const.PAYMENT_METHODS_MAPPING[tx.payment_method_code])
        )
        expected_url_params = {
            "MerchantID": self.provider.ecpay_merchant_id,
            "MerchantTradeNo": tx.reference,
            "MerchantTradeDate": (
                tx.create_date
                .replace(tzinfo=ZoneInfo("UTC"))
                .astimezone(ZoneInfo("Asia/Taipei"))
                .strftime("%Y/%m/%d %H:%M:%S")
            ),
            "PaymentType": "aio",
            "TotalAmount": int(tx.amount),
            "TradeDesc": "ECPay from Odoo",
            "ItemName": tx.reference,
            "ReturnURL": urls.urljoin(localhost_url, const.WEBHOOK_ROUTE),
            "ChoosePayment": "ALL",
            "EncryptType": "1",
            "ClientBackURL": urls.urljoin(localhost_url, const.PAYMENT_RETURN_ROUTE),
            "OrderResultURL": urls.urljoin(localhost_url, const.PAYMENT_RETURN_ROUTE),
            "IgnorePayment": ignored_payment_methods,
            "Language": "ENG",
        }
        # The CheckMacValue must be computed using the provider's method
        expected_url_params["CheckMacValue"] = tx.provider_id._ecpay_calculate_signature(
            expected_url_params
        )
        expected_values = {
            "api_url": "https://payment-stage.ecpay.com.tw/Cashier/AioCheckOut/V5",
            "url_params": expected_url_params,
        }
        self.maxDiff = None
        self.assertDictEqual(tx._get_specific_rendering_values(None), expected_values)

    def test_rendering_values_include_language_for_simplified_chinese(self):
        self.env["res.lang"]._activate_lang("zh_CN")
        tx = self._create_transaction(
            "redirect", payment_method_id=self.provider._get_pm_from_code("card").id
        )
        rendering_values = tx.with_context(lang="zh_CN")._get_specific_rendering_values(None)
        self.assertEqual(rendering_values["url_params"].get("Language"), "CHI")

    def test_rendering_values_omit_language_for_traditional_chinese(self):
        self.env["res.lang"]._activate_lang("zh_TW")
        tx = self._create_transaction(
            "redirect", payment_method_id=self.provider._get_pm_from_code("card").id
        )
        rendering_values = tx.with_context(lang="zh_TW")._get_specific_rendering_values(None)
        self.assertNotIn("Language", rendering_values["url_params"])

    def test_extract_reference_finds_reference(self):
        """Test that the transaction reference is found in the payment data."""
        tx = self._create_transaction("redirect")
        reference = self.env["payment.transaction"]._extract_reference(
            "ecpay", self.payment_result_data
        )
        self.assertEqual(tx.reference, reference)

    def test_extract_amount_data_returns_amount_and_currency(self):
        """Test that the amount and currency are returned from the payment data."""
        tx = self._create_transaction("redirect")
        amount_data = tx._extract_amount_data(self.payment_result_data)
        self.assertDictEqual(
            amount_data, {"amount": tx.amount, "currency_code": tx.currency_id.name}
        )

    def test_apply_updates_confirms_transaction(self):
        """Test that the transaction state is set to 'done' on successful payment."""
        tx = self._create_transaction("redirect")
        tx.with_context(payment_safe_write=True)._apply_updates(self.payment_result_data)
        self.assertEqual(tx.state, "done")

    def test_apply_updates_sets_provider_reference(self):
        """Test that the provider reference is updated from the payment data."""
        tx = self._create_transaction("redirect")
        tx.with_context(payment_safe_write=True)._apply_updates(self.payment_result_data)
        self.assertEqual(tx.provider_reference, self.payment_result_data["TradeNo"])

    def test_apply_updates_sets_payment_method(self):
        """Test that the payment method is updated from the payment data."""
        tx = self._create_transaction("redirect")
        tx.with_context(payment_safe_write=True)._apply_updates(self.payment_result_data)
        self.assertEqual(tx.payment_method_id, self.env.ref("payment_ecpay.payment_method_ipass_money"))

    def test_item_name_lists_items_with_quantities(self):
        """Test that the item name lists the items separated by `#`, with their quantity."""
        PaymentTransaction = self.env.registry["payment.transaction"]
        tx = self._create_transaction(flow="redirect", amount=38.5)
        line_items = {
            "chair": {"name": "Chair", "description": "", "quantity": 2, "total": 23.0},
            "desk": {"name": "Desk #2", "description": "", "quantity": 1, "total": 10.0},
            "fabric": {"name": "Fabric", "description": "", "quantity": 1.5, "total": 5.5},
        }
        with patch.object(PaymentTransaction, "_get_line_items", return_value=line_items):
            item_name = tx._ecpay_prepare_item_name()
        self.assertEqual(item_name, "2 x Chair#Desk 2#1.5 x Fabric")

    def _assert_reference_as_item_name(self, tx, line_items):
        PaymentTransaction = self.env.registry["payment.transaction"]
        with patch.object(PaymentTransaction, "_get_line_items", return_value=line_items):
            self.assertEqual(tx._ecpay_prepare_item_name(), tx.reference)

    def test_reference_as_item_name_when_too_long(self):
        """Test that the reference is sent when the item names exceed the accepted length."""
        tx = self._create_transaction(flow="redirect", amount=10.0)
        self._assert_reference_as_item_name(
            tx, {"line": {"name": "A" * 401, "description": "", "quantity": 1, "total": 10.0}}
        )

    def test_reference_as_item_name_with_negative_line(self):
        """Test that the reference is sent when a line item is negative."""
        tx = self._create_transaction(flow="redirect", amount=15.0)
        self._assert_reference_as_item_name(
            tx,
            {
                "line": {"name": "Desk", "description": "", "quantity": 1, "total": 20.0},
                "discount": {"name": "Promo", "description": "", "quantity": 1, "total": -5.0},
            },
        )

    def test_reference_as_item_name_for_partial_payment(self):
        """Test that the reference is sent when the items do not add up to the amount."""
        tx = self._create_transaction(flow="redirect", amount=15.0)
        self._assert_reference_as_item_name(
            tx, {"line": {"name": "Desk", "description": "", "quantity": 1, "total": 20.0}}
        )

    def test_reference_as_item_name_without_line_items(self):
        """Test that the reference is sent when there are no line items."""
        tx = self._create_transaction(flow="redirect", amount=15.0)
        self._assert_reference_as_item_name(tx, {})
