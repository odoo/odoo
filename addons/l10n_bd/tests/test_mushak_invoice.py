from odoo import fields
from odoo.fields import Command
from odoo.tests import tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestMushakInvoice(AccountTestInvoicingCommon):

    @classmethod
    @AccountTestInvoicingCommon.setup_country('bd')
    def setUpClass(cls):
        super().setUpClass()
        cls.sd_tax = cls.env['account.tax'].create({
            'name': "Mushak SD 5%",
            'amount': 5.0,
            'type_tax_use': 'sale',
            'include_base_amount': True,
            'sequence': 1,
            'ubl_cii_tax_category_code': 'BD',
        })
        cls.vat_tax = cls.env['account.tax'].create({
            'name': "Mushak VAT 15%",
            'amount': 15.0,
            'type_tax_use': 'sale',
            'sequence': 2,
        })

    def _create_invoice(self, lines, move_type='out_invoice'):
        return self.env['account.move'].create({
            'move_type': move_type,
            'partner_id': self.partner_a.id,
            'invoice_date': '2026-01-01',
            'invoice_line_ids': [Command.create(line) for line in lines],
        })

    def _render_invoice_pdf(self, move, data=None, report_ref='l10n_bd.action_report_mushak'):
        return self.env['ir.actions.report']._render_qweb_html(report_ref, move.ids, data=data)[0].decode()

    def test_mushak_generation(self):
        """ The Mushak 6.3 is the default report of customer invoices, after the report set on the partner or the journal.
        Credit notes and debit notes print the standard invoice, also when the Mushak is chosen. """
        mushak_report = self.env.ref('l10n_bd.action_report_mushak')
        standard_report = self.env.ref('account.account_invoices')
        get_default_report = self.env['account.move.send']._get_default_pdf_report_id
        invoice = self._create_invoice([{'name': "Product A", 'price_unit': 100.0}])
        credit_note = self._create_invoice([{'name': "Product A", 'price_unit': 100.0}], move_type='out_refund')
        self.assertEqual(get_default_report(invoice), mushak_report)
        self.assertEqual(get_default_report(credit_note), standard_report)
        self.assertIn(mushak_report, self.partner_a.available_invoice_template_pdf_report_ids)
        self.assertIn("Mushak - 6.3", self._render_invoice_pdf(invoice))
        self.assertNotIn("Mushak - 6.3", self._render_invoice_pdf(invoice, report_ref='account.account_invoices'))
        self.assertNotIn("Mushak - 6.3", self._render_invoice_pdf(credit_note))
        batch_html = self._render_invoice_pdf(invoice + credit_note)
        self.assertEqual(batch_html.count("Mushak - 6.3"), 1)
        self.assertEqual(batch_html.count('data-oe-model="account.move"'), 2, "Sending several invoices splits the PDF per article")

        self.company_data['default_journal_sale'].invoice_template_pdf_report_id = standard_report
        self.assertEqual(get_default_report(invoice), standard_report)
        self.company_data['default_journal_sale'].invoice_template_pdf_report_id = False
        self.partner_a.invoice_template_pdf_report_id = standard_report
        self.assertEqual(get_default_report(invoice), standard_report)

        if 'debit_origin_id' in invoice._fields:
            invoice.action_post()
            debit_note = self._create_invoice([{'name': "Product A", 'price_unit': 10.0}])
            debit_note.debit_origin_id = invoice
            self.partner_a.invoice_template_pdf_report_id = False
            self.assertEqual(get_default_report(debit_note), standard_report)
            self.assertNotIn("Mushak - 6.3", self._render_invoice_pdf(debit_note))

    def test_mushak_proforma_download(self):
        """ Downloaded from the portal before it is sent, the invoice is a pro-forma Mushak. """
        invoice = self._create_invoice([{'name': "Product A", 'price_unit': 100.0}])
        credit_note = self._create_invoice([{'name': "Product A", 'price_unit': 100.0}], move_type='out_refund')
        (invoice + credit_note).action_post()
        proforma = invoice._get_invoice_legal_documents_all(allow_fallback=True)[0]['content'].decode()
        self.assertIn("Mushak - 6.3", proforma)
        self.assertIn("Proforma", proforma)
        credit_note_proforma = credit_note._get_invoice_legal_documents_all(allow_fallback=True)[0]['content'].decode()
        self.assertNotIn("Mushak - 6.3", credit_note_proforma)

    def test_mushak_ignores_document_layout(self):
        """ The Mushak keeps its NBR layout whatever the document layout of the company. """
        invoice = self._create_invoice([{'name': "Product A", 'price_unit': 100.0}])
        company = invoice.company_id
        company.write({
            'external_report_layout_id': self.env.ref('web.external_layout_bubble').id,
            'company_details': "<p>Layout company details</p>",
            'report_footer': "<p>Layout footer</p>",
            'vat': '000111222-0101',
        })
        standard_html = self._render_invoice_pdf(invoice, report_ref='account.account_invoices')
        self.assertIn(f"o_company_{company.id}_layout", standard_html)
        self.assertIn("Layout company details", standard_html)
        html = self._render_invoice_pdf(invoice)
        self.assertNotIn(f"o_company_{company.id}_layout", html)
        self.assertNotIn("Layout company details", html)
        self.assertNotIn("Layout footer", html)
        self.assertIn(company.name, html)
        self.assertIn("BIN: 000111222-0101", html)

    def test_mushak_format(self):
        """ Each line splits its taxes into SD and VAT, and the rows add up to the amounts booked, also with an early payment discount. """
        invoice = self._create_invoice([
            {'name': "Section", 'display_type': 'line_section'},
            {'name': "Product A", 'quantity': 2.0, 'price_unit': 100.0, 'tax_ids': [Command.set((self.sd_tax + self.vat_tax).ids)]},
            {'name': "Subsection", 'display_type': 'line_subsection'},
            {'name': "Note", 'display_type': 'line_note'},
            {'product_id': self.product_a.id, 'quantity': 2.0, 'price_unit': 100.0, 'discount': 10.0, 'tax_ids': [Command.set(self.vat_tax.ids)]},
        ])
        values = invoice._l10n_bd_get_mushak_values()
        keys = ('display_type', 'sl_no', 'name', 'price_unit', 'total_value', 'sd_rate', 'sd_amount', 'vat_rate', 'vat_amount', 'total')
        self.assertEqual([{key: line[key] for key in keys if key in line} for line in values['lines']], [
            {'display_type': 'line_section', 'name': "Section"},
            {
                'display_type': 'product', 'sl_no': 1, 'name': "Product A", 'price_unit': 100.0, 'total_value': 200.0,
                'sd_rate': "5%", 'sd_amount': 10.0, 'vat_rate': "15%", 'vat_amount': 31.5, 'total': 241.5,
            },
            {'display_type': 'line_subsection', 'name': "Subsection"},
            {'display_type': 'line_note', 'name': "Note"},
            {
                'display_type': 'product', 'sl_no': 2, 'name': "product_a", 'price_unit': 90.0, 'total_value': 180.0,
                'sd_rate': "", 'sd_amount': 0.0, 'vat_rate': "15%", 'vat_amount': 27.0, 'total': 207.0,
            },
        ])
        self.assertEqual(values['totals'], {'total_value': 380.0, 'sd_amount': 10.0, 'vat_amount': 58.5, 'total': 448.5})
        self.assertFalse(values['currency_rate'])

        vds_tax = self.env['account.chart.template'].ref('bd_sale_tax_vds_15')
        withholding_invoice = self._create_invoice([{'name': "Product A", 'price_unit': 100.0, 'tax_ids': [Command.set((self.vat_tax + vds_tax).ids)]}])
        self.assertEqual(withholding_invoice._l10n_bd_get_mushak_values()['totals'], {'total_value': 100.0, 'sd_amount': 0.0, 'vat_amount': 15.0, 'total': 115.0})

        # Rounded globally, 2 x 0.015 is booked 0.03: each row shows its own 0.02, the total the amount booked.
        self.env.company.tax_calculation_rounding_method = 'round_globally'
        sub_cent_line = {'name': "Product A", 'quantity': 1.5, 'price_unit': 0.01, 'tax_ids': [Command.set(self.vat_tax.ids)]}
        sub_cent_invoice = self._create_invoice([sub_cent_line, sub_cent_line])
        values = sub_cent_invoice._l10n_bd_get_mushak_values()
        self.assertEqual([line['total_value'] for line in values['lines']], [0.02, 0.02])
        self.assertAlmostEqual(sub_cent_invoice.amount_untaxed, 0.03)
        self.assertAlmostEqual(values['totals']['total_value'], sub_cent_invoice.amount_untaxed)

        early_payment_term = self.env['account.payment.term'].create({
            'name': "2% discount if paid within 10 days",
            'early_discount': True,
            'discount_percentage': 2,
            'discount_days': 10,
            'early_pay_discount_computation': 'mixed',
            'line_ids': [Command.create({'value': 'percent', 'nb_days': 0, 'value_amount': 100})],
        })
        epd_invoice = self._create_invoice([{'name': "Product A", 'price_unit': 100.0, 'tax_ids': [Command.set((self.sd_tax + self.vat_tax).ids)]}])
        epd_invoice.invoice_payment_term_id = early_payment_term
        values = epd_invoice._l10n_bd_get_mushak_values()
        self.assertEqual([line['display_type'] for line in values['lines']], ['product', 'adjustment'])
        self.assertAlmostEqual(values['totals']['total'], epd_invoice.amount_total)
        self.assertAlmostEqual(values['totals']['sd_amount'] + values['totals']['vat_amount'], epd_invoice.amount_tax)
        for key, total in values['totals'].items():
            self.assertAlmostEqual(sum(line[key] for line in values['lines']), total)

        draft_html = self._render_invoice_pdf(epd_invoice)
        self.assertIn("Mushak - 6.3", draft_html)
        self.assertIn("Draft", draft_html)
        epd_invoice.action_post()
        self.assertNotIn("Draft", self._render_invoice_pdf(epd_invoice))
        self.assertIn("Proforma", self._render_invoice_pdf(epd_invoice, data={'proforma': True}))

    def test_mushak_converts_foreign_currency_to_bdt(self):
        usd = self.setup_other_currency('USD', rates=[('2026-01-01', 1 / 122.0)])
        invoice = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': self.partner_a.id,
            'currency_id': usd.id,
            'invoice_date': '2026-01-01',
            'invoice_line_ids': [Command.create({
                'name': "Product A",
                'quantity': 10.0,
                'price_unit': 12.5,
                'tax_ids': [Command.set((self.sd_tax + self.vat_tax).ids)],
            })],
        })
        values = invoice._l10n_bd_get_mushak_values()
        self.assertAlmostEqual(values['currency_rate'], 122.0)
        self.assertEqual(values['lines'][0]['price_unit'], 1525.0)
        self.assertEqual(values['totals']['total_value'], 15250.0)
        self.assertEqual(values['totals']['sd_amount'], 762.5)
        self.assertAlmostEqual(values['totals']['total'], invoice.amount_total_signed)
        self.assertAlmostEqual(values['totals']['sd_amount'] + values['totals']['vat_amount'], invoice.amount_tax_signed)
        html = self._render_invoice_pdf(invoice)
        self.assertIn("1 USD = 122.0000 BDT", ' '.join(html.split()))

        fixed_tax = self.env['account.tax'].create({'name': "Specific tax", 'amount_type': 'fixed', 'amount': 2.0, 'type_tax_use': 'sale'})
        invoice.invoice_line_ids.tax_ids = fixed_tax
        line_values = invoice._l10n_bd_get_mushak_values()['lines'][0]
        self.assertIn(usd.symbol, line_values['vat_rate'])
        self.assertEqual(line_values['vat_amount'], 2440.0)

    def test_mushak_date_and_time_of_issue(self):
        invoice = self._create_invoice([{'name': "Product A", 'price_unit': 100.0}])
        values = invoice._l10n_bd_get_mushak_values()
        self.assertEqual(values['issue_date'], "01/01/2026")
        self.assertFalse(values['issue_time'])
        # 20:00 UTC on January 1st is 02:00 on January 2nd in Dhaka, whatever the time of printing.
        with self.mock_datetime_and_now('2026-01-01 20:00:00'):
            invoice.action_post()
        with self.mock_datetime_and_now('2026-03-10 09:00:00'):
            values = invoice._l10n_bd_get_mushak_values()
        self.assertEqual(invoice.invoice_date, fields.Date.to_date('2026-01-01'))
        self.assertEqual(values['issue_date'], "01/02/2026")
        self.assertIn("02:00:00", values['issue_time'])
        self.assertFalse(invoice.copy().l10n_bd_issue_datetime)
