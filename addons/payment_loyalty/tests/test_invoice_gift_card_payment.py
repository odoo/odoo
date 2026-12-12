# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.exceptions import UserError, ValidationError
from odoo.tests import tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon


@tagged("-at_install", "post_install")
class TestInvoiceGiftCardPayment(AccountTestInvoicingCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        bank_journal = cls.company_data["default_journal_bank"]
        provider = (
            cls
            .env["payment.provider"]
            .sudo()
            .search([("code", "=", "gift_card"), ("company_id", "=", cls.env.company.id)])
        )
        provider.journal_id = bank_journal
        cls.gift_card_method_line = bank_journal.inbound_payment_method_line_ids.filtered(
            lambda line: line.payment_provider_id == provider
        )
        program = (
            cls
            .env["loyalty.program"]
            .sudo()
            .create({"name": "Gift Cards", "program_type": "gift_card"})
        )
        cls.gift_card = (
            cls
            .env["loyalty.card"]
            .sudo()
            .create({"program_id": program.id, "code": "GIFT-100", "points": 100})
        )
        cls.invoice = cls._create_gift_card_invoice(partner=cls.partner_a)

    @classmethod
    def _create_gift_card_invoice(cls, partner):
        return cls._create_invoice(
            partner_id=partner,
            invoice_line_ids=[cls._prepare_invoice_line(price_unit=200)],
            post=True,
        )

    def _create_wizard(self, invoices, code="GIFT-100"):
        return (
            self
            .env["account.payment.register"]
            .with_context(active_model="account.move", active_ids=invoices.ids)
            .create({
                "journal_id": self.gift_card_method_line.journal_id.id,
                "payment_method_line_id": self.gift_card_method_line.id,
                "gift_card_code": code,
            })
        )

    def test_gift_card_code_caps_amount_to_card_balance(self):
        wizard = self._create_wizard(self.invoice)
        self.assertEqual(wizard.amount, 100)

    def test_gift_card_payment_debits_gift_card(self):
        self._create_wizard(self.invoice)._create_payments()
        self.assertEqual(self.gift_card.points, 0)

    def test_gift_card_payment_creates_one_payment(self):
        # The gift card transaction must reuse the wizard payment, not create its own
        self._create_wizard(self.invoice)._create_payments()
        payment_count = self.env["account.payment"].search_count([
            ("invoice_ids", "in", self.invoice.ids)
        ])
        self.assertEqual(payment_count, 1)

    def test_gift_card_payment_refund_credits_gift_card_back(self):
        payment = self._create_wizard(self.invoice)._create_payments()
        payment.payment_transaction_id.action_refund()
        self.assertEqual(self.gift_card.points, 100)

    def test_replayed_gift_card_refund_does_not_credit_gift_card_twice(self):
        payment = self._create_wizard(self.invoice)._create_payments()
        refund_tx = payment.payment_transaction_id._refund()
        refund_tx._process_gift_card_update("done")
        self.assertEqual(self.gift_card.points, 100)

    def test_amount_above_gift_card_balance_is_refused(self):
        wizard = self._create_wizard(self.invoice)
        wizard.amount = 150
        with self.assertRaisesRegex(ValidationError, "only has"):
            wizard._create_payments()

    def test_gift_card_without_balance_is_refused(self):
        self.gift_card.points = 0
        wizard = self._create_wizard(self.invoice)
        with self.assertRaisesRegex(ValidationError, "no balance left"):
            wizard._create_payments()

    def test_unknown_gift_card_code_is_refused(self):
        wizard = self._create_wizard(self.invoice, code="UNKNOWN")
        with self.assertRaisesRegex(UserError, "No valid gift card"):
            wizard._create_payments()

    def test_gift_card_cannot_pay_invoices_of_several_partners(self):
        # The code field is hidden in this mode; payments would be created without debiting a card
        invoices = self.invoice + self._create_gift_card_invoice(partner=self.partner_b)
        wizard = self._create_wizard(invoices)
        with self.assertRaisesRegex(UserError, "one at a time"):
            wizard._create_payments()


@tagged("-at_install", "post_install")
class TestInvoiceEWalletPayment(AccountTestInvoicingCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        bank_journal = cls.company_data["default_journal_bank"]
        provider = (
            cls
            .env["payment.provider"]
            .sudo()
            .search([("code", "=", "ewallet"), ("company_id", "=", cls.env.company.id)])
        )
        provider.journal_id = bank_journal
        cls.ewallet_method_line = bank_journal.inbound_payment_method_line_ids.filtered(
            lambda line: line.payment_provider_id == provider
        )
        cls.program = (
            cls
            .env["loyalty.program"]
            .sudo()
            .create({"name": "eWallets", "program_type": "ewallet"})
        )
        cls.empty_ewallet = cls._create_ewallet(points=0)
        cls.ewallet = cls._create_ewallet(points=100)
        cls.invoice = cls._create_invoice(
            partner_id=cls.partner_a,
            invoice_line_ids=[cls._prepare_invoice_line(price_unit=200)],
            post=True,
        )

    @classmethod
    def _create_ewallet(cls, points, partner=None):
        return (
            cls
            .env["loyalty.card"]
            .sudo()
            .create({
                "program_id": cls.program.id,
                "partner_id": (partner or cls.partner_a).id,
                "points": points,
            })
        )

    def _create_wizard(self):
        return (
            self
            .env["account.payment.register"]
            .with_context(active_model="account.move", active_ids=self.invoice.ids)
            .create({
                "journal_id": self.ewallet_method_line.journal_id.id,
                "payment_method_line_id": self.ewallet_method_line.id,
            })
        )

    def test_ewallet_defaults_to_first_ewallet_with_balance(self):
        wizard = self._create_wizard()
        self.assertEqual(wizard.loyalty_card_id, self.ewallet)

    def test_ewallet_caps_amount_to_ewallet_balance(self):
        wizard = self._create_wizard()
        self.assertEqual(wizard.amount, 100)

    def test_ewallet_keeps_amount_due_below_ewallet_balance(self):
        self.ewallet.points = 500
        wizard = self._create_wizard()
        self.assertEqual(wizard.amount, self.invoice.amount_residual)

    def test_ewallet_payment_debits_ewallet(self):
        self._create_wizard()._create_payments()
        self.assertEqual(self.ewallet.points, 0)

    def test_ewallet_of_company_contact_is_offered_to_staff(self):
        # Unlike the customers in the portal, the staff choose which eWallet of the company pays
        contact = self.env["res.partner"].create({
            "name": "Contact",
            "parent_id": self.partner_a.id,
        })
        contact_ewallet = self._create_ewallet(points=50, partner=contact)
        self.assertIn(contact_ewallet, self._create_wizard().available_ewallet_ids)

    def test_ewallet_payment_without_ewallet_is_refused(self):
        self.ewallet.points = 0
        wizard = self._create_wizard()
        with self.assertRaisesRegex(UserError, "no eWallet"):
            wizard._create_payments()
