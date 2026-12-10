from odoo import Command
from odoo.tests.common import tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon


@tagged('-at_install', 'post_install', 'post_install_l10n')
class TestL10nPeLatamDocTypes(AccountTestInvoicingCommon):

    _test_user_groups = None  # FIXME list needed groups

    @classmethod
    @AccountTestInvoicingCommon.setup_country('pe')
    def setUpClass(cls):
        super().setUpClass()

        cls.company_data['company'].partner_id.write({
            'vat': '20557912879',
        })
        cls.company_data['default_journal_sale'].l10n_latam_use_documents = True
        cls.company_data['default_journal_purchase'].l10n_latam_use_documents = True

        cls.partner_pe_dni, cls.partner_pe_ruc = cls.env['res.partner'].create([
            {
                'name': 'test partner PE DNI',
                'country_id': cls.env.ref('base.pe').id,
                'additional_identifiers': {'PE_DNI': '40000004'},
            },
            {
                'name': 'test partner PE RUC',
                'country_id': cls.env.ref('base.pe').id,
                'vat': '20462509236',
            },
        ])

        cls.product_pe = cls.env['product.product'].create([{
            'name': 'test product PE',
            'lst_price': 1000.0,
            'default_code': 'VAT 22',
        }])

        cls.document_type01 = cls.env.ref('l10n_pe.document_type01').id
        cls.document_type02 = cls.env.ref('l10n_pe.document_type02').id
        cls.document_type07 = cls.env.ref('l10n_pe.document_type07').id
        cls.document_type07b = cls.env.ref('l10n_pe.document_type07b').id
        cls.document_type08 = cls.env.ref('l10n_pe.document_type08').id
        cls.document_type08b = cls.env.ref('l10n_pe.document_type08b').id

    def test_l10n_pe_ubl_import_tax_sunat_code(self):
        xml = b"""<?xml version="1.0" encoding="UTF-8"?>
<Invoice xmlns="urn:oasis:names:specification:ubl:schema:xsd:Invoice-2"
    xmlns:cac="urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2"
    xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2">
  <cbc:UBLVersionID>2.1</cbc:UBLVersionID>
  <cbc:ID>F001-00000001</cbc:ID>
  <cbc:IssueDate>2024-02-13</cbc:IssueDate>
  <cbc:InvoiceTypeCode>01</cbc:InvoiceTypeCode>
  <cbc:DocumentCurrencyCode>PEN</cbc:DocumentCurrencyCode>
  <cac:AccountingSupplierParty>
    <cac:Party>
      <cac:PartyName><cbc:Name>test partner PE RUC</cbc:Name></cac:PartyName>
      <cac:PartyTaxScheme><cbc:CompanyID>20462509236</cbc:CompanyID></cac:PartyTaxScheme>
    </cac:Party>
  </cac:AccountingSupplierParty>
  <cac:LegalMonetaryTotal>
    <cbc:PayableAmount currencyID="PEN">100.00</cbc:PayableAmount>
  </cac:LegalMonetaryTotal>
  <cac:InvoiceLine>
    <cbc:ID>1</cbc:ID>
    <cbc:InvoicedQuantity>1.0</cbc:InvoicedQuantity>
    <cbc:LineExtensionAmount currencyID="PEN">100.00</cbc:LineExtensionAmount>
    <cac:TaxTotal>
      <cbc:TaxAmount currencyID="PEN">0.00</cbc:TaxAmount>
      <cac:TaxSubtotal>
        <cbc:TaxableAmount currencyID="PEN">100.00</cbc:TaxableAmount>
        <cbc:TaxAmount currencyID="PEN">0.00</cbc:TaxAmount>
        <cac:TaxCategory>
          <cbc:Percent>0.00</cbc:Percent>
          <cac:TaxScheme><cbc:ID>9998</cbc:ID><cbc:Name>INA</cbc:Name></cac:TaxScheme>
        </cac:TaxCategory>
      </cac:TaxSubtotal>
    </cac:TaxTotal>
    <cac:Item><cbc:Name>test product PE</cbc:Name></cac:Item>
    <cac:Price><cbc:PriceAmount currencyID="PEN">100.00</cbc:PriceAmount></cac:Price>
  </cac:InvoiceLine>
</Invoice>"""
        attachment = self.env['ir.attachment'].create({'name': 'bill.xml', 'raw': xml})
        bill = self.company_data['default_journal_purchase']._create_document_from_attachment(attachment.ids)
        self.assertEqual(bill.invoice_line_ids.tax_ids.mapped('l10n_pe_edi_tax_code'), ['9998'])

    def test_l10n_pe_document_type(self):
        """Test that the l10n latam document type is correctly set"""

        boleta = self.env['account.move'].create([{
            'partner_id': self.partner_pe_dni.id,
            'move_type': 'out_invoice',
            'journal_id': self.company_data['default_journal_sale'].id,
            'invoice_line_ids': [Command.create({
                'product_id': self.product_pe.id,
                'quantity': 1.0,
                'price_unit': 100.0,
            })]
        }])
        boleta.action_post()

        invoice = self.env['account.move'].create([{
            'partner_id': self.partner_pe_ruc.id,
            'move_type': 'out_invoice',
            'journal_id': self.company_data['default_journal_sale'].id,
            'invoice_line_ids': [Command.create({
                'product_id': self.product_pe.id,
                'quantity': 1.0,
                'price_unit': 100.0,
            })]
        }])
        invoice.action_post()

        self.assertEqual(boleta.l10n_latam_document_type_id.id, self.document_type02, 'Not Boleta')
        self.assertEqual(invoice.l10n_latam_document_type_id.id, self.document_type01, 'Not Invoice')

        # Test that the credit note wizard apply the correct document type
        refund_wizard_boleta = self.env['account.move.reversal']\
            .with_context(active_ids=boleta.ids, active_model='account.move')\
            .create([{
                'reason': 'Mercadería defectuosa',
                'journal_id': boleta.journal_id.id,
            }])
        refund_boleta = self.env['account.move'].browse(refund_wizard_boleta.reverse_moves()['res_id'])
        self.assertRecordValues(refund_boleta, [{
            'l10n_latam_document_type_id': self.document_type07b,
            'l10n_latam_available_document_type_ids': [self.document_type07b],
        }])

        refund_wizard_invoice = self.env['account.move.reversal']\
            .with_context({'active_ids': invoice.ids, 'active_model': 'account.move'})\
            .create([{
                'reason': 'Mercadería defectuosa',
                'journal_id': invoice.journal_id.id,
            }])
        refund_invoice = self.env['account.move'].browse(refund_wizard_invoice.reverse_moves()['res_id'])
        self.assertRecordValues(refund_invoice, [{
            'l10n_latam_document_type_id': self.document_type07,
            'l10n_latam_available_document_type_ids': [self.document_type07],
        }])

        # Test that the debit note wizard apply the correct document type
        debit_note_wizard_boleta = self.env['account.debit.note']\
            .with_context({'active_ids': boleta.ids, 'active_model': 'account.move'})\
            .create([{
                'reason': 'Mercadería defectuosa',
                'journal_id': boleta.journal_id.id,
            }])
        debit_note_boleta = self.env['account.move'].browse(debit_note_wizard_boleta.create_debit()['res_id'])
        self.assertRecordValues(debit_note_boleta, [{
            'l10n_latam_document_type_id': self.document_type08b,
            'l10n_latam_available_document_type_ids': [self.document_type08b],
        }])

        debit_note_wizard_invoice = self.env['account.debit.note']\
            .with_context({'active_ids': invoice.ids, 'active_model': 'account.move'})\
            .create([{
                'reason': 'Mercadería defectuosa',
                'journal_id': invoice.journal_id.id,
            }])
        debit_note_invoice = self.env['account.move'].browse(debit_note_wizard_invoice.create_debit()['res_id'])
        self.assertRecordValues(debit_note_invoice, [{
            'l10n_latam_document_type_id': self.document_type08,
            'l10n_latam_available_document_type_ids': [self.document_type08],
        }])
