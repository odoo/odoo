from odoo import Command, fields
from odoo.exceptions import UserError
from odoo.tests import Form, freeze_time
from odoo.tools import SQL


class TestTaxableSupplyDateWithLockDatesMixin:
    """ Tests of the taxable supply date used as tax point, see `_is_taxable_supply_date_used`.

    To combine with `AccountTestInvoicingCommon` in a test class of each localization using it, whose
    `setUpClass` is decorated with `setup_country`.
    """
    allow_inherited_tests_method = True
    other_currency_code = None  # to set per country, must differ from the company currency
    accounting_date_from_taxable_supply_date = True  # see `_is_accounting_date_from_taxable_supply_date`

    @classmethod
    def setUpClass(cls):
        cls.startClassPatcher(freeze_time('2025-06-23'))
        super().setUpClass()
        cls.other_currency = cls.setup_other_currency(cls.other_currency_code, rates=[
            ('2026-06-01', 1),
            ('2026-06-02', 2),
            ('2026-06-03', 3)])
        company_id = cls.company_data['company']
        company_id.purchase_lock_date = fields.Date.from_string('2025-04-30')
        company_id.tax_lock_date = fields.Date.from_string('2025-03-31')

    def check_invoice_dates(self, move_type, post, invoice_date, taxable_supply_date, expected_accounting_date, is_banner_expected):
        # data creation
        tax = self.tax_sale_a if move_type in self.env['account.move'].get_sale_types() else self.tax_purchase_a

        move_form = Form(self.env['account.move'].with_context(default_move_type=move_type))
        move_form.invoice_date = invoice_date
        move_form.partner_id = self.partner_a
        with move_form.invoice_line_ids.new() as line_form:
            line_form.name = "test line"
            line_form.price_unit = 1
            line_form.tax_ids.add(tax)
        # set even when empty, as some localizations fill it by default
        move_form.taxable_supply_date = taxable_supply_date and fields.Date.from_string(taxable_supply_date)

        move = move_form.save()
        if post:
            move.action_post()

        # assertion
        self.assertEqual(move.date, fields.Date.from_string(expected_accounting_date), "Accounting date should have been %s" % expected_accounting_date)
        if is_banner_expected:
            self.assertTrue(move.tax_lock_date_message)
        else:
            self.assertFalse(move.tax_lock_date_message)

    def _check_invoice_dates_apart(self):
        """ The accounting date of an invoice doesn't depend on its taxable supply date. """
        for move_type in ['out_invoice', 'out_refund']:
            for post, invoice_date, taxable_supply_date, expected_accounting_date, is_banner_expected in (
                (False, '2025-05-05', None, '2025-05-05', False),
                (True, '2025-05-05', None, '2025-05-05', False),
                (False, '2025-03-03', None, '2025-03-03', True),
                (True, '2025-03-03', None, '2025-06-23', False),
                # The taxable supply date is in a locked tax period.
                (False, '2025-05-05', '2025-03-20', '2025-05-05', True),
                (False, '2025-03-03', '2025-03-20', '2025-03-03', True),
                (False, '2025-05-05', '2025-05-15', '2025-05-05', False),
                (True, '2025-05-05', '2025-05-15', '2025-05-05', False),
                (False, '2025-03-03', '2025-05-15', '2025-03-03', True),
                # The accounting date is still moved out of the locked tax period on posting, even with a taxable supply
                # date in an open one.
                (True, '2025-03-03', '2025-05-15', '2025-06-23', False),
            ):
                with self.subTest(move_type=move_type, post=post, invoice_date=invoice_date, taxable_supply_date=taxable_supply_date):
                    self.check_invoice_dates(move_type, post, invoice_date, taxable_supply_date, expected_accounting_date, is_banner_expected)

    def _check_bill_dates_apart(self):
        """ The accounting date of a bill doesn't depend on its taxable supply date. """
        for move_type in ['in_invoice', 'in_refund']:
            for post, invoice_date, taxable_supply_date, is_banner_expected in (
                (False, '2025-05-05', None, False),
                (True, '2025-05-05', None, False),
                (False, '2025-03-03', None, False),
                (True, '2025-03-03', None, False),
                # The taxable supply date is in a locked tax period.
                (False, '2025-05-05', '2025-03-20', True),
                (False, '2025-03-03', '2025-03-20', True),
                (False, '2025-05-05', '2025-05-15', False),
                (True, '2025-05-05', '2025-05-15', False),
                (False, '2025-03-03', '2025-05-15', False),
                (True, '2025-03-03', '2025-05-15', False),
            ):
                with self.subTest(move_type=move_type, post=post, invoice_date=invoice_date, taxable_supply_date=taxable_supply_date):
                    self.check_invoice_dates(move_type, post, invoice_date, taxable_supply_date, '2025-05-31', is_banner_expected)

    def test_invoice_taxable_supply_date_with_lock_dates(self):
        if not self.accounting_date_from_taxable_supply_date:
            self._check_invoice_dates_apart()
            return
        for move_type in ['out_invoice', 'out_refund']:
            for post, invoice_date, taxable_supply_date, expected_accounting_date, is_banner_expected in (
                (False, '2025-05-05', None, '2025-05-05', False),
                (True, '2025-05-05', None, '2025-05-05', False),
                (False, '2025-03-03', None, '2025-03-03', True),
                (True, '2025-03-03', None, '2025-06-23', False),
                (False, '2025-05-05', '2025-03-20', '2025-03-20', True),
                (False, '2025-03-03', '2025-03-20', '2025-03-20', True),
                (False, '2025-05-05', '2025-05-15', '2025-05-15', False),
                (True, '2025-05-05', '2025-05-15', '2025-05-15', False),
                (False, '2025-03-03', '2025-05-15', '2025-05-15', False),
                (True, '2025-03-03', '2025-05-15', '2025-05-15', False),
            ):
                with self.subTest(move_type=move_type, post=post, invoice_date=invoice_date, taxable_supply_date=taxable_supply_date):
                    self.check_invoice_dates(move_type, post, invoice_date, taxable_supply_date, expected_accounting_date, is_banner_expected)

            for post, invoice_date, taxable_supply_date, expected_accounting_date, is_banner_expected in (
                # The taxable supply date is in a locked tax period: the invoice can't be posted.
                (True, '2025-05-05', '2025-03-20', '2025-03-20', False),
                (True, '2025-03-03', '2025-03-20', '2025-03-20', False),
            ):
                with self.subTest(move_type=move_type, post=post, invoice_date=invoice_date, taxable_supply_date=taxable_supply_date):
                    with self.assertRaisesRegex(UserError, "namely the taxable supply one"):
                        self.check_invoice_dates(move_type, post, invoice_date, taxable_supply_date, expected_accounting_date, is_banner_expected)

    def test_bill_taxable_supply_date_with_lock_dates(self):
        if not self.accounting_date_from_taxable_supply_date:
            self._check_bill_dates_apart()
            return
        for move_type in ['in_invoice', 'in_refund']:
            for post, invoice_date, taxable_supply_date, is_banner_expected in (
                (False, '2025-05-05', None, False),
                (True, '2025-05-05', None, False),
                (False, '2025-03-03', None, False),
                (True, '2025-03-03', None, False),
                (False, '2025-05-05', '2025-03-20', True),
                (False, '2025-03-03', '2025-03-20', True),
                (False, '2025-05-05', '2025-05-15', False),
                (True, '2025-05-05', '2025-05-15', False),
                (False, '2025-03-03', '2025-05-15', False),
                (True, '2025-03-03', '2025-05-15', False),
            ):
                with self.subTest(move_type=move_type, post=post, invoice_date=invoice_date, taxable_supply_date=taxable_supply_date):
                    self.check_invoice_dates(move_type, post, invoice_date, taxable_supply_date, '2025-05-31', is_banner_expected)

            for post, invoice_date, taxable_supply_date, is_banner_expected in (
                # The taxable supply date is in a locked tax period: the bill can't be posted.
                (True, '2025-05-05', '2025-03-20', False),
                (True, '2025-03-03', '2025-03-20', False),
            ):
                with self.subTest(move_type=move_type, post=post, invoice_date=invoice_date, taxable_supply_date=taxable_supply_date):
                    with self.assertRaisesRegex(UserError, "namely the taxable supply one"):
                        self.check_invoice_dates(move_type, post, invoice_date, taxable_supply_date, '2025-05-31', is_banner_expected)

    @freeze_time('2026-06-02')
    def test_currency_rate_manual_change(self):
        """
        Ensure that if invoice_currency_rate is manually set and invoice_date is not set,
        posting the invoice doesn't change the currency rate back to default
        """
        invoice1 = self.env['account.move'].create([{
            'move_type': 'out_invoice',
            'invoice_date': False,
            'taxable_supply_date': '2026-06-01',
            'partner_id': self.partner_a.id,
            'invoice_line_ids': [Command.create({'quantity': 1, 'price_unit': 60, 'tax_ids': []})],
            'currency_id': self.other_currency.id,
        }])
        self.assertEqual(invoice1.invoice_currency_rate, 1.0)
        self.env.execute_query(SQL(" UPDATE account_move SET create_date = '2026-06-02' where id  = %s", invoice1.id))
        invoice1.invalidate_recordset(['create_date'])
        # currency rate of the invoice creation date that will be computed on action_post
        invoice1.invoice_currency_rate = 2
        invoice1.action_post()
        self.assertRecordValues(invoice1.line_ids, [
            {'amount_currency':   -60.0, 'balance':   -30.0},  # Product line
            {'amount_currency':    60.0, 'balance':    30.0},  # Receivable line
        ])
        invoice1.button_draft()
        invoice1.invoice_date = False
        invoice1.invoice_currency_rate = 2
        with freeze_time('2026-06-03'):
            invoice1.action_post()
        self.assertRecordValues(invoice1.line_ids, [
            {'amount_currency':   -60.0, 'balance':   -30.0},  # Product line
            {'amount_currency':    60.0, 'balance':    30.0},  # Receivable line
        ])
