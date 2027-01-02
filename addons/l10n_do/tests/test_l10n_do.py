# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import Command
from odoo.tests import tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestL10nDo(AccountTestInvoicingCommon):

    @classmethod
    @AccountTestInvoicingCommon.setup_country('do')
    def setUpClass(cls):
        super().setUpClass()
        cls.ecf_31 = cls.env.ref('l10n_do.ecf_31')

    def test_l10n_do_get_ncf(self):
        """ _l10n_do_get_ncf keeps the document type prefix when l10n_latam_use_documents is enabled. """
        sale_journal = self.company_data['default_journal_sale']
        sale_journal.l10n_latam_use_documents = True
        inv_with_docs = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': self.partner_a.id,
            'journal_id': sale_journal.id,
            'l10n_latam_document_type_id': self.ecf_31.id,
            'l10n_latam_document_number': '0000000001',
            'invoice_line_ids': [Command.create({'product_id': self.product_a.id, 'price_unit': 100.0})],
        })
        self.assertEqual(inv_with_docs.l10n_latam_document_number, '0000000001')
        self.assertEqual(inv_with_docs._l10n_do_get_ncf(), 'E310000000001')

        # Already-prefixed outbound document number is not prefixed twice.
        inv_prefixed = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': self.partner_a.id,
            'journal_id': sale_journal.id,
            'l10n_latam_document_type_id': self.ecf_31.id,
            'l10n_latam_document_number': 'E310000000002',
            'invoice_line_ids': [Command.create({'product_id': self.product_a.id, 'price_unit': 100.0})],
        })
        self.assertEqual(inv_prefixed._l10n_do_get_ncf(), 'E310000000002')

        # Already-prefixed purchase document numbers (including B-series) are not prefixed twice.
        purchase_journal = self.company_data['default_journal_purchase']
        purchase_journal.l10n_latam_use_documents = True
        for number in ('E310000000002', 'B0100000002'):
            bill_prefixed = self.env['account.move'].create({
                'move_type': 'in_invoice',
                'partner_id': self.partner_a.id,
                'journal_id': purchase_journal.id,
                'l10n_latam_document_type_id': self.ecf_31.id,
                'l10n_latam_document_number': number,
                'invoice_line_ids': [Command.create({'product_id': self.product_a.id, 'price_unit': 100.0})],
            })
            self.assertEqual(bill_prefixed._l10n_do_get_ncf(), number)

        # Unnumbered drafts return ''.
        inv_draft = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': self.partner_a.id,
            'journal_id': sale_journal.id,
            'l10n_latam_document_type_id': self.ecf_31.id,
            'invoice_line_ids': [Command.create({'product_id': self.product_a.id, 'price_unit': 100.0})],
        })
        self.assertEqual(inv_draft._l10n_do_get_ncf(), '')

        # Without LATAM documents, fall back to ref; empty recordset returns ''.
        purchase_journal.l10n_latam_use_documents = False
        bill_no_docs = self.env['account.move'].create({
            'move_type': 'in_invoice',
            'partner_id': self.partner_a.id,
            'journal_id': purchase_journal.id,
            'ref': 'B0100000001',
            'invoice_line_ids': [Command.create({'product_id': self.product_a.id, 'price_unit': 100.0})],
        })
        self.assertEqual(bill_no_docs._l10n_do_get_ncf(), 'B0100000001')
        self.assertEqual(self.env['account.move']._l10n_do_get_ncf(), '')
