from datetime import date
from unittest.mock import patch

from odoo.exceptions import ConcurrencyError, UserError
from odoo.tests import HttpCase, new_test_user, tagged
from odoo.tools import SQL, mute_logger

from odoo.addons.l10n_pt_certification.const import PT_CERTIFICATION_NUMBER
from odoo.addons.l10n_pt_certification.controllers.portal import L10nPtPortalAccount
from odoo.addons.l10n_pt_certification.tests.common import (
    CANCELLED,
    ORIGINAL,
    REPRINT,
    TestL10nPtCommon,
)


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestL10nPtPrinting(TestL10nPtCommon, HttpCase):
    """
    What the customer receives: the printed document, its QR code and the portal.

    - The first print is the Original, later ones a "2ª Via" with the same content, marked once cancelled (Despacho
      8632/2014 2.2.15, 2.2.16; FAQ 2764).
    - The QR code follows Portaria 195/2020 and the QR code specification v1.1.
    - The portal hides an invoice until it is issued (FAQ R23).
    """

    extra_companies = ('foreign',)

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        ChartTemplate = cls.env['account.chart.template']
        cls.tax_sale_13 = ChartTemplate.ref('iva_pt_sale_intermedia')
        cls.tax_sale_6 = ChartTemplate.ref('iva_pt_sale_reduzida')
        cls.tax_sale_azores_16 = ChartTemplate.ref('iva_pt_ac_sale_normal')
        cls.tax_sale_not_subject = cls.env['account.tax'].create({
            'name': 'Não sujeito', 'amount': 0.0, 'type_tax_use': 'sale',
            'tax_group_id': cls.tax_sale_exempt.tax_group_id.id, 'l10n_pt_tax_exemption_reason': 'M99',
        })
        cls.portal_user = new_test_user(cls.env, login='pt_portal', groups='base.group_portal', partner_id=cls.partner_pt.id, name=cls.partner_pt.name)

    # -------------------------------------------------------------------------
    # Printing
    # -------------------------------------------------------------------------

    def test_original_then_reprint(self):
        """
        The first print, of any invoice report, is the Original; the next, of any report, the 2ª Via. A reprint serves
        the content of the original print, even after the customer changed.
        """
        invoice = self.post(self.make_invoice()).with_user(self.billing_user)
        first = self.print_pdf(invoice)
        self.assertIn(ORIGINAL, first)
        self.assertIn('Cliente PT', first)
        self.assertEqual(invoice.l10n_pt_print_version, 'original')

        self.partner_pt.name = 'Novo Nome Lda'
        # A single int id is accepted, as in core.
        content, _report_type = invoice.env['ir.actions.report']._pre_render_qweb_pdf('account.account_invoices', res_ids=invoice.id)
        second = content.decode()
        self.assertIn(REPRINT, second)
        self.assertNotIn(ORIGINAL, second)
        self.assertIn(invoice.name, second)
        self.assertIn('Cliente PT', second)
        self.assertNotIn('Novo Nome Lda', second)
        self.assertEqual(invoice.l10n_pt_print_version, 'reprint')

        other_report = self.print_pdf(invoice, 'account.account_invoices_without_payment')
        self.assertIn(REPRINT, other_report)
        self.assertNotIn(ORIGINAL, other_report)
        self.assertEqual(len(self.stored_prints(invoice)), 2)

    def test_preview_is_no_print(self):
        """
        Opening the Print menu renders and issues nothing. An HTML preview issues the invoice but is not a print: nothing
        is stored, and the next print is the Original.
        """
        invoice = self.post(self.make_invoice()).with_user(self.billing_user)
        self.assertTrue(invoice.get_extra_print_items())
        self.assertNotIssued(invoice)
        self.assertFalse(invoice.l10n_pt_print_version)
        self.assertFalse(self.stored_prints(invoice))

        self.assertIn(ORIGINAL, self.preview(invoice))
        self.assertIssued(invoice)
        self.assertFalse(invoice.l10n_pt_print_version)
        self.assertFalse(self.stored_prints(invoice))
        self.assertIn(ORIGINAL, self.print_pdf(invoice))

    def test_received_documents_print_as_they_are(self):
        """The documents a PT company receives keep no first print: they are printed as they are now."""
        bill = self.make_invoice(move_type='in_invoice', lines=[{'name': 'Primeira descrição'}])
        self.assertIn('Primeira descrição', self.print_pdf(bill))
        bill.invoice_line_ids.name = 'Descrição corrigida'
        html = self.print_pdf(self.post(bill))
        self.assertIn('Descrição corrigida', html)
        self.assertNotIn('Primeira descrição', html)
        payment = self.make_payment(payment_type='outbound', partner_type='supplier', amount=10.0)
        self.assertNotIn('l10n_pt_print_version', self.print_pdf(payment))
        self.assertNotIn('l10n_pt_print_version', html)
        self.assertFalse(self.stored_prints(bill) | self.stored_prints(payment))

    def test_cancelled_documents(self):
        """A cancelled document reprints as a 2ª Via marked "Documento Cancelado", receipts included."""
        invoice = self.post(self.make_invoice().with_user(self.billing_user))
        self.assertNotIn(CANCELLED, self.print_pdf(invoice))
        receipt = self.make_receipt(invoice)
        self.assertNotIn(CANCELLED, self.print_pdf(receipt))
        receipt.action_cancel()
        invoice.button_cancel()
        for document in (invoice, receipt):
            with self.subTest(document=document.display_name):
                html = self.print_pdf(document)
                self.assertIn(REPRINT, html)
                self.assertIn(CANCELLED, html)

    def test_reprint_reason(self):
        """
        Printing or sending again asks for a reason, logged in the chatter, then resumes. Sending also warns when the
        customer's language prints dates in a format the AT does not accept.
        """
        invoice = self.post(self.make_invoice()).with_user(self.billing_user)
        self.assertEqual(invoice.action_print_pdf()['type'], 'ir.actions.report')
        self.print_pdf(invoice)
        action = invoice.action_print_pdf()
        self.assertEqual(action['res_model'], 'l10n_pt.reprint.reason')

        def run_wizard(model, records, reason='Cliente perdeu o original'):
            return self.env['l10n_pt.reprint.reason'].with_user(self.billing_user).with_context(
                active_model=model, active_ids=records.ids,
            ).create({'reason': reason}).action_log_and_print()

        result = run_wizard('account.move', invoice)
        self.assertTrue(result['close_on_report_download'])
        self.assertIn('Cliente perdeu o original', invoice.message_ids[:1].body)
        # The model comes from the client: only those the wizard prints are accepted.
        with self.assertRaisesRegex(UserError, "cannot be printed from here"):
            run_wizard('res.partner', self.partner_pt)

        self.env['res.lang']._activate_lang('en_US')
        self.partner_pt.lang = 'en_US'
        send_wizard = self.env['account.move.send.wizard'].with_user(self.billing_user).create({'move_id': invoice.id, 'sending_methods': ['email']})
        self.assertIn('l10n_pt_configure_partner_language', send_wizard.alerts)
        run_wizard('account.move.send.wizard', send_wizard, reason='Reenvio')
        self.assertTrue(invoice.message_ids.filtered(lambda m: 'Reenvio' in str(m.body)))

        receipt = self.make_receipt(invoice)
        self.print_pdf(receipt)
        self.assertEqual(receipt.with_user(self.billing_user).action_print_receipt()['res_model'], 'l10n_pt.reprint.reason')
        self.assertEqual(run_wizard('account.payment', receipt)['report_name'], 'account.report_payment_receipt')

    def test_mixed_companies(self):
        """
        PT and non-PT invoices cannot be printed in one document; the report with payments renders each apart. A payment
        of a non-PT company is posted without AT series nor document number.
        """
        invoice = self.post(self.make_invoice())
        foreign = self.post(self.make_invoice(company=self.company_foreign, partner=self.partner_foreign, lines=[
            {'tax_ids': self.company_data_foreign['default_tax_sale']},
        ]))
        env = self.env(context={**self.env.context, 'allowed_company_ids': (self.company_pt + self.company_foreign).ids})
        with self.assertRaisesRegex(UserError, "not possible to print documents with the template"):
            self.print_pdf((invoice + foreign).with_env(env), 'account.account_invoices_without_payment')
        html = self.print_pdf((invoice + foreign).with_env(env), 'account.account_invoices')
        self.assertIn(invoice.name, html)
        self.assertIn(foreign.name, html)

        payment = self.post(self.make_payment(
            company=self.company_foreign,
            partner_id=self.partner_foreign.id,
            journal_id=self.company_data_foreign['default_journal_bank'].id,
        ))
        self.assertFalse(payment.l10n_pt_at_series_id)
        self.assertFalse(payment.l10n_pt_document_number)

    # -------------------------------------------------------------------------
    # QR code
    # -------------------------------------------------------------------------

    def test_mainland_invoice(self):
        """A mainland FT: every field, in order (spec v1.1 section 4), stored as soon as the invoice is signed."""
        invoice = self.issue(self.post(self.make_invoice()))
        self.env.flush_all()
        # Read from the database: nothing else has read, and so computed, the field.
        [[qr_code_str]] = self.env.execute_query(SQL("SELECT l10n_pt_qr_code_str FROM account_move WHERE id = %s", invoice.id))
        self.assertEqual(
            qr_code_str,
            f"A:123456789*B:501964843*C:PT*D:FT*E:N*F:20260615*G:FT 2026/00001*H:{self.series_ft.at_code}-00001*"
            f"I1:PT*I7:100.00*I8:23.00*N:23.00*O:123.00*Q:EEGz*R:{PT_CERTIFICATION_NUMBER}",
        )

    def test_rates_and_regions(self):
        """
        Bases and VAT per rate (I2 to I8) and region (another one's in the J block); N and O sum every block. Bases not
        subject to VAT (M99, M12-M15) are in L, apart from the exempt ones in I2.
        """
        invoice = self.issue(self.post(self.make_invoice(lines=[
            {'tax_ids': self.tax_sale_6, 'price_unit': 10.0},
            {'tax_ids': self.tax_sale_13, 'price_unit': 20.0},
            {'tax_ids': self.tax_sale_23, 'price_unit': 30.0},
            {'tax_ids': self.tax_sale_exempt, 'price_unit': 40.0},
            {'tax_ids': self.tax_sale_azores_16, 'price_unit': 50.0},
            {'tax_ids': self.tax_sale_not_subject, 'price_unit': 60.0},
        ])))
        self.assertQrFields(invoice, {
            'I1': 'PT', 'I2': '40.00', 'I3': '10.00', 'I4': '0.60', 'I5': '20.00', 'I6': '2.60', 'I7': '30.00', 'I8': '6.90',
            'J1': 'PT-AC', 'J2': None, 'J7': '50.00', 'J8': '8.00',
            'K1': None, 'L': '60.00', 'N': '18.10', 'O': '228.10', 'P': None,
        })
        only_not_subject = self.issue(self.post(self.make_invoice(lines=[{'tax_ids': self.tax_sale_not_subject}])))
        self.assertQrFields(only_not_subject, {'I1': 'PT', 'I2': None, 'L': '100.00', 'N': '0.00', 'O': '100.00'})

    def test_azores_company(self):
        """A company in the Azores leads with its region; a 0 % tax, valid in all regions, is the company's."""
        self.company_pt.state_id = self.env.ref('base.state_pt_pt-20')
        self.assertEqual(self.company_pt.l10n_pt_region_code, 'PT-AC')
        invoice = self.issue(self.post(self.make_invoice(lines=[
            {'tax_ids': self.tax_sale_azores_16},
            {'tax_ids': self.tax_sale_exempt},
            {'tax_ids': self.tax_sale_23},
        ])))
        self.assertQrFields(invoice, {'I1': 'PT-AC', 'I2': '100.00', 'I7': '100.00', 'I8': '16.00', 'J1': 'PT', 'J7': '100.00', 'J8': '23.00'})

    def test_customer_fields(self):
        """
        A foreign tax number is printed as collected, without its country prefix; no customer
        is 999999990 in an unknown country.
        """
        dutch = self.env['res.partner'].create({'name': 'Klant NL', 'vat': 'NL000099998B57', 'country_id': self.env.ref('base.nl').id})
        no_country = self.env['res.partner'].create({'name': 'Cliente sem país', 'vat': 'PT501964843'})
        invoices = self.issue(self.post(
            self.make_invoice(partner=dutch, lines=[{'tax_ids': self.tax_sale_exempt}])
            + self.make_invoice(partner=no_country),
        ))
        anonymous = self.issue(self.post(self.make_invoice('out_receipt', partner=False)))
        self.assertQrFields(invoices[0], {'B': '000099998B57', 'C': 'NL'})
        self.assertQrFields(invoices[1], {'B': '501964843', 'C': 'Desconhecido'})
        self.assertQrFields(anonymous, {'B': '999999990', 'C': 'Desconhecido', 'D': 'FS'})

    def test_foreign_currency_in_eur(self):
        """
        A foreign-currency invoice is signed and coded in EUR, at the rate of its invoice date, not of its accounting
        date. `O:` is the total signed, also when the lines converted one by one would add up to another cent.
        """
        usd = self.setup_other_currency('USD', rates=[('2026-01-01', 3.0), ('2026-06-12', 4.0)])
        invoice = self.issue(self.post(self.make_invoice(
            currency=usd, invoice_date=date(2026, 6, 10), date=date(2026, 6, 15), lines=[{'price_unit': 10.0}] * 3,
        )))
        self.assertEqual(invoice.amount_total, 36.9)
        self.assertEqual(self.signing.payloads[0]['gross_total'], '12.30')
        self.assertSignatureValid(invoice)
        self.assertQrFields(invoice, {'I7': '10.00', 'I8': '2.30', 'N': '2.30', 'O': '12.30'})

    # -------------------------------------------------------------------------
    # Concurrency
    # -------------------------------------------------------------------------
    # The race is simulated: two real connections would need committed PT companies and charts.

    @mute_logger('odoo.sql_db')
    def test_concurrent_first_prints(self):
        """The second of two concurrent first prints fails with a concurrency error; retried, it is a reprint."""
        invoice = self.issue(self.post(self.make_invoice())).with_user(self.billing_user)
        self.print_pdf(invoice)
        Attachment = self.registry['l10n_pt.attachment']
        search = Attachment.search

        def stale_search(records, domain, *args, **kwargs):
            # The concurrent transaction's view: the original was committed after its snapshot.
            return records.browse() if ('res_id', '=', invoice.id) in domain else search(records, domain, *args, **kwargs)

        with (
            patch.object(Attachment, 'search', stale_search),
            self.assertRaisesRegex(ConcurrencyError, "Concurrent first print"),
            self.env.cr.savepoint(),
        ):
            # Nor has it seen the print version the first print set.
            invoice._l10n_pt_unlocked().l10n_pt_print_version = False
            self.print_pdf(invoice)
        invoice.invalidate_recordset()
        self.assertIn(REPRINT, self.print_pdf(invoice))
        self.assertEqual(len(self.stored_prints(invoice)), 1)

    # -------------------------------------------------------------------------
    # Portal
    # -------------------------------------------------------------------------

    def test_portal_hides_unissued_invoices(self):
        """
        The invoice list and the overdue invoices (counted on /my, paid at once) leave out unissued invoices, and the
        customer is sent back from the page of one; an internal user still sees it.
        """
        issued = self.issue(self.post(self.make_invoice(invoice_date=date(2026, 5, 1), invoice_date_due=date(2026, 5, 31))))
        unissued = self.post(self.make_invoice(invoice_date=date(2026, 5, 2), invoice_date_due=date(2026, 5, 31)))
        overdue = self.env['account.move'].search(L10nPtPortalAccount()._get_overdue_invoices_domain(partner_id=self.partner_pt.id))
        self.assertIn(issued, overdue)
        self.assertNotIn(unissued, overdue)

        self.authenticate('pt_portal', 'pt_portal')
        page = self.url_open('/my/invoices').text
        self.assertIn(issued.name, page)
        self.assertNotIn(unissued.name, page)
        response = self.url_open(f'/my/invoices/{unissued.id}')
        self.assertTrue(response.url.endswith('/my'), response.url)
        response = self.url_open(f'/my/invoices/{issued.id}')
        self.assertEqual(response.status_code, 200)
        self.assertIn(issued.name, response.text)

        self.authenticate(self.env.user.login, self.env.user.login)
        response = self.url_open(f'/my/invoices/{unissued.id}')
        self.assertFalse(response.url.endswith('/my'), response.url)
        self.assertNotIssued(unissued)
