from odoo import Command, fields
from odoo.tests.common import TransactionCase, tagged
from datetime import timedelta
from odoo.exceptions import ValidationError


@tagged("-at_install", "post_install")
class TestAccountPaymentPromise(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company

        cls.partner = cls.env["res.partner"].create(
            {
                "name": "Promise Test Customer",
            },
        )
        cls.income_account = cls.env["account.account"].search(
            [
                ("account_type", "=", "income"),
                ("company_ids", "in", cls.company.id),
            ],
            limit=1,
        )

    def _create_posted_invoice(self, amount):
        """Create a posted invoice."""
        invoice = self.env["account.move"].create(
            {
                "move_type": "out_invoice",
                "partner_id": self.partner.id,
                "invoice_date": fields.Date.today(),
                "invoice_line_ids": [
                    Command.create(
                        {
                            "name": "Test Product",
                            "quantity": 1,
                            "price_unit": amount,
                            "account_id": self.income_account.id,
                        },
                    ),
                ],
            },
        )
        invoice.action_post()
        return invoice

    def _register_payment(self, invoice, amount=None):
        """Register a payment and reconcile it with the invoice."""
        wizard_values = {
            "payment_date": fields.Date.today(),
        }

        if amount is not None:
            wizard_values["amount"] = amount

        payment_wizard = (
            self.env["account.payment.register"]
            .with_context(
                active_model="account.move",
                active_ids=invoice.ids,
            )
            .create(wizard_values)
        )

        return payment_wizard.action_create_payments()

    def _create_promise(self, invoice, amount, date_promised=None):
        """Create a payment promise for the invoice."""
        return self.env["account.payment.promise"].create(
            {
                "partner_id": self.partner.id,
                "invoice_ids": [Command.set(invoice.ids)],
                "amount": amount,
                "currency_id": self.company.currency_id.id,
                "promised_currency_id": invoice.currency_id.id,
                "promised_amount_currency": amount,
                "date_promised": date_promised or fields.Date.today(),
                "collector_id": self.env.user.id,
                "company_id": self.company.id,
            },
        )

    def test_promise_kept_when_customer_pays_all(self):
        invoice = self._create_posted_invoice(10000)

        promise = self._create_promise(
            invoice,
            10000,
            date_promised=fields.Date.today() - timedelta(days=3),
        )

        # full payment
        self._register_payment(invoice, 10000)

        promise._cron_check_promise_status()

        self.assertEqual(promise.state, "kept")

    def test_promise_partially_tept_when_customer_pays_some(self):
        invoice = self._create_posted_invoice(10000)

        promise = self._create_promise(
            invoice,
            10000,
            date_promised=fields.Date.today() - timedelta(days=3),
        )

        # some payment
        self._register_payment(invoice, 5000)

        promise._cron_check_promise_status()

        self.assertEqual(promise.state, "partially_kept")

    def test_promise_broken_when_not_paid_and_broken_promise_creates_one_todo(self):
        invoice = self._create_posted_invoice(10000)

        promise = self._create_promise(
            invoice,
            10000,
            date_promised=fields.Date.today() - timedelta(days=3),
        )

        promise._cron_check_promise_status()

        # no payment
        self.assertEqual(promise.state, "broken")

        # check for exactly one todo
        activities = self.env["mail.activity"].search(
            [
                ("res_model", "=", "account.move"),
                ("res_id", "=", invoice.id),
                (
                    "activity_type_id",
                    "=",
                    self.env.ref("mail.mail_activity_data_todo").id,
                ),
            ],
        )

        self.assertEqual(len(activities), 1)

    def test_customer_reliability(self):
        invoice = self._create_posted_invoice(10000)

        # four open promise
        for _ in range(4):
            promise = self._create_promise(
                invoice,
                1500,
                date_promised=fields.Date.today() - timedelta(days=3),
            )
            self._register_payment(invoice, 1500)
            promise._cron_check_promise_status()

        # one broken promise
        promise = self._create_promise(
            invoice,
            1500,
            date_promised=fields.Date.today() - timedelta(days=3),
        )
        promise._cron_check_promise_status()

        # 4 open 1 broken => reliability should be 80 percent
        self.assertEqual(promise.partner_id.promise_reliability * 100, 80)

    def test_single_todo_on_simultanous_cron_call(self):
        invoice = self._create_posted_invoice(10000)

        promise = self._create_promise(
            invoice,
            1500,
            date_promised=fields.Date.today() - timedelta(days=3),
        )

        promise._cron_check_promise_status()
        promise._cron_check_promise_status()

        activities = self.env["mail.activity"].search(
            [
                ("res_model", "=", "account.move"),
                ("res_id", "=", invoice.id),
                (
                    "activity_type_id",
                    "=",
                    self.env.ref("mail.mail_activity_data_todo").id,
                ),
            ],
        )

        self.assertEqual(len(activities), 1)

    def test_record_new_promise_when_open_promise_on_invoice(self):
        invoice = self._create_posted_invoice(10000)

        wizard = self.env["account.payment.promise.wizard"].create(
            {
                "invoice_ids": [Command.set(invoice.ids)],
                "promised_amount_currency": 1500,
                "promised_currency_id": invoice.currency_id.id,
                "amount": 1500,
                "date_promised": fields.Date.today(),
            },
        )
        wizard.action_confirm()

        second_wizard = self.env["account.payment.promise.wizard"].create(
            {
                "invoice_ids": [Command.set(invoice.ids)],
                "promised_amount_currency": 1500,
                "promised_currency_id": invoice.currency_id.id,
                "amount": 1500,
                "date_promised": fields.Date.today(),
            },
        )

        with self.assertRaises(ValidationError):
            second_wizard.action_confirm()
