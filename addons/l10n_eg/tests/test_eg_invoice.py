from unittest.mock import patch

from lxml import html

from odoo import Command
from odoo.tests import tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon

DUAL_LANGUAGE_REPORT = 'l10n_eg.l10n_eg_report_invoice_document'
STANDARD_REPORT = 'account.report_invoice_document'


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestEgInvoice(AccountTestInvoicingCommon):

    @classmethod
    @AccountTestInvoicingCommon.setup_country('eg')
    def setUpClass(cls):
        super().setUpClass()
        cls.env['res.lang']._activate_lang('ar_001')
        cls.company = cls.company_data['company']
        cls.company.write({
            'l10n_eg_dual_language_invoice': True,
            'display_invoice_amount_total_words': True,
        })
        cls.product_a.update_field_translations('name', {'ar_001': 'منتج أ'})

    def _render_invoices(self, invoices):
        report_html = self.env['ir.actions.report']._render_qweb_html('account.account_invoices', invoices.ids)[0]
        return html.fromstring(report_html)

    def _texts(self, tree, xpath):
        return [' '.join(node.text_content().split()) for node in tree.xpath(xpath)]

    def test_setting(self):
        """ The setting is saved on the current company and activates Arabic, also on a database where l10n_eg was
        installed without it. """
        self.company.l10n_eg_dual_language_invoice = False
        settings = self.env['res.config.settings'].create({'l10n_eg_dual_language_invoice': True})
        with patch.object(self.registry['res.lang'], '_activate_and_install_lang') as activate_lang:
            settings.execute()
        self.assertTrue(self.company.l10n_eg_dual_language_invoice)
        activate_lang.assert_any_call('ar_001')

    def test_report_routing(self):
        invoice = self._create_invoice()
        self.assertEqual(invoice._get_name_invoice_report(), DUAL_LANGUAGE_REPORT)

        # A record in memory is enough: the routing only reads the company of the invoice.
        other_company = self.env['res.company'].new({'country_id': self.company.country_id.id})
        other_invoice = self.env['account.move'].new({'company_id': other_company})
        self.assertEqual(other_invoice._get_name_invoice_report(), STANDARD_REPORT, "The setting of the company of the invoice applies, not the one of the current company")

        self.company.l10n_eg_dual_language_invoice = False
        self.assertEqual(invoice._get_name_invoice_report(), STANDARD_REPORT)
        # The standard report is not altered by the dual language one.
        tree = self._render_invoices(invoice)
        self.assertFalse(tree.xpath("//table[hasclass('o_l10n_eg_invoice_line_table')]"))
        self.assertEqual(self._texts(tree, "//div[@name='invoice_date']/strong"), ['Invoice Date'])

        self.company.l10n_eg_dual_language_invoice = True
        self.company.country_id = self.env.ref('base.us')
        self.assertEqual(invoice._get_name_invoice_report(), STANDARD_REPORT, "Only Egyptian companies use the dual language report")

    def test_render_english_partner(self):
        """ English primary layout, left to right, with Arabic as the secondary language. """
        withholding_group = self.env['account.tax.group'].create({'name': 'Withholding', 'preceding_subtotal': 'Subtotal W/O WHTax'})
        withholding_tax = self.percent_tax(-1.0, tax_group_id=withholding_group.id)
        invoice = self._create_invoice(invoice_line_ids=[
            self._prepare_invoice_line(product_id=self.product_a, tax_ids=self.tax_sale_a | withholding_tax),
        ], post=True)
        tree = self._render_invoices(invoice)

        self.assertTrue(tree.xpath("//table[hasclass('o_l10n_eg_invoice_line_table')]"))
        self.assertEqual(self._texts(tree, "//div[@name='invoice_date']/strong"), ['تاريخ الفاتورة', 'Invoice Date'])
        self.assertEqual(self._texts(tree, "//th[@name='th_description']/span"), ['الوصف', 'Description'])
        # The label is the English product name, the Arabic one is added.
        self.assertEqual(self._texts(tree, "//td[@name='account_invoice_line_name']/span"), ['منتج أ', 'product_a'])
        self.assertEqual(tree.xpath("//td[@name='account_invoice_line_name']/span[1]/@dir"), ['rtl'])
        # The description takes the remaining width: with a fixed layout or a full width description, a note line,
        # spanning 99 columns, crushes it in the PDF.
        self.assertTrue(tree.xpath("//th[@name='th_quantity'][contains(@style, 'width')]"))
        self.assertFalse(tree.xpath("//th[@name='th_description'][contains(@style, 'width')]"))
        self.assertFalse(tree.xpath("//td[@name='account_invoice_line_name'][hasclass('w-100')]"))
        # Only the default subtotal is labelled in the secondary language, the others are named by their tax groups.
        self.assertEqual(
            self._texts(tree, "//tr[hasclass('o_subtotal')]/td[1]"),
            ['Untaxed Amount / المبلغ دون الضريبة', 'Subtotal W/O WHTax'],
        )
        self.assertEqual(self._texts(tree, "//tr[hasclass('o_total')]/td[1]/strong")[-1], '/ الإجمالي')
        self.assertEqual(self._texts(tree, "//p[@name='payment_communication_ar']"), [f"الرقم المرجعي للدفع: {invoice.payment_reference}"])
        # Each in its language: the amount in words of the invoice, printed by the main line, is cached for all languages.
        words_ar, words_en = (invoice.currency_id.with_context(lang=lang).amount_to_text(invoice.amount_total).replace(',', '') for lang in ('ar_001', 'en_US'))
        self.assertEqual(self._texts(tree, "//p[@name='amount_total_words_lang_sec']/small"), [words_ar])
        self.assertEqual(self._texts(tree, "//p[@name='amount_total_words_lang_sec']/following-sibling::p[1]/small"), [words_en])

    def test_render_arabic_partner(self):
        """ Arabic primary layout, right to left as for any RTL language, with English as the secondary language. """
        partner_ar = self.env['res.partner'].create({'name': 'Arabic Partner', 'lang': 'ar_001'})
        payment_term = self.env['account.payment.term'].create({
            'name': '2/7 Net 30',
            'early_discount': True,
            'discount_percentage': 2,
            'discount_days': 7,
            'line_ids': [Command.create({'value': 'percent', 'value_amount': 100, 'nb_days': 30})],
        })
        invoice = self._create_invoice(
            partner_id=partner_ar,
            currency_id=self.setup_other_currency('USD'),
            invoice_payment_term_id=payment_term,
            invoice_cash_rounding_id=self.cash_rounding_a,
            invoice_line_ids=[self._prepare_invoice_line(product_id=self.product_a, price_unit=1247.77, tax_ids=self.env['account.tax'])],
            post=True,
        )
        tree = self._render_invoices(invoice)

        # The PDF pages are rendered in Arabic, hence right to left like any RTL language.
        self.assertEqual(tree.xpath("//div[hasclass('article')]/@data-oe-lang"), ['ar_001'])
        self.assertEqual(self._texts(tree, "//div[@name='invoice_date']/strong")[0], 'Invoice Date')
        self.assertEqual(self._texts(tree, "//th[@name='th_description']/span")[0], 'Description')
        # The label is the Arabic product name, the English one is added.
        self.assertEqual(self._texts(tree, "//td[@name='account_invoice_line_name']/span"), ['product_a', 'منتج أ'])
        # Otherwise the English name inherits the RTL direction of the report, which misplaces its brackets in the PDF.
        self.assertEqual(tree.xpath("//td[@name='account_invoice_line_name']/span[1]/@dir"), ['ltr'])
        self.assertEqual(self._texts(tree, "//tr[hasclass('o_total')]/td[1]/strong")[-1], '/ Total')
        # Same amount and date as the main line, with the cash rounding of the invoice.
        main_line = self._texts(tree, "//div[@id='early_payment_discount']/span")
        self.assertEqual(len(main_line), 2)
        self.assertEqual(self._texts(tree, "//div[@name='td_payment_term_en']/span"), main_line)
        # In English, without the commas, as the main one.
        self.assertEqual(
            self._texts(tree, "//p[@name='amount_total_words_lang_sec']/small"),
            ['one thousand two hundred and forty-seven dollars and eighty cents'],
        )

    def test_render_move_types(self):
        """ The dates are labelled after the type of move, as in the main language. """
        debit_note = self._create_invoice()
        credit_note = self._create_invoice(move_type='out_refund')
        bill = self._create_invoice(move_type='in_invoice')
        with patch.object(self.registry['account.move'], 'is_debit_note', lambda move: move == debit_note):
            tree = self._render_invoices(debit_note + credit_note + bill)

        for move, date_label in ((debit_note, 'تاريخ إشعار المدين'), (credit_note, 'تاريخ إشعار الدائن'), (bill, 'التاريخ')):
            with self.subTest(move=move.move_type):
                self.assertEqual(self._texts(tree, f"//div[@data-oe-id='{move.id}']//div[@name='invoice_date']/strong")[0], date_label)
