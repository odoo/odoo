import re
from datetime import date, datetime
from unittest.mock import patch

from odoo import Command
from odoo.exceptions import RedirectWarning, UserError, ValidationError
from odoo.sql_db import Cursor
from odoo.tests import freeze_time, new_test_user, tagged
from odoo.tools import SQL

from odoo.addons.l10n_pt_certification import _post_init_hook
from odoo.addons.l10n_pt_certification.const import PT_QR_NOT_SUBJECT_EXEMPTION_REASONS
from odoo.addons.l10n_pt_certification.models.account_tax import (
    L10N_PT_TAX_EXEMPTION_MENTIONS,
)
from odoo.addons.l10n_pt_certification.tests.common import TestL10nPtCommon

# Tomorrow at 08:30 UTC, 09:30 in Lisbon (summer time).
TRANSPORT_START = datetime(2026, 6, 16, 8, 30)


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestL10nPtInvoicing(TestL10nPtCommon):
    """
    The life of a PT document, from its number to its corrections and its receipt.

    - Posting numbers an invoice in its AT series, without gap and in date order (Despacho 8632/2014 1.6, 2.2.1;
      Portaria 195/2020).
    - It is issued when first generated for the customer, or annulled (FAQ R23; Despacho 8632/2014 2.1.1).
    - Once issued, it is only corrected by a credit or debit note, or annulled (Despacho 8632/2014 3.3.8; Portaria
      302/2016 4.1.4.19.5).
    - It may be the document its goods travel with, for goods unloaded in Portugal (RBC art. 2(1)(b), 3, 4(1), 4(4)).
    - A payment received is a receipt (RG), issued when posted (Portaria 302/2016 4.4).
    - What it prints and exports about its customer, products and taxes cannot be rewritten once a document carries it
      (Despacho 8632/2014 3.3.3, 3.3.4; Portaria 302/2016 2.2, 2.4).
    """

    # -------------------------------------------------------------------------
    # Numbering
    # -------------------------------------------------------------------------

    def test_first_documents_of_series_as_billing_user(self):
        """
        With billing rights only, a user issues the first documents of the series, each numbered by one gapless sequence.
        Posting an invoice numbers it without issuing it; a receipt is issued when posted, and is not signed.
        """
        invoices = self.post((self.make_invoice() + self.make_invoice()).with_user(self.billing_user))
        self.assertRecordValues(invoices, [
            {'state': 'posted', 'name': name, 'l10n_pt_document_type': 'out_invoice', 'l10n_pt_at_series_id': self.series_ft.id}
            for name in ('FT 2026/00001', 'FT 2026/00002')
        ])
        self.assertNotIssued(invoices)
        self.assertFalse(self.signing.calls)
        self.issue(invoices)
        credit_note = self.issue(self.post(self.reverse(invoices[0])))
        self.assertEqual(credit_note.l10n_pt_document_number, 'NC 2026/00001')
        self.assertIssued(invoices + credit_note)

        self.signing.reset()
        receipt = self.make_receipt(invoices[1])
        self.assertIssued(receipt)
        self.assertRecordValues(receipt, [{
            'l10n_pt_document_type': 'payment_receipt',
            'l10n_pt_at_series_id': self.series_rg.id,
            'l10n_pt_document_number': 'RG 2026/00001',
            'l10n_pt_atcud': f'{self.series_rg.at_code}-00001',
            'l10n_pt_issue_user_id': self.billing_user.id,
            'l10n_pt_issued_on': datetime(2026, 6, 15, 10, 0),
        }])
        self.assertFalse(self.signing.calls['sign_records'])
        # Paid after it was posted, the invoice is no invoice-receipt.
        self.assertEqual(invoices[1].l10n_pt_document_type, 'out_invoice')

        self.assertFalse(invoices.env.su or credit_note.env.su or receipt.env.su)
        for series in self.series_ft + self.series_nc + self.series_rg:
            sequence = self.env['ir.sequence'].search([
                ('code', '=', f'l10n_pt_certification.{series.document_type}_2026_sequence'),
                ('company_id', '=', self.company_pt.id),
            ])
            self.assertRecordValues(sequence, [{'implementation': 'no_gap', 'prefix': f'{series.document_identifier}/', 'padding': 5}])
        with self.assertRaisesRegex(UserError, "The AT Series of a payment being processed, paid or canceled cannot be changed"):
            receipt.l10n_pt_at_series_id = self.series_factory(name='2026B', document_type='payment_receipt')

    def test_document_types(self):
        """
        Each document type is numbered in a series of its own type, and named in the QR code: FT, FS, NC, and FR for an
        invoice fully paid before it is posted.
        """
        invoice = self.issue(self.post(self.make_invoice()))
        simplified = self.issue(self.post(self.make_invoice('out_receipt', partner=False)))
        invoice_receipt = self.make_invoice_receipt()
        credit_note = self.issue(self.post(self.reverse(invoice)))
        for document, prefix, document_type, series in (
            (invoice, 'FT', 'out_invoice', self.series_ft),
            (simplified, 'FS', 'out_receipt', self.series_fs),
            (invoice_receipt, 'FR', 'out_invoice_receipt', self.series_fr),
            (credit_note, 'NC', 'out_refund', self.series_nc),
        ):
            with self.subTest(document_type=document_type):
                name = f'{prefix} 2026/00001'
                self.assertRecordValues(document, [{'name': name, 'l10n_pt_document_type': document_type, 'l10n_pt_at_series_id': series.id}])
                self.assertQrFields(document, {'D': prefix, 'E': 'N', 'G': name})
        vendor_bill = self.post(self.make_invoice('in_invoice', lines=[{'tax_ids': self.tax_purchase_a}]))
        self.assertFalse(vendor_bill.l10n_pt_at_series_id)
        self.assertFalse(vendor_bill.l10n_pt_document_type)

    def test_debit_note(self):
        """A debit note is numbered in an ND series."""
        if 'debit_origin_id' not in self.env['account.move']._fields:
            self.skipTest("account_debit_note is not installed")
        invoice = self.issue(self.post(self.make_invoice()))
        debit_note = self.post(self.make_invoice(debit_origin_id=invoice.id))
        self.assertRecordValues(debit_note, [{'name': 'ND 2026/00001', 'l10n_pt_at_series_id': self.series_nd.id}])

    def test_series_follows_draft_changes(self):
        """
        A draft's series is the one of its journal and type valid on its date. It follows their changes, and is cleared
        when there is none: posting does not check the series' journal.
        """
        self.series_ft.date_end = date(2026, 6, 20)
        series_ft_b = self.series_factory(name='2026B', date_start='2026-06-21')
        other_journal = self.company_data['default_journal_sale'].copy({'code': 'SJ2'})
        other_series = self.series_factory(name='2026J', journal_id=other_journal.id)
        invoice = self.make_invoice()
        self.assertEqual(invoice.l10n_pt_at_series_id, self.series_ft)
        for vals, series in (
            ({'move_type': 'out_receipt'}, self.series_fs),
            ({'move_type': 'out_invoice'}, self.series_ft),
            ({'invoice_date': date(2026, 6, 21)}, series_ft_b),
            ({'invoice_date': date(2027, 1, 4)}, self.env['l10n_pt.at.series']),
            ({'invoice_date': date(2026, 6, 15)}, self.series_ft),
            ({'journal_id': other_journal.id}, other_series),
            ({'journal_id': self.company_data['default_journal_sale'].id}, self.series_ft),
        ):
            with self.subTest(vals=vals):
                invoice.write(vals)
                self.assertEqual(invoice.l10n_pt_at_series_id, series)
        self.assertEqual(self.post(invoice).name, 'FT 2026/00001')

    def test_series_validity_checked_at_posting(self):
        """A series chosen by hand is refused at posting if of another type, ended, or not yet started."""
        future_series = self.series_factory(name='2027', date_start='2027-01-01', date_end=False)
        ended_series = self.series_factory(name='2025', date_start='2025-01-01', date_end='2025-12-31')
        invoice = self.make_invoice()
        for series, message in (
            (self.series_fs, "The series does not match the document type"),
            (future_series, "An inactive series cannot be used"),
            (ended_series, "An inactive series cannot be used"),
        ):
            with self.subTest(series=series.document_identifier):
                invoice.l10n_pt_at_series_id = series
                with self.assertRaisesRegex(UserError, message):
                    self.post(invoice)
        invoice.l10n_pt_at_series_id = self.series_ft
        self.assertEqual(self.post(invoice).name, 'FT 2026/00001')

    def test_missing_series_offers_prefilled_series(self):
        """
        Without a series, posting is refused and offers the series form prefilled from the invoice's sequence,
        under a name no other series of the company holds.
        """
        journal = self.env['account.journal'].create({'name': 'Vendas Loja', 'type': 'sale', 'code': 'LOJA'})
        invoice = self.make_invoice(journal_id=journal.id)
        series_count = self.env['l10n_pt.at.series'].search_count([])
        with self.assertRaisesRegex(RedirectWarning, "There is no AT series for") as cm:
            self.post(invoice)
        self.assertEqual(invoice.state, 'draft')
        self.assertEqual(self.env['l10n_pt.at.series'].search_count([]), series_count)
        action = cm.exception.args[1]
        self.assertEqual(action['res_model'], 'l10n_pt.at.series')
        self.assertEqual({key: value for key, value in action['context'].items() if key.startswith('default_')}, {
            'default_name': 'LOJA2026',
            'default_prefix': 'LOJA',
            'default_document_type': 'out_invoice',
            'default_journal_id': journal.id,
            'default_company_id': self.company_pt.id,
            'default_date_start': '2026-01-01',
            'default_date_end': '2026-12-31',
        })
        # `2026` is FT 2026's, of the default journal: the journal's code makes the name unique.
        series = self.env['l10n_pt.at.series'].with_context(action['context']).create({'at_code': 'ATLOJA2026'})
        self.issue(self.post(invoice))
        self.assertEqual(invoice.l10n_pt_at_series_id, series)
        self.assertEqual(invoice.l10n_pt_atcud, 'ATLOJA2026-00001')

    def test_typed_name_proposes_series_then_renumbered(self):
        """
        The number typed on a draft without series, `<type code> <series>/<number>` (Despacho 8632/2014 2.2.1), names the
        series proposed at posting; once that series exists, posting numbers the invoice in it, in the series' own format.
        """
        journal = self.env['account.journal'].create({'name': 'Vendas Loja', 'type': 'sale', 'code': 'LOJA'})
        invoice = self.make_invoice(journal_id=journal.id)
        with self.assertRaisesRegex(ValidationError, "The document number .* is invalid"):
            invoice.name = 'FT 2026A'
            invoice._onchange_l10n_pt_name()
        invoice.name = 'FT 2026A/1'
        invoice._onchange_l10n_pt_name()
        with self.assertRaisesRegex(RedirectWarning, "There is no AT series for") as cm:
            self.post(invoice)
        context = cm.exception.args[1]['context']
        self.assertEqual((context['default_prefix'], context['default_name']), ('FT', '2026A'))
        series = self.env['l10n_pt.at.series'].with_context(context).create({'at_code': 'ATFT2026A'})
        self.post(invoice)
        self.assertRecordValues(invoice, [{'name': 'FT 2026A/00001', 'l10n_pt_at_series_id': series.id}])

    def test_series_without_at_code_refused(self):
        """No document is numbered in a series before the AT validated it, and no number is consumed: its form opens."""
        self.series_ft.at_code = False
        invoice = self.make_invoice()
        with self.assertRaisesRegex(RedirectWarning, "has no AT validation code yet") as cm:
            self.post(invoice)
        action = cm.exception.args[1]
        self.assertEqual((action['res_model'], action['res_id']), ('l10n_pt.at.series', self.series_ft.id))
        with self.assertRaisesRegex(RedirectWarning, "has no AT validation code yet"):
            self.series_ft._get_at_code()
        self.assertEqual(invoice.state, 'draft')
        self.series_ft.at_code = 'ATLATECODE'
        self.issue(self.post(invoice))
        self.assertEqual(invoice.name, 'FT 2026/00001')
        self.assertEqual(invoice.l10n_pt_atcud, 'ATLATECODE-00001')

    def test_chronology(self):
        """
        No invoice is dated before the last one numbered in its series; once a future-dated one is
        posted, the series waits for its date. Other series are not concerned (Despacho 8632/2014 2.2.2).
        """
        future = self.make_invoice(invoice_date=date(2026, 6, 20))
        self.assertTrue(future.l10n_pt_show_future_date_warning)
        self.post(future)
        self.assertFalse(future.l10n_pt_show_future_date_warning)
        with self.assertRaisesRegex(UserError, "dated earlier than the last document issued in this AT series"):
            self.post(self.make_invoice())
        self.post(self.make_invoice('out_receipt'))
        self.assertEqual(self.post(self.make_invoice(invoice_date=date(2026, 6, 20))).name, 'FT 2026/00002')

    def test_reset_to_draft_keeps_number(self):
        """
        An invoice reset to draft before it is issued keeps its number, series and type; posted again,
        its date must stay between its neighbours'. An issued invoice cannot be reset.
        """
        invoices = self.post(
            self.make_invoice(invoice_date=date(2026, 6, 10))
            + self.make_invoice(invoice_date=date(2026, 6, 12))
            + self.make_invoice(invoice_date=date(2026, 6, 14)),
        )
        middle = invoices[1]
        middle.button_draft()
        self.assertRecordValues(middle, [{
            'state': 'draft', 'name': 'FT 2026/00002', 'l10n_pt_at_series_id': self.series_ft.id,
            'l10n_pt_document_type': 'out_invoice',
        }])
        with self.assertRaisesRegex(UserError, "The AT Series of a posted document cannot be changed"):
            middle.l10n_pt_at_series_id = self.series_factory(name='2026B')
        middle.invoice_date = date(2026, 6, 15)
        with self.assertRaisesRegex(UserError, "its date must stay between those of the invoices numbered right before and after it"):
            self.post(middle)
        middle.invoice_date = date(2026, 6, 13)
        self.post(middle)
        self.assertEqual(middle.name, 'FT 2026/00002')

        self.issue(invoices[0])
        self.assertFalse(invoices[0].show_reset_to_draft_button)
        with self.assertRaisesRegex(UserError, "You cannot reset to draft a Portuguese certified document"):
            invoices[0].button_draft()

    def test_line_rules(self):
        """
        Every priced line has a product and one VAT tax, withholding aside; sections and notes are free;
        no customer line is zero or negative, while vendor bills may have such lines.
        """
        withholding = self.env['account.tax'].create({
            'name': 'Retenção IRS 25%', 'amount': -25.0, 'type_tax_use': 'sale', 'company_id': self.company_pt.id,
        })
        for lines, error, message in (
            ([{'tax_ids': self.env['account.tax']}], ValidationError, "without VAT tax"),
            ([{'tax_ids': self.tax_sale_23 + self.tax_sale_exempt}], ValidationError, "can only carry one tax"),
            ([{'product_id': False, 'name': 'Serviço'}], UserError, "needs a product"),
            ([{'price_unit': 0.0}], ValidationError, "amount of 0 are not allowed"),
            ([{'price_unit': -10.0}], ValidationError, "negative lines"),
        ):
            # A refused line rolls back to the savepoint, or its rows would fail every later check.
            with self.subTest(message=message), self.assertRaisesRegex(error, message), self.env.cr.savepoint():
                self.post(self.make_invoice(lines=lines))
        invoice = self.post(self.make_invoice(lines=[
            {'tax_ids': self.tax_sale_23 + withholding},
            {'display_type': 'line_section', 'name': 'Secção', 'product_id': False, 'tax_ids': self.env['account.tax']},
            {'display_type': 'line_note', 'name': 'Nota', 'product_id': False, 'tax_ids': self.env['account.tax']},
        ]))
        self.assertEqual(invoice.state, 'posted')
        bill = self.post(self.make_invoice('in_invoice', lines=[
            {'tax_ids': self.tax_purchase_a},
            {'price_unit': -10.0, 'tax_ids': self.tax_purchase_a},
            {'price_unit': 0.0, 'tax_ids': self.tax_purchase_a},
        ]))
        self.assertEqual(bill.state, 'posted')

    def test_tax_without_exemption_reason_refused(self):
        """
        A tax charging nothing needs an exemption reason, also one stored before that rule (Despacho 8632/2014 3.2.6). A
        draft lists it with the other SAF-T data it lacks (3.4.1).
        """
        self.tamper(self.tax_sale_exempt, 'l10n_pt_tax_exemption_reason', None)
        product = self._create_product(name='Sem referência')
        product.default_code = False
        invoice = self.make_invoice(lines=[{'product_id': product, 'tax_ids': self.tax_sale_exempt}])
        self.assertIn("no Internal Reference: Sem referência", invoice.l10n_pt_saft_missing_data)
        self.assertIn(self.tax_sale_exempt.name, invoice.l10n_pt_saft_missing_data)
        with self.assertRaisesRegex(ValidationError, "needs a VAT exemption reason"):
            self.post(invoice)
        self.tax_sale_exempt.l10n_pt_tax_exemption_reason = 'M16'
        product.default_code = 'SEMREF'
        self.assertFalse(invoice.l10n_pt_saft_missing_data)
        self.post(invoice)
        self.assertFalse(invoice.l10n_pt_saft_missing_data)

    def test_simplified_invoice_limits(self):
        """A simplified invoice (FS) is limited to 1000 EUR for goods, 100 EUR with services, converted to EUR (CIVA 40(1))."""
        usd = self.setup_other_currency('USD', rates=[('2026-01-01', 2.0)])
        exempt = {'tax_ids': self.tax_sale_exempt}
        for lines, currency, allowed in (
            ([{**exempt, 'price_unit': 1000.0}], None, True),
            ([{**exempt, 'price_unit': 1000.01}], None, False),
            ([{**exempt, 'price_unit': 100.0, 'product_id': self.product_service}], None, True),
            ([{**exempt, 'price_unit': 50.0, 'product_id': self.product_service}, {**exempt, 'price_unit': 60.0}], None, False),
            ([{**exempt, 'price_unit': 1999.0}], usd, True),
        ):
            receipt = self.make_invoice('out_receipt', lines=lines, currency=currency)
            with self.subTest(total=receipt.amount_total, currency=receipt.currency_id.name):
                if allowed:
                    self.assertEqual(self.post(receipt).state, 'posted')
                else:
                    with self.assertRaisesRegex(UserError, "cannot exceed"):
                        self.post(receipt)

    def test_discounts(self):
        """
        Discounts are given as a line discount and a global discount, between 0 and 100 %, combined
        on each line; a core discount given to a line is kept as its line discount.
        """
        invoice = self.make_invoice(
            lines=[{'price_unit': 1234.568, 'l10n_pt_line_discount': 10.0}, {'price_unit': 756.81}],
            l10n_pt_global_discount=10.0,
        )
        self.assertRecordValues(invoice.invoice_line_ids, [
            {'discount': 19.0, 'price_subtotal': 1000.0},
            {'discount': 10.0, 'price_subtotal': 681.13},
        ])
        self.assertRecordValues(invoice, [{'amount_untaxed': 1681.13, 'amount_tax': 386.66, 'amount_total': 2067.79}])

        given = self.make_invoice(lines=[{'discount': 15.0}], l10n_pt_global_discount=10.0)
        self.assertRecordValues(given.invoice_line_ids, [{'l10n_pt_line_discount': 15.0, 'discount': 23.5}])

        # Over 100 %, the line turns negative, which is refused first.
        for vals, message in (
            ({'l10n_pt_global_discount': 101.0}, "between 0% and 100%|negative lines"),
            ({'l10n_pt_global_discount': -1.0}, "between 0% and 100%"),
        ):
            with self.subTest(vals=vals), self.assertRaisesRegex(ValidationError, message), self.env.cr.savepoint():
                self.make_invoice(**vals)
        with self.assertRaisesRegex(ValidationError, "between 0% and 100%"), self.env.cr.savepoint():
            self.make_invoice(lines=[{'l10n_pt_line_discount': 101.0}])

    def test_numbered_name_locked_except_resequencing(self):
        """
        A numbered invoice keeps its name. The gap left by a deleted draft blocks issuing until the later unissued
        invoices are resequenced, after the last issued number.
        """
        invoices = self.post(self.make_invoice() + self.make_invoice() + self.make_invoice() + self.make_invoice())
        with self.assertRaisesRegex(UserError, "cannot be changed"):
            invoices[3].name = 'FT 2026/00009'
        self.issue(invoices[0])
        invoices[1].button_draft()
        invoices[1].unlink()
        with self.assertRaisesRegex(UserError, "has a gap: no invoice holds the numbers 2"):
            self.issue(invoices[2])

        def resequence(moves, first_name):
            return self.env['account.resequence.wizard'].with_context(
                active_model='account.move', active_ids=moves.ids,
            ).create({'first_name': first_name, 'ordering': 'keep'}).resequence()

        with self.assertRaisesRegex(UserError, "Issued Portuguese invoices cannot be resequenced"):
            resequence(invoices[0] + invoices[2], 'FT 2026/00001')
        with self.assertRaisesRegex(UserError, "only be renumbered after its last issued number, 1"):
            resequence(invoices[2:], 'FT 2026/00001')
        resequence(invoices[2:], 'FT 2026/00002')
        self.assertEqual(invoices[2:].mapped('name'), ['FT 2026/00002', 'FT 2026/00003'])
        self.issue(invoices[2:])
        self.assertIssued(invoices[2:])
        self.assertEqual(self.post(self.make_invoice()).name, 'FT 2026/00004')

    # -------------------------------------------------------------------------
    # Issuing
    # -------------------------------------------------------------------------

    def _send(self, invoice):
        return self.env['account.move.send.wizard'].with_user(invoice.env.user).create({
            'move_id': invoice.id,
            'sending_methods': ['email'],
        }).action_send_and_print()

    def _send_from_cron(self, invoices, authors):
        """Send ``invoices`` as the sending cron does, each queued by its user in ``authors``."""
        for invoice, author in zip(invoices, authors):
            invoice.sending_data = {'author_user_id': author.id, 'author_partner_id': author.partner_id.id}
        self.env['account.move.send']._generate_and_send_invoices(invoices, from_cron=True, sending_methods=['email'])

    def test_triggers_issue(self):
        """Handing out an invoice issues it, whichever way: portal preview, download or email; a pro-forma does not."""
        for trigger_name, trigger in (
            ("portal preview", lambda invoice: invoice.preview_invoice()),
            ("download", lambda invoice: invoice._get_invoice_legal_documents('pdf')),
            ("download all", lambda invoice: invoice._get_invoice_legal_documents_all()),
            ("send", self._send),
        ):
            with self.subTest(trigger=trigger_name):
                invoice = self.post(self.make_invoice().with_user(self.billing_user))
                trigger(invoice)
                self.assertIssued(invoice)

        invoice = self.post(self.make_invoice()).with_user(self.billing_user)
        invoice.env['ir.actions.report']._render_qweb_html('account.account_invoices', invoice.ids, data={'proforma': True})
        self.assertNotIssued(invoice)

    def test_issuer_when_no_person_issues(self):
        """
        An invoice issued by no internal person records its salesperson as issuer (the SAF-T's SourceID), a receipt
        that of the invoices it pays, also when it is cancelled. With none, the acting user is recorded.
        """
        system, public = self.env.ref('base.user_root'), self.env.ref('base.public_user')
        invoice = self.post(self.make_invoice(invoice_user_id=self.billing_user.id))
        self.issue(invoice.with_user(system))
        self.assertEqual(invoice.l10n_pt_issue_user_id, self.billing_user)
        # As an online payment creates it: paying its invoices, posted by the post-processing.
        receipt = self.make_payment(invoice)
        self.post(receipt.with_user(system))
        self.assertIssued(receipt)
        self.assertEqual(receipt.l10n_pt_issue_user_id, self.billing_user)
        self.cancel(receipt.with_user(system), '  Pagamento duplicado  ')
        self.assertRecordValues(receipt, [{
            'state': 'canceled',
            'l10n_pt_cancel_reason': 'Pagamento duplicado',
            'l10n_pt_cancel_user_id': self.billing_user.id,
            'l10n_pt_cancel_date': datetime(2026, 6, 15, 10, 0),
            'l10n_pt_document_number': 'RG 2026/00001',
        }])

        invoice = self.post(self.make_invoice(invoice_user_id=self.billing_user.id))
        self.issue(invoice.with_user(public).sudo())
        self.assertEqual(invoice.l10n_pt_issue_user_id, self.billing_user)

        invoice = self.post(self.make_invoice(invoice_user_id=False))
        self.issue(invoice.with_user(system))
        self.assertEqual(invoice.l10n_pt_issue_user_id, system)

    def test_issuing_follows_number_order(self):
        """
        Invoices are issued in number order (Despacho 8632/2014 2.2.1): issuing one first issues those before it, in one
        signing call, and leaves those after it alone. Each records its number, its ATCUD, who issued it and when
        (Portaria 302/2016 4.1.4.3.4). Only the invoice printed counts as printed.
        """
        invoices = self.post(self.make_invoice() + self.make_invoice() + self.make_invoice() + self.make_invoice()).with_user(self.billing_user)
        with freeze_time('2026-06-15 16:45:00'):
            self.print_pdf(invoices[2])
        self.assertIssued(invoices[:3])
        self.assertNotIssued(invoices[3])
        self.assertRecordValues(invoices[:3], [{
            'state': 'posted',
            'l10n_pt_document_number': f'FT 2026/0000{number}',
            'l10n_pt_atcud': f'{self.series_ft.at_code}-0000{number}',
            'l10n_pt_issue_user_id': self.billing_user.id,
            'l10n_pt_issued_on': datetime(2026, 6, 15, 16, 45),
            'l10n_pt_hashed_on': datetime(2026, 6, 15, 16, 45),
        } for number in (1, 2, 3)])
        self.assertFalse(invoices.env.su)
        self.assertEqual(self.signing.calls['sign_records'], 1)
        self.assertEqual(sorted(p['sorting_key'] for p in self.signing.payloads), [1, 2, 3])
        for invoice in invoices[:3]:
            self.assertSignatureValid(invoice)
        self.assertChainVerified(invoices[:3])
        self.assertEqual(invoices.mapped('l10n_pt_print_version'), [False, False, 'original', False])

    def test_cancel_issues_annulled(self):
        """
        Cancelling a numbered invoice not issued yet issues it as annulled, with the reason given: signed, marked in its
        QR code, and never back to draft. The wizard cancels invoices and receipts only.
        """
        invoice = self.post(self.make_invoice().with_user(self.billing_user))
        self.cancel(invoice, '  Cliente errado ')
        self.assertIssued(invoice)
        self.assertSignatureValid(invoice)
        self.assertRecordValues(invoice, [{
            'state': 'cancel',
            'l10n_pt_cancel_reason': 'Cliente errado',
            'l10n_pt_cancel_user_id': self.billing_user.id,
            'l10n_pt_cancel_date': datetime(2026, 6, 15, 10, 0),
        }])
        self.assertQrFields(invoice, {'D': 'FT', 'E': 'A'})
        self.assertFalse(invoice.show_reset_to_draft_button)
        with self.assertRaisesRegex(UserError, "You cannot reset to draft a Portuguese certified document"):
            invoice.button_draft()
        self.assertChainVerified(invoice)
        with self.assertRaisesRegex(UserError, "Only invoices and receipts can be cancelled with this wizard"):
            self.cancel(self.partner_pt.with_user(self.billing_user))

    def test_issued_after_series_ended(self):
        """An invoice posted on its series' last day can be issued after the series ended."""
        self.series_ft.date_end = date(2026, 6, 15)
        invoice = self.post(self.make_invoice()).with_user(self.billing_user)
        with freeze_time('2026-06-16 09:00:00'):
            self.env.invalidate_all()
            self.assertFalse(self.series_ft.active)
            self.issue(invoice)
        self.assertIssued(invoice)
        self.assertEqual(invoice.l10n_pt_atcud, f'{self.series_ft.at_code}-00001')

    def test_issuing_refused(self):
        """
        Printing issues nothing without a valid NIF of the company, or when the signing service cannot be reached, and
        says so. What the QR code lacks is named.
        """
        invoice = self.post(self.make_invoice()).with_user(self.billing_user)
        # Behind the ORM: the partner's VAT check would refuse an invalid NIF.
        self.tamper(self.company_pt.partner_id, 'vat', 'PT123456780')
        self.env.invalidate_all()
        with self.assertRaisesRegex(RedirectWarning, "Please define the VAT on your company"), self.env.cr.savepoint():
            self.print_pdf(invoice)
        with self.assertRaisesRegex(UserError, "(?s)The `VAT` of your company should be defined.*`ATCUD` is not defined.*`hash` is not defined"):
            invoice._l10n_pt_verify_prerequisites_qr_code()
        self.assertFalse(invoice.l10n_pt_qr_code_str)
        self.tamper(self.company_pt.partner_id, 'vat', 'PT123456789')
        self.env.invalidate_all()

        self.signing.available = False
        with self.assertRaisesRegex(UserError, "Unable to connect"), self.env.cr.savepoint():
            self.print_pdf(invoice)
        self.signing.available = True
        self.print_pdf(invoice)
        self.assertIssued(invoice)

    def test_send_from_cron_as_author(self):
        """
        The sending cron issues each invoice as the user who asked for its sending, predecessors included. A series that
        cannot be issued (here, an invoice reset to draft) is not sent, with the reason in the chatter; the others are.
        """
        invoices = self.post(self.make_invoice() + self.make_invoice() + self.make_invoice())
        reset, blocked = self.post(self.make_invoice('out_receipt') + self.make_invoice('out_receipt'))
        reset.button_draft()
        # The blocked series comes first.
        self._send_from_cron(blocked + invoices[1:], [self.billing_user, self.billing_user, self.env.user])
        self.assertIssued(invoices)
        # The first invoice is issued with the second, as the second's author.
        self.assertEqual(
            [invoice.l10n_pt_issue_user_id for invoice in invoices],
            [self.billing_user, self.billing_user, self.env.user],
        )
        self.assertNotIssued(reset + blocked)
        self.assertIn("Issue FS 2026/00001 first", blocked.message_ids[:1].body)

    def test_send_from_cron_signing_unavailable(self):
        """
        From the cron, invoices that cannot be issued are not sent nor retried, with the reason in their chatter;
        while the service is down no later series is tried.
        """
        invoices = self.post(self.make_invoice() + self.make_invoice('out_receipt'))
        self.signing.available = False
        self._send_from_cron(invoices, [self.billing_user] * 2)
        self.assertNotIssued(invoices)
        self.assertEqual(self.signing.calls['sign_records'], 1)
        for invoice in invoices:
            self.assertFalse(invoice.sending_data)
            self.assertIn("could not be issued, so it was not sent", invoice.message_ids[:1].body)

    def test_documents_needing_an_issued_invoice(self):
        """
        The documents that reference an invoice's document number are refused while it is not issued, or issue it
        under `l10n_pt_issue_automatically`.
        """
        invoice = self.post(self.make_invoice()).with_user(self.billing_user)
        with self.assertRaisesRegex(UserError, "A credit note needs these invoices to be issued first"):
            self.reverse(invoice)
        with self.assertRaisesRegex(UserError, "A credit note needs these invoices to be issued first"), self.env.cr.savepoint():
            self.post(invoice._reverse_moves())
        with self.assertRaisesRegex(UserError, "A receipt needs these invoices to be issued first"):
            self.make_receipt(invoice)
        with self.assertRaisesRegex(UserError, "A receipt needs these invoices to be issued first"), self.env.cr.savepoint():
            self.post(self.make_payment(invoice))
        if 'debit_origin_id' in invoice._fields:
            with self.assertRaisesRegex(UserError, "A debit note needs these invoices to be issued first"), self.env.cr.savepoint():
                self.post(self.make_invoice(debit_origin_id=invoice.id))

        payment = self.post(self.make_payment(amount=invoice.amount_total))
        outstanding = payment.move_id.line_ids.filtered(lambda line: line.account_type == 'asset_receivable')
        with self.assertRaisesRegex(UserError, "A payment or reconciliation needs these invoices to be issued first"):
            invoice.js_assign_outstanding_line(outstanding.id)
        self.assertNotIssued(invoice)

        receipt = self.make_receipt(invoice.with_context(l10n_pt_issue_automatically=True))
        self.assertIssued(invoice)
        self.assertIssued(receipt)
        self.assertIn(invoice.payment_state, ('in_payment', 'paid'))

    # -------------------------------------------------------------------------
    # Corrections
    # -------------------------------------------------------------------------

    def test_credit_note_reason_and_origin_required(self):
        """A credit note is not posted without the invoice it rectifies, nor made without a reason."""
        with self.assertRaisesRegex(UserError, "You cannot post a credit note without referencing the original invoice"), self.env.cr.savepoint():
            self.post(self.make_invoice('out_refund'))
        with self.assertRaisesRegex(UserError, "For Credit Notes issued in Portugal, you need to specify a Reason"):
            self.reverse(self.post(self.make_invoice()), reason=False)

    def test_credit_notes_cannot_exceed_original(self):
        """
        The credit notes of an invoice, alone or together, never credit more than it, in quantity or in amount. Once
        fully credited, it is neither credited again nor cancelled.
        """
        invoice = self.issue(self.post(self.make_invoice(lines=[{'quantity': 5}])))

        def assertRefused(credit_note, message, **vals):
            credit_note.invoice_line_ids.write(vals)
            # A refused posting rolls back its request, the number it took included.
            with self.subTest(vals=vals, message=message), self.assertRaisesRegex(UserError, message), self.env.cr.savepoint():
                self.post(credit_note)

        first = self.reverse(invoice)
        assertRefused(first, "quantity exceeding that of the original customer invoice", quantity=6)
        assertRefused(first, "exceeds the amount of the original customer invoice", quantity=5, price_unit=150.0)
        first.invoice_line_ids.write({'quantity': 2, 'price_unit': 100.0})
        self.issue(self.post(first))
        self.assertEqual(first.name, 'NC 2026/00001')

        second = self.reverse(invoice)
        assertRefused(second, "quantity exceeding that of the original customer invoice", quantity=4)
        # 2 x 100 + 3 x 150 credits 650 of 500, within the quantity.
        assertRefused(
            second, f"in conjunction with {first.name} exceeds the amount on the original customer invoice",
            quantity=3, price_unit=150.0,
        )
        # 2 x 100 + 2 x 150 credits the whole 500, with one unit left.
        second.invoice_line_ids.quantity = 2
        self.issue(self.post(second))
        self.assertEqual(invoice.payment_state, 'reversed')
        with self.assertRaisesRegex(UserError, "cannot reverse an invoice that has already been fully reversed or cancelled"):
            invoice.action_reverse()
        with self.assertRaisesRegex(UserError, "cannot cancel an invoice that has already been fully reversed or cancelled"):
            invoice.button_cancel()

    def test_only_posted_credit_notes_count(self):
        """A draft or annulled credit note does not count against the amount of the invoice it credits."""
        invoice = self.issue(self.post(self.make_invoice()))
        self.make_receipt(invoice)
        abandoned = self.reverse(invoice)
        annulled = self.issue(self.post(self.reverse(invoice)))
        annulled.button_cancel()
        replacement = self.issue(self.post(self.reverse(invoice)))
        self.assertRecordValues(abandoned + annulled + replacement, [{'state': 'draft'}, {'state': 'cancel'}, {'state': 'posted'}])

    def test_cancel_refused_while_rectified(self):
        """
        An invoice rectified by a posted credit or debit note, even partly, is annulled only once the note is. Annulled,
        it is neither rectified, even by a note drafted before, nor cancelled again.
        """
        invoice = self.issue(self.post(self.make_invoice(lines=[{'quantity': 2}])))
        credit_note = self.reverse(invoice)
        credit_note.invoice_line_ids.quantity = 1
        self.issue(self.post(credit_note))
        drafted_before = self.reverse(invoice)
        with self.assertRaisesRegex(UserError, f"while a credit or debit note rectifies it. Cancel {credit_note.name} first"):
            invoice.button_cancel()
        credit_note.button_cancel()
        invoice.button_cancel()
        self.assertEqual(invoice.state, 'cancel')
        self.assertSignatureValid(invoice)
        with self.assertRaisesRegex(UserError, "annulled"), self.env.cr.savepoint():
            self.post(drafted_before)
        with self.assertRaisesRegex(UserError, "cannot cancel an invoice that has already been fully reversed or cancelled"):
            invoice.button_cancel()
        with self.assertRaisesRegex(UserError, "cannot reverse an invoice that has already been fully reversed or cancelled"):
            invoice.action_reverse()

        if 'debit_origin_id' in invoice._fields:
            debited = self.issue(self.post(self.make_invoice()))
            debit_note = self.issue(self.post(self.make_invoice(debit_origin_id=debited.id)))
            with self.assertRaisesRegex(UserError, f"Cancel {debit_note.name} first"):
                debited.button_cancel()

    # -------------------------------------------------------------------------
    # Transport document
    # -------------------------------------------------------------------------

    def make_address(self, **vals):
        """A delivery address of ``partner_pt``, in Braga, over which ``vals`` are written."""
        return self.env['res.partner'].create({
            'name': 'Armazém do Cliente',
            'type': 'delivery',
            'parent_id': self.partner_pt.id,
            'street': 'Rua do Armazém 7',
            'city': 'Braga',
            'zip': '4700-001',
            'country_id': self.env.ref('base.pt').id,
            **vals,
        })

    def make_transport_invoice(self, **vals):
        """A draft invoice marked as transport document, starting tomorrow, to an address in Braga."""
        return self.make_invoice(**{
            'l10n_pt_is_transport_document': True,
            'l10n_pt_start_transport_date': TRANSPORT_START,
            'partner_shipping_id': self.make_address().id,
            **vals,
        })

    def test_transport_document_printed(self):
        """The print states both places, referred to as such, and the start in Lisbon time."""
        invoice = self.make_transport_invoice()
        self.assertEqual(invoice.l10n_pt_loading_partner_id, self.company_pt.partner_id)
        self.issue(self.post(invoice))
        self.assertIssued(invoice)
        html = self.preview(invoice)
        for text in ('Local de carga', 'Local de descarga', 'Início do transporte', '16-06-2026 09:30', 'Rua do Armazém 7'):
            self.assertIn(text, html)

    def test_transport_document_refused_unless_it_can_be_one(self):
        """Posting refuses an invoice that cannot be a transport document, and says why."""
        invoice = self.make_transport_invoice()
        for label, vals, reason in (
            ("no start", {'l10n_pt_start_transport_date': False}, "no Start of Transport was entered"),
            ("past start", {'l10n_pt_start_transport_date': datetime(2026, 6, 15, 9, 0)},
             "its Start of Transport, 15-06-2026 10:00, has passed"),
            ("no unloading place", {'partner_shipping_id': False}, "no Unloading Place was entered"),
            ("unloading without street", {'partner_shipping_id': self.make_address(street=False).id},
             "its Unloading Place, .*, has no street$"),
            ("unloading abroad",
             {'partner_shipping_id': self.make_address(city='Madrid', zip='28013', country_id=self.env.ref('base.es').id).id},
             "its Unloading Place is not in Portugal"),
            ("loading without address", {'l10n_pt_loading_partner_id': self.make_address(street=False, city=False).id},
             "its Loading Place, .*, has no street and city$"),
        ):
            with self.subTest(label), self.assertRaisesRegex(UserError, reason), self.env.cr.savepoint():
                invoice.write(vals)
                self.post(invoice)
        with self.assertRaisesRegex(UserError, r"only an invoice \(FT, FR\) can be the transport document"):
            self.post(self.make_transport_invoice(move_type='out_receipt'))

    def test_transport_document_frozen_once_issued(self):
        """What a transport invoice states can change until it is issued, and an issued invoice cannot become one."""
        invoice = self.post(self.make_transport_invoice())
        invoice.button_draft()
        invoice.l10n_pt_start_transport_date = datetime(2026, 6, 16, 14, 0)
        self.issue(self.post(invoice))
        for field_name, value in (
            ('l10n_pt_is_transport_document', False),
            ('l10n_pt_start_transport_date', datetime(2026, 6, 17, 8, 30)),
            ('l10n_pt_loading_partner_id', invoice.partner_shipping_id.id),
            ('partner_shipping_id', self.partner_pt.id),
        ):
            with self.subTest(field=field_name), self.assertRaisesRegex(UserError, "cannot be changed"), self.env.cr.savepoint():
                invoice.write({field_name: value})
        invoice.write({'l10n_pt_start_transport_date': datetime(2026, 6, 16, 14, 0)})

        plain = self.issue(self.post(self.make_invoice()))
        with self.assertRaisesRegex(UserError, "cannot be changed"), self.env.cr.savepoint():
            plain.l10n_pt_is_transport_document = True

    # -------------------------------------------------------------------------
    # Receipts
    # -------------------------------------------------------------------------

    def test_receipt_dates(self):
        """No receipt is dated before the last one of its series, nor outside every RG series."""
        self.post(self.make_payment(date=date(2026, 6, 20)))
        with self.assertRaisesRegex(UserError, "dated earlier than the last document issued in this AT series"):
            self.post(self.make_payment())
        for day in (date(2025, 12, 30), date(2027, 1, 4)):
            with (
                self.subTest(day=day),
                self.assertRaisesRegex(UserError, "Please select a series for this document"),
                self.env.cr.savepoint(),
            ):
                self.make_payment(date=day)

    def test_register_payment_series(self):
        """
        On a customer invoice, Register Payment offers only the journal's RG series valid today; on a vendor bill, it
        posts a payment without AT series.
        """
        self.series_factory(name='2025', document_type='payment_receipt', date_start='2025-01-01', date_end='2025-12-31')
        other_journal = self.company_data['default_journal_bank'].copy({'code': 'BNK9'})
        other_series = self.series_factory(name='2026B', document_type='payment_receipt', journal_id=other_journal.id)
        invoice = self.issue(self.post(self.make_invoice()))
        wizard = self.env['account.payment.register'].with_context(active_model='account.move', active_ids=invoice.ids).create({
            'journal_id': self.company_data['default_journal_bank'].id,
        })
        self.assertEqual(wizard.available_l10n_pt_at_series_ids, self.series_rg)
        self.assertEqual(wizard.l10n_pt_at_series_id, self.series_rg)
        wizard.journal_id = other_journal
        self.assertEqual((wizard.available_l10n_pt_at_series_ids, wizard.l10n_pt_at_series_id), (other_series, other_series))

        bill = self.post(self.make_invoice('in_invoice', lines=[{'tax_ids': self.tax_purchase_a}]))
        payment = self.make_receipt(bill.with_user(self.billing_user))
        self.assertEqual(payment.payment_type, 'outbound')
        self.assertFalse(payment.l10n_pt_at_series_id)
        self.assertFalse(payment.l10n_pt_document_number)

    def test_payment_mechanism(self):
        """Every PT inbound payment method has a mechanism (PaymentMechanism), defaulted from its journal type."""
        bank_line = self.company_data['default_journal_bank'].inbound_payment_method_line_ids[:1]
        cash_line = self.company_data['default_journal_cash'].inbound_payment_method_line_ids[:1]
        self.assertEqual((bank_line.l10n_pt_payment_mechanism, cash_line.l10n_pt_payment_mechanism), ('TB', 'NU'))
        with self.assertRaisesRegex(ValidationError, "Set a payment mechanism"):
            bank_line.l10n_pt_payment_mechanism = False
        # An outbound method needs none: clearing it raises nothing.
        self.company_data['default_journal_bank'].outbound_payment_method_line_ids[:1].l10n_pt_payment_mechanism = False

    # -------------------------------------------------------------------------
    # Master data
    # -------------------------------------------------------------------------

    def _create_us_company(self):
        """A company outside Portugal, without chart of accounts."""
        return self.env['res.company'].create({'name': 'company_us', 'country_id': self.env.ref('base.us').id})

    def test_customer_identity_locked(self):
        """
        Once a document was issued to a customer, its NIF can only be filled in when it was empty or generic; it cannot
        be changed or cleared, nor through one of its contacts. Without NIF, the customer keeps its name until it is
        given one.
        """
        Partner = self.env['res.partner']
        filled_in = Partner.create({'name': 'Cliente Genérico', 'vat': 'PT999999990', 'country_id': self.env.ref('base.pt').id})
        contact = Partner.create({'name': 'Contacto', 'parent_id': self.partner_pt.id, 'type': 'invoice'})
        anonymous = Partner.create({'name': 'Cliente sem NIF'})
        generic = Partner.create({'name': 'Consumidor', 'vat': '999999990'})
        invoices = self.env['account.move'].concat(*(
            self.make_invoice(partner=partner) for partner in (filled_in, contact, anonymous, generic)
        ))
        self.issue(self.post(invoices))

        filled_in.vat = 'PT123456789'
        for partner, vat in ((filled_in, 'PT501964843'), (filled_in, False), (self.partner_pt, 'PT500000000'), (self.partner_pt, False)):
            with self.subTest(partner=partner.name, vat=vat), self.assertRaisesRegex(UserError, "change the VAT number of a partner that already has issued documents"):
                partner.vat = vat
        self.partner_pt.vat = 'pt 501 964 843'
        untouched = Partner.create({'name': 'Sem documentos', 'vat': 'PT501964843'})
        untouched.vat = 'PT123456789'

        for partner in (anonymous, generic):
            with self.subTest(partner=partner.name), self.assertRaisesRegex(UserError, "change the name of a partner without a VAT number"):
                partner.name = 'Outro nome'
        anonymous.write({'name': 'Cliente Identificado', 'vat': 'PT501964843'})
        self.partner_pt.name = 'Cliente PT Renomeado'

    def test_products(self):
        """
        A product name has two characters at least, and is locked once on an issued invoice, not on one only posted;
        every product gets an internal reference, the SAF-T's ProductCode.
        """
        with self.assertRaisesRegex(UserError, "at least 2 characters long"):
            self.env['product.product'].create({'name': 'A'})
        product = self.env['product.product'].create({'name': 'Parafuso Inox'})
        self.assertEqual(product.default_code, f'PARA_{product.id}')
        product.name = 'Parafuso Inox M8'
        invoice = self.post(self.make_invoice(lines=[{'product_id': product}]))
        invoice.button_draft()
        product.name = 'Parafuso Inox M10'
        self.assertFalse(product.l10n_pt_product_name)
        self.issue(self.post(invoice))
        self.assertEqual(product.l10n_pt_product_name, 'Parafuso Inox M10')
        with self.assertRaisesRegex(UserError, "cannot modify the name of a product that has been used"):
            product.name = 'Parafuso'
        with self.assertRaisesRegex(UserError, "at least 2 characters long"):
            self.product_service.name = 'S'

    def test_exemption_reasons(self):
        """
        Each mention fits the SAF-T's TaxExemptionReason (6 to 60 characters), the AT's table holds every reason in
        use, and a PT tax charging nothing needs one.
        """
        self.assertFalse({code: mention for code, mention in L10N_PT_TAX_EXEMPTION_MENTIONS.items() if not 6 <= len(mention) <= 60})
        ChartTemplate = self.env['account.chart.template'].with_company(self.company_pt)
        chart_reasons = {vals.get('l10n_pt_tax_exemption_reason') for vals in ChartTemplate._get_pt_certification_account_tax().values()} - {'', None}
        self.assertTrue(chart_reasons)
        self.assertLessEqual(chart_reasons | set(PT_QR_NOT_SUBJECT_EXEMPTION_REASONS), set(L10N_PT_TAX_EXEMPTION_MENTIONS))
        with self.assertRaisesRegex(ValidationError, "Exempt taxes require an exemption reason"):
            self.env['account.tax'].create({'name': 'Isento', 'amount': 0.0, 'type_tax_use': 'sale'})
        tax = self.env['account.tax'].create({'name': 'Taxa 5%', 'amount': 5.0, 'type_tax_use': 'sale'})
        with self.assertRaisesRegex(ValidationError, "Exempt taxes require an exemption reason"):
            tax.amount = 0.0
        tax.write({'amount': 0.0, 'l10n_pt_tax_exemption_reason': 'M07'})
        with self.assertRaisesRegex(ValidationError, "Exempt taxes require an exemption reason"):
            tax.l10n_pt_tax_exemption_reason = False
        us_company = self._create_us_company()
        us_env = self.env['account.tax'].with_company(us_company).env
        foreign_tax = us_env['account.tax'].create({
            'name': 'Exempt', 'amount': 0.0, 'type_tax_use': 'sale', 'company_id': us_company.id,
            'tax_group_id': us_env['account.tax.group'].create({'name': 'Exempt', 'company_id': us_company.id}).id,
        })
        self.assertFalse(foreign_tax.l10n_pt_tax_exemption_reason)

    def test_pt_users_choose_their_password(self):
        """
        Nobody but a PT user may set its password, an administrator included (Despacho 8632/2014
        3.1.1); one's own password, non-PT users and the superuser are not concerned.
        """
        us_company = self._create_us_company()
        admin = new_test_user(
            self.env, login='pt_admin', groups='base.group_system,base.group_user', company_id=self.company_pt.id,
            company_ids=[Command.set((self.company_pt + us_company).ids)],
        )
        foreign_user = new_test_user(self.env, login='us_user', company_id=us_company.id, company_ids=[Command.set(us_company.ids)])
        with self.assertRaisesRegex(UserError, "users of a Portuguese company choose their own password"):
            self.billing_user.with_user(admin).write({'password': 'escolhida-pelo-admin'})
        wizard = self.env['change.password.wizard'].with_user(admin).with_context(active_model='res.users', active_ids=self.billing_user.ids).create({})
        wizard.user_ids.new_passwd = 'escolhida-pelo-admin'
        with self.assertRaisesRegex(UserError, "users of a Portuguese company choose their own password"):
            wizard.change_password_button()
        self.billing_user.with_user(self.billing_user).change_password('pt_billing_user', 'a-minha-palavra-passe')
        foreign_user.with_user(admin).write({'password': 'not-portuguese'})
        self.billing_user.sudo().write({'password': 'reposta-por-script'})

    def test_post_init_hook(self):
        """Installing completes the taxes of the existing PT companies; one missing from a chart is not created."""
        ChartTemplate = self.env['account.chart.template'].with_company(self.company_pt)
        ChartTemplate.ref('iva_pt_sale_isenta_art9').unlink()
        Tax = self.env['account.tax'].with_context(active_test=False)
        tax_count = Tax.search_count([('company_id', '=', self.company_pt.id)])
        exempt = ChartTemplate.ref('iva_pt_sale_isenta')
        self.tamper(exempt, 'l10n_pt_tax_exemption_reason', None)
        self.tamper(exempt.tax_group_id, 'l10n_pt_tax_category', None)
        # In a savepoint, as a failed install rolls back; as superuser, as an install runs.
        with self.env.cr.savepoint():
            _post_init_hook(self.env(su=True))
        self.assertEqual(exempt.l10n_pt_tax_exemption_reason, 'M10')
        self.assertEqual(exempt.tax_group_id.l10n_pt_tax_category, 'E')
        self.assertFalse(ChartTemplate.ref('iva_pt_sale_isenta_art9', raise_if_not_found=False))
        self.assertEqual(Tax.search_count([('company_id', '=', self.company_pt.id)]), tax_count)

    # -------------------------------------------------------------------------
    # Performance
    # -------------------------------------------------------------------------
    # Measured as independence from the number of documents: exact budgets would move with every PT module.

    def test_series_lookup_per_group(self):
        """The series of drafts are searched once per company, journal, type and date. Only lookups are counted."""
        def series_lookups(count):
            moves = self.env['account.move'].concat(*(self.make_invoice() for _i in range(count)))
            # Drafts get their series when created: clear it, to search again.
            for move in moves:
                self.tamper(move, 'l10n_pt_at_series_id', None)
            self.env.flush_all()
            self.env.invalidate_all()
            queries = []
            execute = Cursor.execute

            def logged_execute(cr, query, params=None, log_exceptions=True):
                queries.append(query.code if isinstance(query, SQL) else str(query))
                return execute(cr, query, params, log_exceptions)

            with patch.object(Cursor, 'execute', logged_execute):
                moves._compute_l10n_pt_at_series_id()
            self.assertEqual(moves.l10n_pt_at_series_id, self.series_ft)
            lookups = len([q for q in queries if re.search(r'FROM "(account_move|l10n_pt_at_series)" WHERE', q)])
            # A pattern matching no lookup would make the counts compare nothing.
            self.assertGreater(lookups, 0)
            return lookups

        self.assertEqual(series_lookups(1), series_lookups(3))
