from datetime import date, datetime, time
from freezegun import freeze_time

from odoo.exceptions import UserError
from odoo.tests import tagged
from odoo.addons.account.tests.common import AccountTestInvoicingCommon


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestSaAccountMove(AccountTestInvoicingCommon):

    @freeze_time('2026-06-15 14:00:00')
    def test_normalized_confirmation_datetime_future_date_rejected(self):
        """
            UTC time    -> 2026-06-15 14:00:00 (2026-06-15 17:00:00 in Asia/Riyadh)
            Setting the invoice date to 2026-06-16 would make the
            l10n_sa_confirmation_datetime -> 2026-06-16 14:00:00 UTC which is in the future
            this should raise an exception
        """
        with self.assertRaises(UserError):
            self.env['account.move']._get_normalized_l10n_sa_confirmation_datetime(date(2026, 6, 16))

    @freeze_time('2026-06-15 14:00:00')
    def test_normalized_confirmation_datetime_past_date(self):
        """
            UTC time    -> 2026-06-15 14:00:00 (2026-06-15 17:00:00 in Asia/Riyadh)
            Setting the invoice date to 2026-06-14 would make the
            l10n_sa_confirmation_datetime -> 2026-06-14 14:00:00 UTC which is in the past
            this should be fine
        """
        result = self.env['account.move']._get_normalized_l10n_sa_confirmation_datetime(date(2026, 6, 14))
        self.assertEqual(result, datetime(2026, 6, 14, 14, 0, 0))

    @freeze_time('2026-06-15 23:00:00')
    def test_normalized_confirmation_datetime_today_capped(self):
        """
            UTC time    -> 2026-06-15 23:00:00 (2026-06-16 02:00:00 in Asia/Riyadh)
            Setting the invoice date to 2026-06-16 (the date in Saudi Arabia) with
            invoice_time 05:00 SA (which is after now 02:00 SA), the min() should cap
            the result to now_sa -> 2026-06-15 23:00:00 UTC
        """
        result = self.env['account.move']._get_normalized_l10n_sa_confirmation_datetime(date(2026, 6, 16), time(5, 0, 0))
        self.assertEqual(result, datetime(2026, 6, 15, 23, 0, 0))

    def test_get_discount_amount_with_partial_discount(self):
        line = self.env['account.move.line'].new({
            'currency_id': self.company_data['company'].currency_id.id,
            'discount': 10.0,
            'quantity': 2.0,
            'price_unit': 100.0,
            'price_subtotal': 180.0,
        })
        self.assertEqual(line._get_discount_amount(), 20.0)

    def test_get_discount_amount_with_full_discount(self):
        line = self.env['account.move.line'].new({
            'currency_id': self.company_data['company'].currency_id.id,
            'discount': 100.0,
            'quantity': 3.0,
            'price_unit': 50.0,
            'price_subtotal': 0.0,
        })
        self.assertEqual(line._get_discount_amount(), 150.0)

    def test_invoice_title_company_vat(self):
        company = self.env.company
        if self.env.ref('l10n_ae.l10n_ae_report_invoice_document', raise_if_not_found=False):
            company.write({'country_id': self.env.ref('base.ae').id, 'vat': '100000000000003'})
            self.partner_a.is_company = False
            invoice = self._create_invoice_one_line(price_unit=100.0)
            self.assertEqual(invoice._l10n_gcc_get_invoice_title(), 'Simplified Tax Invoice')

            self.partner_a.is_company = True
            self.assertEqual(invoice._l10n_gcc_get_invoice_title(), 'Tax Invoice')

        company.write({'country_id': self.env.ref('base.sa').id, 'vat': '300000000000003'})
        invoice = self._create_invoice_one_line(price_unit=100.0, l10n_sa_invoice_type='simplified')
        self.assertEqual(invoice._l10n_gcc_get_invoice_title(), 'Simplified Tax Invoice')

        invoice.l10n_sa_invoice_type = 'tax'
        self.assertEqual(invoice._l10n_gcc_get_invoice_title(), 'Tax Invoice')
