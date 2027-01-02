import io

import lxml.html

from odoo import fields
from odoo.fields import Command
from odoo.tests import Form, tagged
from odoo.tools.pdf import PdfFileReader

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
            'l10n_bd_is_supplementary_duty': True,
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

    def _render_invoice_pdf(self, move, report_ref='account.account_invoices'):
        return self.env['ir.actions.report']._render_qweb_html(report_ref, move.ids)[0].decode()

    def _get_line_table_class(self, html):
        return lxml.html.fromstring(html).find(".//table[@name='invoice_line_table']").get('class')

    def test_mushak_generation(self):
        """ Printing a customer invoice gives the Mushak 6.3, credit notes and debit notes the standard invoice. """
        invoice = self._create_invoice([{'name': "Product A", 'price_unit': 100.0}])
        credit_note = self._create_invoice([{'name': "Product A", 'price_unit': 100.0}], move_type='out_refund')
        printed_report = invoice.with_context(discard_logo_check=True).action_print_pdf()['report_name']
        html = self._render_invoice_pdf(invoice, report_ref=printed_report)
        for section in ("Mushak - 6.3", "Draft Tax Invoice", "Name of Purchaser", "Product A", "Supplementary Duty", "VAT Amount", "Name of Authorised Person"):
            self.assertIn(section, html)
        html = self._render_invoice_pdf(invoice + credit_note)
        self.assertEqual(html.count("Mushak - 6.3"), 1)
        self.assertIn("Credit Note Date", html)
        if 'debit_origin_id' in invoice._fields:
            debit_note = self._create_invoice([{'name': "Product A", 'price_unit': 10.0}])
            debit_note.debit_origin_id = invoice
            html = self._render_invoice_pdf(debit_note)
            self.assertNotIn("Mushak - 6.3", html)
            self.assertIn("Debit Note Date", html)

    def test_mushak_batch_sending(self):
        """ Invoices of one and several pages sent together each get their own PDF, and none stays in the sending queue. """
        self.partner_a.invoice_sending_method = 'manual'
        line = {'name': "Product A", 'price_unit': 100.0}
        short_invoice = self._create_invoice([line])
        long_invoice = self._create_invoice([line] * 60)
        last_invoice = self._create_invoice([line])
        invoices = short_invoice + long_invoice + last_invoice
        invoices.action_post()
        self.env['account.move.send.batch.wizard'].with_context(active_model='account.move', active_ids=invoices.ids).create({}).action_send_and_print()
        self.assertTrue(all(invoice.sending_data for invoice in invoices))

        # Same call as the sending cron, but with a real PDF to split per invoice: tests render HTML by default
        with self.allow_pdf_render():
            self.env['account.move.send'].with_context(force_report_rendering=True)._generate_and_send_invoices(invoices, from_cron=True)

        self.assertFalse(any(invoice.sending_data for invoice in invoices))
        page_counts = [len(PdfFileReader(io.BytesIO(invoice.invoice_pdf_report_file.content)).pages) for invoice in invoices]
        self.assertEqual((page_counts[0], page_counts[2]), (1, 1))
        self.assertGreater(page_counts[1], 1)

    def test_commercial_invoice(self):
        """ The standard invoice stays available for customer invoices, in their own currency. """
        report = self.env.ref('l10n_bd.action_report_commercial_invoice')
        invoice = self._create_invoice([{'name': "Product A", 'price_unit': 100.0}])
        invoice.currency_id = self.setup_other_currency('USD', rates=[('2026-01-01', 1 / 122.0)])
        html = self._render_invoice_pdf(invoice, report_ref=report)
        self.assertNotIn("Mushak - 6.3", html)
        total = lxml.html.fromstring(html).find(".//tr[@class='o_total']")
        self.assertIn('$', total.text_content())
        self.assertIn(report, invoice._get_available_action_reports())

        def offers_report(move):
            return report.id in report.get_valid_action_reports('account.move', move.ids)

        self.assertTrue(offers_report(invoice))
        self.assertFalse(offers_report(self._create_invoice([{'name': "Product A", 'price_unit': 100.0}], move_type='out_refund')))
        if 'debit_origin_id' in invoice._fields:
            debit_note = self._create_invoice([{'name': "Product A", 'price_unit': 10.0}])
            debit_note.debit_origin_id = invoice
            self.assertFalse(offers_report(debit_note))

    def test_mushak_document_layout(self):
        """ The Mushak follows the document layout and the table style of the company, and the Document Layout wizard opened
        from the invoice previews it with the layout being edited. """
        company = self.env.company
        company.write({
            'external_report_layout_id': self.env.ref('web.external_layout_bubble').id,
            'report_tables_id': 'light',
            'report_footer': "Mushak footer",
        })
        invoice = self._create_invoice([{'name': "Product A", 'price_unit': 100.0}])
        html = self._render_invoice_pdf(invoice)
        self.assertIn('o_shape_bubble_1', html)
        self.assertIn("Mushak footer", html)
        # The light table style draws almost no lines: the invoice lines keep the grid of the NBR form
        self.assertIn('o_ignore_layout_styling table-bordered', self._get_line_table_class(html))

        company.external_report_layout_id = self.env.ref('web.external_layout_standard')
        layout_form = Form(self.env['base.document.layout'].with_context(
            account_document_layout_configurator=True,
            active_model='account.move',
            active_id=invoice.id,
        ))
        self.assertIn("Mushak - 6.3", layout_form.preview)
        self.assertNotIn('o_shape_bubble_1', layout_form.preview)
        layout_form.report_layout_id = self.env.ref('web.report_layout_bubble')
        self.assertIn('o_shape_bubble_1', layout_form.preview)
        # The boxed table style draws its own lines in place of the grid
        layout_form.report_tables_id = 'boxed'
        self.assertIn('table-borderless', self._get_line_table_class(layout_form.preview))

    def test_mushak_proforma_download(self):
        """ Downloaded from the portal before it is sent, the invoice is a pro-forma Mushak. """
        invoice = self._create_invoice([{'name': "Product A", 'price_unit': 100.0}])
        invoice.action_post()
        proforma = invoice._get_invoice_legal_documents_all(allow_fallback=True)[0]['content'].decode()
        self.assertIn("Mushak - 6.3", proforma)
        self.assertIn("Proforma Tax Invoice", proforma)

    def test_mushak_vehicle(self):
        """ The vehicle can be filled in once the invoice is posted, and the customer reference is not printed in its place. """
        invoice = self._create_invoice([{'name': "Product A", 'price_unit': 100.0}])
        invoice.ref = "PO-CUSTOMER-42"
        invoice.action_post()
        with Form(invoice) as invoice_form:
            invoice_form.l10n_bd_vehicle_info = "Truck, DHAKA-METRO-GA-11-2345"
        html = self._render_invoice_pdf(invoice)
        self.assertIn("Truck, DHAKA-METRO-GA-11-2345", html)
        self.assertNotIn("PO-CUSTOMER-42", html)

    def test_mushak_values(self):
        """ Each line splits its taxes into SD and VAT, leaving withholding taxes out, and the totals are the amounts booked. """
        vds_tax = self.env['account.chart.template'].ref('bd_sale_tax_vds_15')
        invoice = self._create_invoice([
            {'name': "Product A", 'quantity': 2.0, 'price_unit': 100.0, 'tax_ids': [Command.set((self.sd_tax + self.vat_tax).ids)]},
            {'name': "Product B", 'price_unit': 100.0, 'tax_ids': [Command.set((self.vat_tax + vds_tax).ids)]},
        ])
        lines = invoice._l10n_bd_get_mushak_values()['lines']
        self.assertEqual([(line['sd_amount'], line['vat_amount'], line['total']) for line in lines], [(10.0, 31.5, 241.5), (0.0, 15.0, 115.0)])
        self.assertTrue(self.env['account.chart.template'].ref('bd_supplementary_tax_10').l10n_bd_is_supplementary_duty)

        # An early payment discount is booked without being an invoice line: it gets a row, so that the rows add up to the totals.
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
        self.assertEqual(values['lines'][-1]['display_type'], 'adjustment')
        self.assertAlmostEqual(values['totals']['total'], epd_invoice.amount_total)
        for key, total in values['totals'].items():
            self.assertAlmostEqual(sum(line[key] for line in values['lines']), total)

        # Rounded globally, 2 x 0.015 is booked 0.03: each row shows its own 0.02, the total the amount booked.
        self.env.company.tax_calculation_rounding_method = 'round_globally'
        sub_cent_line = {'name': "Product A", 'quantity': 1.5, 'price_unit': 0.01, 'tax_ids': [Command.set(self.vat_tax.ids)]}
        sub_cent_invoice = self._create_invoice([sub_cent_line, sub_cent_line])
        values = sub_cent_invoice._l10n_bd_get_mushak_values()
        self.assertEqual([line['total_value'] for line in values['lines']], [0.02, 0.02])
        self.assertAlmostEqual(values['totals']['total_value'], sub_cent_invoice.amount_untaxed)

    def test_mushak_converts_foreign_currency_to_bdt(self):
        """ Amounts are printed in BDT, as booked in the journal entry, with the rate used. """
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
        self.assertEqual(values['totals']['total_value'], 15250.0)
        self.assertAlmostEqual(values['totals']['total'], invoice.amount_total_signed)
        self.assertIn("1 USD = 122.0000 BDT", ' '.join(self._render_invoice_pdf(invoice).split()))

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
