# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import Command
from odoo.exceptions import ValidationError
from odoo.tests import JsonRpcException, tagged
from odoo.tools import mute_logger

from odoo.addons.account.tests.common import (
    AccountTestInvoicingCommon,
    AccountTestInvoicingHttpCommon,
)
from odoo.addons.payment_loyalty.tests.common import publish_loyalty_provider


class InvoicePortalPaymentCommon(AccountTestInvoicingCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.gift_card_provider = publish_loyalty_provider(cls.env, "gift_card", cls.env.company)
        cls.ewallet_provider = publish_loyalty_provider(cls.env, "ewallet", cls.env.company)
        bank_journal = cls.company_data["default_journal_bank"]
        (cls.gift_card_provider + cls.ewallet_provider).sudo().journal_id = bank_journal
        gift_card_program, ewallet_program = (
            cls
            .env["loyalty.program"]
            .sudo()
            .create([
                {"name": "Gift Cards", "program_type": "gift_card"},
                {"name": "eWallets", "program_type": "ewallet"},
            ])
        )
        cls.gift_card = (
            cls
            .env["loyalty.card"]
            .sudo()
            .create({"program_id": gift_card_program.id, "code": "GIFT-100", "points": 100})
        )
        cls.ewallet = (
            cls
            .env["loyalty.card"]
            .sudo()
            .create({
                "program_id": ewallet_program.id,
                "partner_id": cls.partner_a.id,
                "points": 300,
            })
        )
        cls.invoice = cls._create_invoice(
            partner_id=cls.partner_a,
            invoice_line_ids=[cls._prepare_invoice_line(price_unit=200)],
            post=True,
        )


@tagged("-at_install", "post_install")
class TestInvoicePortalPayment(InvoicePortalPaymentCommon):
    def _create_draft_transaction(self, provider):
        return self.env["payment.transaction"].create({
            "provider_id": provider.id,
            "payment_method_id": provider.payment_method_ids[:1].id,
            "reference": f"{self.invoice.name}-{provider.code}",
            "amount": self.invoice.amount_residual,
            "currency_id": self.invoice.currency_id.id,
            "partner_id": self.partner_a.id,
            "operation": "online_direct",
            "invoice_ids": [Command.set(self.invoice.ids)],
        })

    def _pay_with_gift_card(self):
        tx = self._create_draft_transaction(self.gift_card_provider)
        tx._pay_with_loyalty_card(self.gift_card)
        return tx

    def test_gift_card_below_invoice_amount_partially_pays_invoice(self):
        self._pay_with_gift_card()
        self.assertEqual(self.invoice.amount_residual, 100)

    def test_ewallet_above_invoice_amount_pays_whole_invoice(self):
        tx = self._create_draft_transaction(self.ewallet_provider)
        tx._pay_with_loyalty_card(self.ewallet)
        self.assertEqual(self.invoice.amount_residual, 0)

    def test_ewallet_payment_debits_only_invoice_amount(self):
        tx = self._create_draft_transaction(self.ewallet_provider)
        tx._pay_with_loyalty_card(self.ewallet)
        self.assertEqual(self.ewallet.points, 100)

    def test_ewallet_cannot_pay_gift_card_transaction(self):
        tx = self._create_draft_transaction(self.gift_card_provider)
        with self.assertRaisesRegex(ValidationError, "can't pay this transaction"):
            tx._pay_with_loyalty_card(self.ewallet)

    def test_paid_transaction_cannot_debit_card_again(self):
        tx = self._pay_with_gift_card()
        with self.assertRaisesRegex(ValidationError, "can't pay this transaction"):
            tx._pay_with_loyalty_card(self.gift_card)


@tagged("-at_install", "post_install")
class TestInvoicePortalPaymentHttp(InvoicePortalPaymentCommon, AccountTestInvoicingHttpCommon):
    def _create_transaction_as_visitor(self, provider):
        """Create the transaction through the invoice route to monitor it in the visitor session."""
        processing_values = self.make_jsonrpc_request(
            f"/invoice/transaction/{self.invoice.id}",
            {
                "access_token": self.invoice._portal_ensure_token(),
                "provider_id": provider.id,
                "payment_method_id": provider.payment_method_ids[:1].id,
                "token_id": None,
                "amount": self.invoice.amount_residual,
                "flow": "direct",
                "tokenization_requested": False,
                "landing_route": self.invoice.get_portal_url(),
            },
        )
        return processing_values["reference"]

    @mute_logger("odoo.http")
    def test_public_visitor_cannot_spend_ewallet(self):
        reference = self._create_transaction_as_visitor(self.ewallet_provider)
        with self.assertRaises(JsonRpcException, msg="odoo.exceptions.ValidationError"):
            self.make_jsonrpc_request(
                "/payment/loyalty/pay", {"reference": reference, "ewallet_id": self.ewallet.id}
            )

    @mute_logger("odoo.http")
    def test_transaction_of_another_session_cannot_be_paid(self):
        self._create_transaction_as_visitor(self.gift_card_provider)
        other_tx = self.env["payment.transaction"].create({
            "provider_id": self.gift_card_provider.id,
            "payment_method_id": self.gift_card_provider.payment_method_ids[:1].id,
            "reference": "OTHER-TX",
            "amount": 50,
            "currency_id": self.invoice.currency_id.id,
            "partner_id": self.partner_a.id,
            "operation": "online_direct",
            "invoice_ids": [Command.set(self.invoice.ids)],
        })
        with self.assertRaises(JsonRpcException, msg="odoo.exceptions.ValidationError"):
            self.make_jsonrpc_request(
                "/payment/loyalty/pay",
                {"reference": other_tx.reference, "gift_card_code": "GIFT-100"},
            )

    def test_visitor_pays_invoice_with_gift_card_code(self):
        reference = self._create_transaction_as_visitor(self.gift_card_provider)
        self.make_jsonrpc_request(
            "/payment/loyalty/pay", {"reference": reference, "gift_card_code": "GIFT-100"}
        )
        self.gift_card.invalidate_recordset(["points"])
        self.assertEqual(self.gift_card.points, 0)


@tagged("-at_install", "post_install")
class TestInvoicePortalPaymentUi(InvoicePortalPaymentCommon, AccountTestInvoicingHttpCommon):
    def test_gift_card_code_entered_in_portal_debits_gift_card(self):
        self.start_tour(
            self.invoice.get_portal_url(), "payment_loyalty.invoice_gift_card_payment", login=None
        )
        self.gift_card.invalidate_recordset(["points"])
        self.assertEqual(self.gift_card.points, 0)
