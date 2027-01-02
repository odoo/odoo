# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import datetime, timedelta
from unittest.mock import patch
from urllib.parse import urljoin

from freezegun import freeze_time

from odoo import Command
from odoo.addons.account.tests.test_account_move_send import TestAccountMoveSendCommon
from odoo.exceptions import UserError
from odoo.tests import tagged
from odoo.tests.common import HttpCase

CALL_API_METHOD = 'odoo.addons.l10n_tw_edi_ecpay.models.account_move.call_ecpay_api'


@tagged('post_install_l10n', 'post_install', '-at_install')
class L10nTWITestEdi(TestAccountMoveSendCommon, HttpCase):

    _test_user_groups = None  # FIXME list needed groups

    @classmethod
    @TestAccountMoveSendCommon.setup_country('tw')
    def setUpClass(cls):
        super().setUpClass()
        cls.company_data['company'].write({
            'l10n_tw_edi_ecpay_staging_mode': True,
            'l10n_tw_edi_ecpay_merchant_id': '1234',
            'l10n_tw_edi_ecpay_hashkey': 'aaBBccDDeeFFggHH',
            'l10n_tw_edi_ecpay_hashIV': 'bbCCDDeeFFggHHaa',
            'phone': '+886 123 456 781',
        })
        cls.partner_a.write({
            'phone': '+886 123 456 789',
            'street': 'street七美',
            'city': '中正區',
            'state_id': cls.env.ref('base.state_tw_tpc').id,
            'country_id': cls.env.ref('base.tw').id,
        })
        cls.partner_b.write({
            'phone': '+886 123 456 789',
            'vat': '24153791',
            'email': 'partner_b@example.com',
            'street': 'street七美',
            'city': '信義區',
            'state_id': cls.env.ref('base.state_tw_klc').id,
            'country_id': cls.env.ref('base.tw').id,
        })
        # We can reuse this invoice for the flow tests.
        cls.basic_invoice = cls.init_invoice(
            'out_invoice', partner=cls.partner_a, products=cls.product_a, taxes=cls.tax_sale_a,
        )
        cls.basic_invoice.action_post()
        cls.basic_invoice_b2b = cls.init_invoice(
            'out_invoice', partner=cls.partner_b, products=cls.product_a,
        )
        cls.basic_invoice_b2b.action_post()

    def test_paper_copy_follows_the_customer_of_the_invoice(self):
        self.partner_b.l10n_tw_edi_require_paper_format = True
        invoice = self.init_invoice('out_invoice', partner=self.partner_a, products=self.product_a)
        for partner in (self.partner_b, self.partner_a):
            invoice.partner_id = partner
            self.assertEqual(
                invoice.l10n_tw_edi_is_print, partner.l10n_tw_edi_require_paper_format
            )

    def test_new_address_keeps_paper_copy_of_its_parent(self):
        self.partner_a.l10n_tw_edi_require_paper_format = True
        address = self.env['res.partner'].create({
            'name': "Invoice Address",
            'parent_id': self.partner_a.id,
            'type': 'invoice',
        })
        self.assertTrue(address.l10n_tw_edi_require_paper_format)

    def test_phone_country_code_is_replaced_in_all_formats(self):
        for phone in ('+886 912 345 678', '+886912345678', '+886-912-345-678', '+886 0912345678'):
            self.assertEqual(
                self.env['account.move']._reformat_phone_number(phone), '0912345678', phone,
            )

    def test_01_can_generate_file(self):
        """
        Simply test that with a valid configuration, we can generate the file.
        """
        with patch(CALL_API_METHOD, new=self._test_01_mock):
            json_data = self.basic_invoice._l10n_tw_edi_generate_invoice_json()
        self.assertTrue(json_data)
        self.assertNotIn("InvoiceRemark", json_data)

        # Validate the customer data
        self.assertEqual(json_data.get("MerchantID"), "1234")
        self.assertEqual(json_data.get("CustomerName"), "partner_a")
        self.assertEqual(json_data.get("CustomerEmail"), "partner_a@tsointsoin")
        self.assertEqual(json_data.get("CustomerPhone"), "0123456789")
        self.assertEqual(json_data.get("SalesAmount"), 1050.0)
        self.assertEqual(json_data.get("CustomerAddr"), "street七美, 中正區 台北市, Taiwan")

        self.basic_invoice.write({'ref': 'Test Reference'})
        json_data_with_ref = self.basic_invoice._l10n_tw_edi_generate_invoice_json()
        self.assertEqual(json_data_with_ref.get("InvoiceRemark"), "Test Reference")

    @freeze_time("2025-01-06 15:00:00")
    def test_02_basic_submission(self):
        """
        This tests the most basic flow: an invoice is successfully sent to the ECpay platform, and then pass validation.
        """
        send_and_print = self.create_send_and_print(self.basic_invoice)
        with patch(CALL_API_METHOD, new=self._test_02_mock):
            send_and_print.action_send_and_print()

        # Now that the invoice has been sent successfully, we assert that some info have been saved correctly.
        self.assertRecordValues(
            self.basic_invoice,
            [{
                'l10n_tw_edi_ecpay_invoice_id': 'AB11100099',
                'l10n_tw_edi_invoice_create_date': datetime.strptime('2025-01-06 15:00:00', '%Y-%m-%d %H:%M:%S'),
                'l10n_tw_edi_state': 'valid',
            }]
        )

        self.assertTrue(self.basic_invoice.l10n_tw_edi_file)

    def test_03_failed_submission(self):
        """
        This test will test a flow that fails when sending the invoice to the ECpay platform, an UserError to be raised
        """
        send_and_print = self.create_send_and_print(self.basic_invoice)
        with patch(CALL_API_METHOD, new=self._test_03_mock):
            with self.assertRaises(UserError):
                send_and_print.action_send_and_print()

    @freeze_time("2025-01-06 15:00:00")
    def test_04_invalid_invoice(self):
        """
        This tests the flow of invalidating an invoice that has already been sent to the ECpay platform.
        """
        send_and_print = self.create_send_and_print(self.basic_invoice)
        with patch(CALL_API_METHOD, new=self._test_04_mock):
            send_and_print.action_send_and_print()
            wizard_vals = {'journal_id': self.basic_invoice.journal_id.id, 'reason': 'refund'}
            wizard_reverse = self.env['account.move.reversal']\
                .with_context(active_ids=self.basic_invoice.id, active_model='account.move').create(wizard_vals)
            wizard_reverse.reverse_moves(is_modify=True)
        self.assertEqual(self.basic_invoice.l10n_tw_edi_state, 'invalid')

    @freeze_time("2025-01-06 15:00:00")
    def test_05_refund_invoice(self):
        """
        This tests the flow of refunding an invoice that has already been sent to the ECpay platform with an offline
        agreement type.
        And make sure that the credit note is created with the correct fields and values from the wizard
        """
        send_and_print = self.create_send_and_print(self.basic_invoice)
        with patch(CALL_API_METHOD, new=self._test_05_mock):
            send_and_print.action_send_and_print()
            wizard_vals = {
                'journal_id': self.basic_invoice.journal_id.id,
                'l10n_tw_edi_refund_agreement_type': 'offline',
                'l10n_tw_edi_allowance_notify_way': 'email',
                'reason': 'refund',
            }
            wizard_reverse = self.env['account.move.reversal']\
                .with_context(active_ids=self.basic_invoice.id, active_model='account.move').create(wizard_vals)
            wizard_reverse.reverse_moves(is_modify=False)
            credit_note = wizard_reverse.new_move_ids
            credit_note.action_post()
            send_and_print_credit_note = self.create_send_and_print(credit_note)
            send_and_print_credit_note.action_send_and_print()
        self.assertRecordValues(
            credit_note,
            [{
                'reversed_entry_id': self.basic_invoice.id,
                'l10n_tw_edi_refund_agreement_type': 'offline',
                'l10n_tw_edi_refund_invoice_number': '20250106000000021',
                'l10n_tw_edi_refund_state': 'agreed',
                'l10n_tw_edi_ecpay_invoice_id': 'AB11100099',
                'l10n_tw_edi_invoice_create_date': datetime(2025, 1, 6, 15, 0, 0),
            }]
        )

    @freeze_time("2025-01-06 15:00:00")
    def test_06_refund_invoice_agreed_invoice_allowance(self):
        """
        This tests the flow of refunding an invoice that has already been sent to the ECpay platform with an online
        agreement type including the flow that customer agreeing to the invoice allowance.
        And make sure that the credit note is created with the correct fields and values from the wizard
        """
        send_and_print = self.create_send_and_print(self.basic_invoice)
        with patch(CALL_API_METHOD, new=self._test_06_mock):
            send_and_print.action_send_and_print()
            wizard_vals = {
                'journal_id': self.basic_invoice.journal_id.id,
                'l10n_tw_edi_refund_agreement_type': 'online',
                'l10n_tw_edi_allowance_notify_way': 'email',
                'reason': 'refund',
            }
            wizard_reverse = self.env['account.move.reversal']\
                .with_context(active_ids=self.basic_invoice.id, active_model='account.move').create(wizard_vals)
            wizard_reverse.reverse_moves(is_modify=False)
            credit_note = wizard_reverse.new_move_ids
            credit_note.action_post()
            send_and_print_credit_note = self.create_send_and_print(credit_note)
            send_and_print_credit_note.action_send_and_print()
        self.assertRecordValues(
            credit_note,
            [{
                'reversed_entry_id': self.basic_invoice.id,
                'l10n_tw_edi_refund_agreement_type': 'online',
                'l10n_tw_edi_refund_invoice_number': '20250106000000021',
                'l10n_tw_edi_refund_state': 'to_be_agreed',
                'l10n_tw_edi_ecpay_invoice_id': 'AB11100099',
                'l10n_tw_edi_invoice_create_date': datetime(2025, 1, 6, 15, 0, 0),
            }]
        )

        # test the step that the customer agrees invoice allowance
        api_url = urljoin(
            credit_note.get_base_url(),
            f"/invoice/ecpay/agreed_invoice_allowance/{credit_note.id}?access_token={credit_note._portal_ensure_token()}")
        response = self.url_open(
            api_url,
            data={"RtnCode": "1"}
        )
        self.assertEqual(response.status_code, 200)
        self.assertRecordValues(
            credit_note,
            [{
                'l10n_tw_edi_refund_invoice_number': '20250106000000021',
                'l10n_tw_edi_refund_state': 'agreed',
            }]
        )

    def test_07_fail_data_validation(self):
        """
        This tests the data validation when trying to send to the ECpay platform.
        """
        # the partner is considered b2b if it has a valid tax id else b2c
        test_partner = self.env['res.partner'].create({
            'name': 'Test Partner',
            'phone': '+886 123 456 789',
            'street': 'street七美',
            'city': '中正區',
            'state_id': self.env.ref('base.state_tw_tpc').id,
            'vat': '00501503',
            'country_id': self.env.ref('base.tw').id,
        })

        # the partner's phone number is invalid
        test_partner.phone = '123+456+789'
        invoice_c = self.init_invoice(
            'out_invoice', partner=test_partner, products=self.product_a, taxes=self.tax_sale_a,
        )
        invoice_c.action_post()
        send_and_print = self.create_send_and_print(invoice_c)
        with self.assertRaises(UserError):
            send_and_print.action_send_and_print()
        # the invoice type is invalid
        test_partner.phone = '+886 123 456 789'
        invoice_d = self.init_invoice(
            'out_invoice', partner=test_partner, products=self.product_a, taxes=self.tax_sale_a,
        )
        invoice_d.l10n_tw_edi_invoice_type = '08'
        invoice_d.action_post()
        send_and_print = self.create_send_and_print(invoice_d)
        with self.assertRaises(UserError):
            send_and_print.action_send_and_print()

    def test_08_invoice_with_downpayment(self):
        """Ensure downpayment with -ve quantity is normalized for ECPay JSON."""
        invoice = self.init_invoice(
            'out_invoice', partner=self.partner_a, products=self.product_a, taxes=self.tax_sale_a,
        )
        invoice.write({
            "invoice_line_ids": [
                Command.create({
                    "name": "Downpayment",
                    "price_unit": 10.0,
                    "quantity": -1.0,
                    "tax_ids": self.tax_sale_a,
                }),
            ],
        })
        invoice.action_post()

        self.assertListEqual(
            invoice._l10n_tw_edi_generate_invoice_json()['Items'],
            [
                {
                    'ItemSeq': 1,
                    'ItemName': 'product_a',
                    'ItemCount': 1.0,
                    'ItemWord': 'Units',
                    'ItemPrice': 1000.0,
                    'ItemTaxType': '1',
                    'ItemAmount': 1000.0,
                    'ItemRemark': "商品單位: Units"
                },
                {
                    'ItemSeq': 2,
                    'ItemName': 'Downpayment',
                    'ItemCount': 1.0,
                    'ItemWord': False,
                    'ItemPrice': -10.0,
                    'ItemTaxType': '1',
                    'ItemAmount': -10.0,
                    'ItemRemark': ""
                },
            ],
        )

    def test_08b_downpayment_tax_amount_matches_invoice(self):
        """
        This test ensures the json and the amount on the invoice matches, as well as checking the
        output of the numbers are what will appear on the ECPay page
        Two cases:
        case 1 to check for invoice and ECPay tax mismatch
        case 2 to check for whether the values generated by the code
        is what ECPays expects
        """
        self.ensure_installed('sale')
        self.env.user.group_ids = [Command.link(self.env.ref('sales_team.group_sale_salesman').id)]
        cases = [
            {
                "down_payment_amounts": [330.0, 230.0],
                "remaining_amount": 1000,
                "expected_tax": 50.0 - 17.0 - 12.0,
            },
            {
                "down_payment_amounts": [330.0],
                "remaining_amount": 1000,
                "expected_tax": 50.0 - 17.0,
            },
        ]
        for case in cases:
            down_payment_amounts = case["down_payment_amounts"]
            remaining_amount = case["remaining_amount"]
            expected_tax = case["expected_tax"]
            with self.subTest(down_payment_amounts=down_payment_amounts, remaining_amount=remaining_amount):
                sale_order = self.env['sale.order'].create({  # noqa: OLS03001
                    'partner_id': self.partner_b.id,
                    'order_line': [self._prepare_order_line(product_id=self.product_a.id, price_unit=remaining_amount, tax_ids=self.tax_sale_a)],
                })
                sale_order.action_confirm()
                for net_amount in down_payment_amounts:
                    gross_amount = net_amount * (1 + self.tax_sale_a.amount / 100)
                    wizard = self.env['sale.advance.payment.inv'].with_context(  # noqa: OLS03001
                        active_model='sale.order', active_ids=sale_order.ids,
                    ).create({'advance_payment_method': 'downpayment', 'amount': gross_amount})
                    down_payment_invoice = self.env['account.move'].browse(wizard.create_invoices()['res_id'])
                    down_payment_invoice.action_post()
                invoice = sale_order._create_invoices(final=True)
                invoice.action_post()
                json_data = invoice._l10n_tw_edi_generate_invoice_json()
                self.assertEqual(json_data["TaxAmount"], expected_tax)
                self.assertEqual(json_data["TaxAmount"], invoice.amount_tax)
                self.assertEqual(
                    sum(item["ItemTax"] for item in json_data["Items"]),
                    json_data["TaxAmount"],
                )

    def test_08c_b2b_tax_amount_matches_invoice_with_two_taxes(self):
        """Two lines with distinct taxes round per tax on the invoice, payload must be the same"""
        invoice = self._create_invoice(
            partner_id=self.partner_b.id,
            invoice_line_ids=[
                self._prepare_invoice_line(name="line a", price_unit=12.0, tax_ids=self.tax_sale_a),
                self._prepare_invoice_line(name="line b", price_unit=12.0, tax_ids=self.tax_sale_b),
            ],
            post=True,
        )
        json_data = invoice._l10n_tw_edi_generate_invoice_json()
        self.assertEqual(json_data["TaxAmount"], invoice.amount_tax)

    def test_09_refund_invoice_with_payment(self):
        """
        This tests the flow of refunding an invoice that has the payment has been registered and
        has already been sent to the ECpay platform with an offline agreement type.
        Make sure that the credit note is created with the correct fields and values from the wizard
        and the credit note is successfully sent to the ECpay platform
        """
        send_and_print = self.create_send_and_print(self.basic_invoice)
        with patch(CALL_API_METHOD, new=self._test_09_mock):
            basic_invoice_json = self.basic_invoice._l10n_tw_edi_generate_invoice_json()
            send_and_print.action_send_and_print()
            # register payment
            self.env['account.payment.register'].with_context(active_model='account.move', active_ids=self.basic_invoice.ids).create({
                'amount': self.basic_invoice.amount_total,
            })._create_payments()
            self.assertEqual(self.basic_invoice.payment_state, self.env['account.move']._get_invoice_in_payment_state())
            # create credit note
            wizard_vals = {
                'journal_id': self.basic_invoice.journal_id.id,
                'l10n_tw_edi_refund_agreement_type': 'offline',
                'l10n_tw_edi_allowance_notify_way': 'email',
                'reason': 'refund',
            }
            wizard_reverse = self.env['account.move.reversal']\
                .with_context(active_ids=self.basic_invoice.id, active_model='account.move').create(wizard_vals)
            wizard_reverse.reverse_moves(is_modify=False)
            credit_note = wizard_reverse.new_move_ids
            credit_note.action_post()
            credit_note_json = credit_note._l10n_tw_edi_generate_issue_allowance_json()
            # Ensure that the sale amount on invoice json and the allowance amount on credit note json are the same
            self.assertEqual(basic_invoice_json.get('SalesAmount'), credit_note_json.get('AllowanceAmount'))
            send_and_print_credit_note = self.create_send_and_print(credit_note)
            send_and_print_credit_note.action_send_and_print()
        self.assertRecordValues(
            credit_note,
            [{
                'reversed_entry_id': self.basic_invoice.id,
                'l10n_tw_edi_refund_agreement_type': 'offline',
                'l10n_tw_edi_refund_invoice_number': '20250106000000021',
                'l10n_tw_edi_refund_state': 'agreed',
                'l10n_tw_edi_ecpay_invoice_id': 'AB11100099',
                'l10n_tw_edi_invoice_create_date': datetime(2025, 1, 6, 15, 0, 0),
            }]
        )

    @freeze_time("2025-01-06 15:00:00")
    def test_10_basic_submission_b2b_partner_created(self):
        """
        This tests the following flow for B2B invoices: a buyer is created, then an invoice is successfully sent
        to the ECpay platform, and then pass validation.
        """
        self.buyer_calls = []
        send_and_print = self.create_send_and_print(self.basic_invoice_b2b)
        with patch(CALL_API_METHOD, new=self._test_10_mock):
            send_and_print.action_send_and_print()

        # An unknown buyer must be created once the update reported it does not exist.
        self.assertEqual(len(self.buyer_calls), 1)
        self.assertEqual(self.buyer_calls[0]["Action"], "Add")

        # Now that the invoice has been sent successfully, we assert that some info have been saved correctly.
        self.assertRecordValues(
            self.basic_invoice_b2b,
            [{
                'l10n_tw_edi_ecpay_invoice_id': 'AB11100099',
                'l10n_tw_edi_invoice_create_date': datetime.strptime('2025-01-06 15:00:00', '%Y-%m-%d %H:%M:%S'),
                'l10n_tw_edi_state': 'valid',
            }]
        )

        self.assertTrue(self.basic_invoice_b2b.l10n_tw_edi_file)

    @freeze_time("2025-01-06 15:00:00")
    def test_11_basic_submission_b2b_partner_exists(self):
        """
        This tests the following flow for B2B invoices: the buyer already exists, so its data is updated, then an
        invoice is successfully sent to the ECpay platform, and then pass validation.
        """
        self.buyer_calls = []
        self.partner_b.ref = "CUST-0042"
        send_and_print = self.create_send_and_print(self.basic_invoice_b2b)
        with patch(CALL_API_METHOD, new=self._test_11_mock):
            send_and_print.action_send_and_print()

        # An existing buyer must be updated, so that the data edited in Odoo is reflected on Ecpay.
        self.assertEqual(len(self.buyer_calls), 1)
        self.assertEqual(self.buyer_calls[0]["Identifier"], self.partner_b.vat)
        self.assertEqual(self.buyer_calls[0]["CustomerNumber"], "CUST-0042")
        # The invoice is addressed to the company itself, so there is no person in charge to send.
        self.assertNotIn("SalesName", self.buyer_calls[0])

        # Now that the invoice has been sent successfully, we assert that some info have been saved correctly.
        self.assertRecordValues(
            self.basic_invoice_b2b,
            [{
                'l10n_tw_edi_ecpay_invoice_id': 'AB11100099',
                'l10n_tw_edi_invoice_create_date': datetime.strptime('2025-01-06 15:00:00', '%Y-%m-%d %H:%M:%S'),
                'l10n_tw_edi_state': 'valid',
            }]
        )

        self.assertTrue(self.basic_invoice_b2b.l10n_tw_edi_file)

    @freeze_time("2025-01-06 15:00:00")
    def test_11_basic_submission_b2b_child_contact(self):
        """
        This tests that when a B2B invoice is addressed to a contact of the company, the company data is sent for the
        buyer while the contact data is only used as the contact information.
        """
        self.buyer_calls = []
        self.partner_b.ref = "CUST-0042"
        contact = self.env['res.partner'].create({
            'name': 'partner_b contact',
            'parent_id': self.partner_b.id,
            'type': 'invoice',
            'email': 'contact@example.com',
            'phone': '+886 987 654 321',
            'ref': 'CONTACT-0001',
            'street': 'street八德',
            'city': '中正區',
            'state_id': self.env.ref('base.state_tw_tpc').id,
            'country_id': self.env.ref('base.tw').id,
        })
        invoice = self.init_invoice('out_invoice', partner=contact, products=self.product_a, post=True)
        send_and_print = self.create_send_and_print(invoice)
        with patch(CALL_API_METHOD, new=self._test_11_mock):
            send_and_print.action_send_and_print()

        self.assertEqual(len(self.buyer_calls), 1)
        buyer_data = self.buyer_calls[0]
        self.assertEqual(buyer_data["Identifier"], self.partner_b.vat)
        self.assertEqual(buyer_data["CompanyName"], self.partner_b.name)
        self.assertEqual(buyer_data["EmailAddress"], self.partner_b.email)
        self.assertEqual(buyer_data["TelephoneNumber"], "0123456789")
        self.assertEqual(buyer_data["Address"], self.partner_b.address_inline)
        self.assertEqual(buyer_data["ContactAddress"], contact.address_inline)
        self.assertEqual(buyer_data["CustomerNumber"], "CUST-0042")
        self.assertEqual(buyer_data["SalesName"], contact.name)

    @freeze_time("2025-01-06 15:00:00")
    def test_12_basic_submission_b2b_partner_creation_failed(self):
        """
        This tests the following flow for B2B invoices: creating the buyer failed, invoice should not be created.
        """
        send_and_print = self.create_send_and_print(self.basic_invoice_b2b)
        with patch(CALL_API_METHOD, new=self._test_12_mock):
            with self.assertRaisesRegex(UserError, "B2B營業人資料新增失敗"):
                send_and_print.action_send_and_print()

    @freeze_time("2025-01-13 15:00:00")
    def test_13_b2b_refund_upload_deadline_restriction(self):
        """Test B2B Refund compliance with ECPay's upload deadline restriction.

        Context:
        - Government Rule: Allowances must be uploaded within 7 days of creation.
        - ECPay Restriction: The API rejects allowances where 'AllowanceDate' is older
          than 6 days from the current upload time.

        Scenario:
        We simulate a refund for an ECPay-submitted invoice created 7 days ago.
        We verify that 'AllowanceDate' is OMITTED from the JSON payload.
        By omitting it, ECPay defaults the date to 'Now', ensuring the request
        passes validation regardless of the gap. (not covered here)
        """
        seven_days_ago = datetime.now() - timedelta(days=7)
        invoice = self.init_invoice("out_invoice", partner=self.partner_b, products=self.product_a, taxes=self.tax_sale_a)
        invoice.write({
            "invoice_date": seven_days_ago.date(),
            "l10n_tw_edi_invoice_create_date": seven_days_ago,
            "l10n_tw_edi_ecpay_invoice_id": "AB11100099"  # simulate it was already sent
        })
        invoice.action_post()

        wizard_vals = {
            "journal_id": invoice.journal_id.id,
            "reason": "Refund 7 days later",
            "l10n_tw_edi_refund_agreement_type": "offline",
        }
        wizard = self.env["account.move.reversal"].with_context(
            active_ids=invoice.ids,
            active_model="account.move"
        ).create(wizard_vals)
        wizard.reverse_moves()
        credit_note = wizard.new_move_ids
        credit_note.action_post()

        json_data = credit_note._l10n_tw_edi_generate_issue_allowance_json()
        self.assertNotIn("AllowanceDate", json_data,
            "B2B Allowances should not include AllowanceDate to avoid >6 day limit errors."
        )

    @freeze_time("2026-01-05 18:00:00")
    def test_14_tw_datetime_conversion(self):
        """Test that datetime conversion to TW timezone works correctly.

        Scenario:
        An invoice is created and send to ecpay at "2026-01-05 18:00:00" UTC.
        In TW timezone, this corresponds to "2026-01-06 02:00:00" (UTC+8).

        Ensure the convert_utc_time_to_tw_time function works to convert the 'InvoiceDate' in the allowance JSON to TW date
        """
        invoice = self.init_invoice("out_invoice", partner=self.partner_a, products=self.product_a, taxes=self.tax_sale_a)
        invoice.write({
            "l10n_tw_edi_invoice_create_date": datetime(2026, 1, 5, 18, 0, 0),
            "l10n_tw_edi_ecpay_invoice_id": "AB11100099"  # simulate it was already sent
        })
        invoice.action_post()

        wizard_vals = {
            "journal_id": invoice.journal_id.id,
            "reason": "Refund",
            "l10n_tw_edi_refund_agreement_type": "offline",
        }
        wizard = self.env["account.move.reversal"].with_context(
            active_ids=invoice.ids,
            active_model="account.move"
        ).create(wizard_vals)
        wizard.reverse_moves()
        credit_note = wizard.new_move_ids
        credit_note.action_post()

        json_data = credit_note._l10n_tw_edi_generate_issue_allowance_json()
        self.assertEqual(json_data.get("InvoiceDate"), "2026-01-06")

    @freeze_time("2025-01-06 15:00:00")
    def test_15_basic_submission_b2b_batch(self):
        """
        This tests that when sending several B2B invoices at once, the buyer is synced once per contact instead of
        once per invoice.
        """
        self.buyer_calls = []
        contact = self.env['res.partner'].create({
            'name': 'partner_b contact',
            'parent_id': self.partner_b.id,
            'email': 'contact@example.com',
        })
        invoices = self.basic_invoice_b2b
        for partner in (self.partner_b, contact):
            invoices += self.init_invoice('out_invoice', partner=partner, products=self.product_a, post=True)
        with patch(CALL_API_METHOD, new=self._test_11_mock):
            self.env['account.move.send']._generate_and_send_invoices(invoices)

        # The two invoices of the company share the same buyer, the contact has its own one.
        self.assertEqual(len(self.buyer_calls), 2)
        self.assertEqual(sorted(call.get("SalesName", "") for call in self.buyer_calls), ["", contact.name])

    @freeze_time("2025-01-06 15:00:00")
    def test_16_b2b_buyer_reference_too_long(self):
        """
        This tests that a customer reference longer than what Ecpay accepts is not sent, so it does not block the
        invoicing.
        """
        self.buyer_calls = []
        self.partner_b.ref = "CUSTOMER-REFERENCE-0042"
        send_and_print = self.create_send_and_print(self.basic_invoice_b2b)
        with patch(CALL_API_METHOD, new=self._test_11_mock):
            send_and_print.action_send_and_print()

        self.assertEqual(len(self.buyer_calls), 1)
        self.assertNotIn("CustomerNumber", self.buyer_calls[0])
        self.assertEqual(self.basic_invoice_b2b.l10n_tw_edi_state, 'valid')

    @freeze_time("2025-01-06 15:00:00")
    def test_17_b2b_buyer_email_required(self):
        """
        This tests that a B2B invoice requires an email on the company or, failing that, on the invoiced contact.
        """
        self.partner_b.email = False
        send_and_print = self.create_send_and_print(self.basic_invoice_b2b)
        with self.assertRaisesRegex(UserError, "Please fill in the company email for B2B Ecpay invoice creation."):
            send_and_print.action_send_and_print()

        # The email of the invoiced contact is used when the company has none.
        self.buyer_calls = []
        contact = self.env['res.partner'].create({
            'name': 'partner_b contact',
            'parent_id': self.partner_b.id,
            'email': 'contact@example.com',
        })
        invoice = self.init_invoice('out_invoice', partner=contact, products=self.product_a, post=True)
        send_and_print = self.create_send_and_print(invoice)
        with patch(CALL_API_METHOD, new=self._test_11_mock):
            send_and_print.action_send_and_print()

        self.assertEqual(self.buyer_calls[0]["EmailAddress"], contact.email)
        self.assertEqual(invoice.l10n_tw_edi_state, 'valid')

    @freeze_time("2025-01-06 15:00:00")
    def test_18_b2b_buyer_reference_refused(self):
        """
        This tests that when Ecpay refuses the customer reference, the user is asked to fix the reference instead of
        getting the raw Ecpay error.
        """
        self.partner_b.ref = "CUST-0042"
        for rtn_code in (6160054, 6160056):
            with self.subTest(rtn_code=rtn_code):
                send_and_print = self.create_send_and_print(self.basic_invoice_b2b)
                with (
                    patch(CALL_API_METHOD, new=self._test_18_mock(rtn_code)),
                    self.assertRaisesRegex(UserError, "already used by another customer on Ecpay"),
                ):
                    send_and_print.action_send_and_print()

    # -------------------------------------------------------------------------
    # Patched methods
    # -------------------------------------------------------------------------
    def _test_01_mock(self, endpoint, params, company_id, is_b2b=False):
        if endpoint == "/GetCompanyNameByTaxID":
            return {
                "RtnCode": 1,
                "CompanyName": "Test Company",
            }
        else:
            raise UserError('Unexpected endpoint called during a test: %s with params %s.' % (endpoint, params))

    def _test_02_mock(self, endpoint, json_data, company_id, is_b2b=False):
        if endpoint == "/Issue":
            return {
                "RtnCode": 1,
                "RtnMsg": "Success",
                "InvoiceNo": "AB11100099",
                "InvoiceDate": "2025-01-06 23:00:00",
                "RandomNumber": "6868"
            }
        elif endpoint == "/GetIssue":
            return {
                "RtnCode": 1,
                "RtnMsg": "Success",
                "IIS_Sales_Amount": self.basic_invoice.amount_total,
                "IIS_Invalid_Status": "0",
                "IIS_Issue_Status": "1",
                "IIS_Relate_Number": "20250106000000020",
                "IIS_Remain_Allowance_Amt": 0,
            }
        elif endpoint == "/GetCompanyNameByTaxID":
            return {
                "RtnCode": 1,
                "CompanyName": "Test Company",
            }
        else:
            raise UserError('Unexpected endpoint called during a test: %s with params %s.' % (endpoint, json_data))

    def _test_03_mock(self, endpoint, params, company_id, is_b2b=False):
        if endpoint == "/Issue":
            return {
                "RtnCode": 0,
                "RtnMsg": "Error",
            }
        else:
            raise UserError('Unexpected endpoint called during a test: %s with params %s.' % (endpoint, params))

    def _test_04_mock(self, endpoint, params, company_id, is_b2b=False):
        if endpoint == "/Issue":
            return {
                "RtnCode": 1,
                "RtnMsg": "Success",
                "InvoiceNo": "AB11100099",
                "InvoiceDate": "2025-01-06 23:00:00",
                "RandomNumber": "6868"
            }
        elif endpoint == "/GetIssue":
            return_data = {
                "RtnCode": 1,
                "RtnMsg": "Success",
                "IIS_Sales_Amount": self.basic_invoice.amount_total,
                "IIS_Invalid_Status": "1" if self.basic_invoice.l10n_tw_edi_invalidate_reason else "0",
                "IIS_Issue_Status": "1",
                "IIS_Relate_Number": "20250106000000020",
                "IIS_Remain_Allowance_Amt": 0,
            }
            return return_data
        elif endpoint == "/Invalid":
            return {
                "RtnCode": 1,
                "RtnMsg": "Success",
                "InvoiceNo": "AB11100099"
            }
        elif endpoint == "/GetCompanyNameByTaxID":
            return {
                "RtnCode": 1,
                "CompanyName": "Test Company",
            }
        else:
            raise UserError('Unexpected endpoint called during a test: %s with params %s.' % (endpoint, params))

    def _test_05_mock(self, endpoint, params, company_id, is_b2b=False):
        if endpoint == "/Issue":
            return {
                "RtnCode": 1,
                "RtnMsg": "Success",
                "InvoiceNo": "AB11100099",
                "InvoiceDate": "2025-01-06 23:00:00",
                "RandomNumber": "6868"
            }
        elif endpoint == "/GetIssue":
            return_data = {
                "RtnCode": 1,
                "RtnMsg": "Success",
                "IIS_Sales_Amount": self.basic_invoice.amount_total,
                "IIS_Invalid_Status": "0",
                "IIS_Issue_Status": "1",
                "IIS_Relate_Number": "20250106000000020",
                "IIS_Remain_Allowance_Amt": 0,
            }
            return return_data
        elif endpoint == "/Allowance":
            return {
                "RtnCode": 1,
                "RtnMsg": "Success",
                "IA_Allow_No": "20250106000000021",
                "IA_Invoice_No": "AB11100099",
                "IA_Date": "2025-01-06 23:00:00",
                "IA_Remain_Allowance_Amt": 0,
            }
        elif endpoint == "/GetCompanyNameByTaxID":
            return {
                "RtnCode": 1,
                "CompanyName": "Test Company",
            }
        else:
            raise UserError('Unexpected endpoint called during a test: %s with params %s.' % (endpoint, params))

    def _test_06_mock(self, endpoint, params, company_id, is_b2b=False):
        if endpoint == "/Issue":
            return {
                "RtnCode": 1,
                "RtnMsg": "Success",
                "InvoiceNo": "AB11100099",
                "InvoiceDate": "2025-01-06 23:00:00",
                "RandomNumber": "6868"
            }
        elif endpoint == "/GetIssue":
            return_data = {
                "RtnCode": 1,
                "RtnMsg": "Success",
                "IIS_Sales_Amount": self.basic_invoice.amount_total,
                "IIS_Invalid_Status": "0",
                "IIS_Issue_Status": "1",
                "IIS_Relate_Number": "20250106000000020",
                "IIS_Remain_Allowance_Amt": 0,
            }
            return return_data
        elif endpoint == "/AllowanceByCollegiate":
            return {
                "RtnCode": 1,
                "RtnMsg": "Success",
                "IA_Allow_No": "20250106000000021",
                "IA_Invoice_No": "AB11100099",
                "IA_Date": "2025-01-06 23:00:00",
                "IA_Remain_Allowance_Amt": 0,
            }
        elif endpoint == "/GetCompanyNameByTaxID":
            return {
                "RtnCode": 1,
                "CompanyName": "Test Company",
            }
        else:
            raise UserError('Unexpected endpoint called during a test: %s with params %s.' % (endpoint, params))

    def _test_09_mock(self, endpoint, params, company_id, is_b2b=False):
        if endpoint == "/Issue":
            return {
                "RtnCode": 1,
                "RtnMsg": "Success",
                "InvoiceNo": "AB11100099",
                "InvoiceDate": "2025-01-06 23:00:00",
                "RandomNumber": "6868"
            }
        elif endpoint == "/GetIssue":
            return_data = {
                "RtnCode": 1,
                "RtnMsg": "Success",
                "IIS_Sales_Amount": self.basic_invoice.amount_total,
                "IIS_Invalid_Status": "0",
                "IIS_Issue_Status": "1",
                "IIS_Relate_Number": "20250106000000020",
                "IIS_Remain_Allowance_Amt": 0,
            }
            return return_data
        elif endpoint == "/Allowance":
            return {
                "RtnCode": 1,
                "RtnMsg": "Success",
                "IA_Allow_No": "20250106000000021",
                "IA_Invoice_No": "AB11100099",
                "IA_Date": "2025-01-06 23:00:00",
                "IA_Remain_Allowance_Amt": 0,
            }
        elif endpoint == "/GetCompanyNameByTaxID":
            return {
                "RtnCode": 1,
                "CompanyName": "Test Company",
            }
        else:
            raise UserError('Unexpected endpoint called during a test: %s with params %s.' % (endpoint, params))

    def _test_10_mock(self, endpoint, json_data, company_id, is_b2b=False):
        if endpoint == "/Issue":
            return {
                "RtnCode": 1,
                "RtnMsg": "Success",
                "InvoiceNumber": "AB11100099",
                "RandomNumber": "6868"
            }
        elif endpoint == "/GetIssue":
            return {
                "RtnCode": 1,
                "RtnMsg": "Success",
                "RtnData": {
                    "RelateNumber": "20250106000000020",
                    "SalesAmount": self.basic_invoice_b2b.amount_total,
                    "Issue_Status": "1",
                    "Invalid_Status": "0",
                },
            }
        elif endpoint == "/GetCompanyNameByTaxID":
            return {
                "RtnCode": 1,
                "CompanyName": "Test Company",
            }
        elif endpoint == "/MaintainMerchantCustomerData":
            if json_data["Action"] == "Update":
                return {
                    "RtnCode": 6160050,
                    "RtnMsg": "B2B營業人資料+資料不存在",
                }
            self.buyer_calls.append(json_data)
            return {
                "RtnCode": 1,
                "RtnMsg": "新增成功",
            }
        else:
            raise UserError('Unexpected endpoint called during a test: %s with params %s.' % (endpoint, json_data))

    def _test_11_mock(self, endpoint, json_data, company_id, is_b2b=False):
        if endpoint == "/Issue":
            return {
                "RtnCode": 1,
                "RtnMsg": "Success",
                "InvoiceNumber": "AB11100099",
                "RandomNumber": "6868"
            }
        elif endpoint == "/GetIssue":
            return {
                "RtnCode": 1,
                "RtnMsg": "Success",
                "RtnData": {
                    "RelateNumber": "20250106000000020",
                    "SalesAmount": self.basic_invoice_b2b.amount_total,
                    "Issue_Status": "1",
                    "Invalid_Status": "0",
                },
            }
        elif endpoint == "/GetCompanyNameByTaxID":
            return {
                "RtnCode": 1,
                "CompanyName": "Test Company",
            }
        elif endpoint == "/MaintainMerchantCustomerData":
            if json_data["Action"] != "Update":
                raise UserError('An existing buyer must be updated, not created.')
            self.buyer_calls.append(json_data)
            return {
                "RtnCode": 1,
                "RtnMsg": "更新成功",
            }
        else:
            raise UserError('Unexpected endpoint called during a test: %s with params %s.' % (endpoint, json_data))

    def _test_12_mock(self, endpoint, json_data, company_id, is_b2b=False):
        if endpoint == "/MaintainMerchantCustomerData":
            # The buyer is unknown, so it is created, but the creation fails.
            if json_data["Action"] == "Update":
                return {
                    "RtnCode": 6160050,
                    "RtnMsg": "B2B營業人資料+資料不存在",
                }
            return {
                "RtnCode": 6160051,
                "RtnMsg": "B2B營業人資料新增失敗",
            }
        else:
            raise UserError('Unexpected endpoint called during a test: %s with params %s.' % (endpoint, json_data))

    def _test_18_mock(self, rtn_code):
        def mock(endpoint, json_data, company_id, is_b2b=False):
            if endpoint == "/MaintainMerchantCustomerData":
                return {"RtnCode": rtn_code, "RtnMsg": "Customer number error"}
            raise UserError('Unexpected endpoint called during a test: %s with params %s.' % (endpoint, json_data))
        return mock
