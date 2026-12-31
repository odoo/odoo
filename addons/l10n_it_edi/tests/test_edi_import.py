# Part of Odoo. See LICENSE file for full copyright and licensing details.

import base64
import uuid
from freezegun import freeze_time
from lxml import etree
from unittest.mock import patch

from cryptography.fernet import Fernet

from odoo import fields, sql_db, tools, Command
from odoo.exceptions import ValidationError
from odoo.tests import new_test_user, tagged

from odoo.addons.l10n_it_edi.tests.common import TestItEdi
from odoo.addons.base.tests.files import PDF_RAW
from odoo.addons.account_edi_proxy_client.tests.test_account_edi_proxy_client import TestAccountEdiProxyUser

import logging
_logger = logging.getLogger(__name__)


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestItEdiImport(TestItEdi, TestAccountEdiProxyUser):
    """ Main test class for the l10n_it_edi vendor bills XML import"""
    _test_user_groups = None  # FIXME list needed groups

    fake_test_content = b"""<?xml version="1.0" encoding="UTF-8"?>
        <p:FatturaElettronica
            xmlns:ds="___ignore___"
            xmlns:p="___ignore___"
            xmlns:xsi="___ignore___"
            xsi:schemaLocation="___ignore___"
            versione="FPR12"
        >
        <FatturaElettronicaHeader>
          <DatiTrasmissione>
            <IdTrasmittente>
                <IdPaese>IT</IdPaese>
                <IdCodice>01234560157</IdCodice>
            </IdTrasmittente>
            <ProgressivoInvio>TWICE_TEST</ProgressivoInvio>
          </DatiTrasmissione>
          <CedentePrestatore>
            <DatiAnagrafici>
              <CodiceFiscale>10062090963</CodiceFiscale>
              <Anagrafica>
                <Denominazione>DITTA ALPHA</Denominazione>
              </Anagrafica>
            </DatiAnagrafici>
            <Sede>
                <Indirizzo>VIALE ROMA 543</Indirizzo>
                <CAP>07100</CAP>
                <Comune>SASSARI</Comune>
                <Provincia>SS</Provincia>
                <Nazione>IT</Nazione>
            </Sede>
          </CedentePrestatore>
          <CessionarioCommittente>
            <DatiAnagrafici>
              <CodiceFiscale>01234560157</CodiceFiscale>
              <Anagrafica>
                <Denominazione>DITTA BETA</Denominazione>
              </Anagrafica>
            </DatiAnagrafici>
            <Sede>
                <Indirizzo>Via Teulada</Indirizzo>
                <CAP>20100</CAP>
                <Comune>Milano</Comune>
                <Nazione>IT</Nazione>
            </Sede>
          </CessionarioCommittente>
          </FatturaElettronicaHeader>
          <FatturaElettronicaBody>
            <DatiGenerali>
              <DatiGeneraliDocumento>
                <TipoDocumento>TD02</TipoDocumento>
              </DatiGeneraliDocumento>
            </DatiGenerali>
          </FatturaElettronicaBody>
        </p:FatturaElettronica>"""

    # -----------------------------
    # Vendor bills
    # -----------------------------

    def test_receive_vendor_bill(self):
        """ Test a sample e-invoice file from
        https://www.fatturapa.gov.it/export/documenti/fatturapa/v1.2/IT01234567890_FPR01.xml
        """

        # Added to ensures that a 0.00 unit price from XML is preserved.
        applied_xml = """
            <xpath expr="//FatturaElettronicaBody/DatiBeniServizi/DettaglioLinee" position="after">
                <DettaglioLinee>
                    <NumeroLinea>2</NumeroLinea>
                    <Descrizione>[TEST] Test Product</Descrizione>
                    <Quantita>1.00</Quantita>
                    <PrezzoUnitario>0.00</PrezzoUnitario>
                    <PrezzoTotale>0.00</PrezzoTotale>
                    <AliquotaIVA>22.00</AliquotaIVA>
                </DettaglioLinee>
            </xpath>
        """

        self._assert_import_invoice('IT01234567890_FPR01.xml', [{
            'move_type': 'in_invoice',
            'invoice_date': fields.Date.from_string('2014-12-18'),
            'amount_untaxed': 5.0,
            'amount_tax': 1.1,
            'invoice_line_ids': [
                {
                    'quantity': 5.0,
                    'price_unit': 1.0,
                    'debit': 5.0,
                },
                {
                    'quantity': 1.0,
                    'price_unit': 0.0,
                    'debit': 0.0,
                },
            ],
        }], applied_xml)

    def test_receive_vendor_bill_applies_fiscal_position(self):
        """ The fiscal position set on the bill remaps the taxes decoded from
            the XML, matching what a manual line entry produces.
        """
        company = self.company
        fiscal_position = self.env['account.fiscal.position'].with_company(company).create({
            'name': 'Remap 22% purchase',
        })
        # The tax the importer decodes from a 22% line, before any mapping. The
        # search is the same one _l10n_it_edi_search_tax_for_import runs.
        source_tax = self.env['account.tax'].search([
            *self.env['account.tax']._check_company_domain(company),
            ('amount_type', '=', 'percent'),
            ('amount', '=', 22.0),
            ('type_tax_use', '=', 'purchase'),
            ('l10n_it_exempt_reason', '=', False),
        ]).filtered(
            lambda tax: all(rl.factor_percent >= 0 for rl in tax.invoice_repartition_line_ids)
        )[0]
        # A distinct rate so the importer's search can never select it directly:
        # it can only land on the line through the fiscal position mapping.
        mapped_tax = self.env['account.tax'].with_company(company).create({
            'name': '10% mapped by fiscal position',
            'amount': 10.0,
            'amount_type': 'percent',
            'type_tax_use': 'purchase',
            'fiscal_position_ids': [Command.set(fiscal_position.ids)],
            'original_tax_ids': [Command.set(source_tax.ids)],
        })
        self.env['res.partner'].with_company(company).create({
            'name': 'SELLER FP SRL',
            'vat': 'IT12345670017',
            'l10n_it_codice_fiscale': '12345670017',
            'country_id': self.env.ref('base.it').id,
            'is_company': True,
            'property_account_position_id': fiscal_position.id,
        })

        invoice = self._assert_import_invoice('IT01234567890_FPMAP.xml', [{
            'move_type': 'in_invoice',
            'amount_untaxed': 100.0,
            'invoice_line_ids': [{
                'price_unit': 100.0,
                'tax_ids': mapped_tax.ids,
            }],
        }])
        self.assertEqual(invoice.fiscal_position_id, fiscal_position)

    def test_receive_vendor_bill_sconto_maggiorazione(self):
        """ Test a sample e-invoice file with
        ScontoMaggiorazione on lines
        """
        self._assert_import_invoice('IT01234567890_DISC1.xml', [{
            'move_type': 'in_invoice',
            'invoice_date': fields.Date.from_string('2014-12-18'),
            'amount_untaxed': 28.75,
            'amount_tax': 6.33,
            'invoice_line_ids': [{
                'quantity': 5.0,
                'price_unit': 1.0,
                'discount': 0,
                'debit': 5.0,
            },
            {
                'quantity': 5.0,
                'price_unit': 10.0,
                'discount': 52.5,
                'debit': 23.75,
            },
            {
                'quantity': 1.0,
                'price_unit': 0.0,
                'discount': 0.0,
                'debit': 0.0,
            }],
        }])

    def test_receive_negative_vendor_bill(self):
        """ Same vendor bill as test_receive_vendor_bill but negative unit price """
        self._assert_import_invoice('IT01234567890_FPR02.xml', [{
            'move_type': 'in_invoice',
            'invoice_date': fields.Date.from_string('2014-12-18'),
            'amount_untaxed': -5.0,
            'amount_tax': -1.1,
            'invoice_line_ids': [{
                'quantity': 5.0,
                'price_unit': -1.0,
                'credit': 5.0,
            }],
        }])

    def test_import_refund_with_linked_po(self):
        if self.env['ir.module.module']._get('purchase').state != 'installed':
            self.skipTest("purchase module is not installed")

        default_purchase_tax = self.default_tax.copy({'type_tax_use': 'purchase'})
        product = self.env['product.product'].create({
            'name': 'DESCRIZIONE DELLA FORNITURA',
            'supplier_taxes_id': [Command.set(default_purchase_tax.ids)],
        })
        purchase = self.env['purchase.order'].with_company(self.company).create(
            {
                'partner_id': self.italian_partner_a.id,
                'partner_ref': 'PO-001',
                'order_line': [
                    Command.create({
                        'product_qty': 10.0,
                        'product_id': product.id,
                        'price_unit': 1.0,
                        'name': 'DESCRIZIONE DELLA FORNITURA',
                    }),
                ],
            })
        purchase.button_confirm()

        self._assert_import_invoice('IT01234567890_FPR04.xml', [{
            'move_type': 'in_refund',
            'invoice_origin': purchase.name,
            'invoice_date': fields.Date.from_string('2014-12-18'),
            'amount_untaxed': 5.0,
            'amount_tax': 1.1,
            'is_purchase_matched': True,
            'invoice_line_ids': [{
                'display_type': 'line_section',
                'quantity': 0.0,
                'price_unit': 0.0,
                'credit': 0.0,
            }, {
                'display_type': 'product',
                'quantity': 5.0,
                'price_unit': 1.0,
                'credit': 5.0,
            }],
        }])

    def test_receive_signed_vendor_bill(self):
        """ Test a signed (P7M) sample e-invoice file from
        https://www.fatturapa.gov.it/export/documenti/fatturapa/v1.2/IT01234567890_FPR01.xml
        """
        self._assert_import_invoice('IT01234567890_FPR01.xml.p7m', [{
            'ref': '01234567890',
            'invoice_date': fields.Date.from_string('2014-12-18'),
            'amount_untaxed': 5.0,
            'amount_tax': 1.1,
            'invoice_line_ids': [{
                'quantity': 5.0,
                'price_unit': 1.0,
            }],
        }])

    def test_receive_wrongly_signed_vendor_bill(self):
        """
            Some of the invoices (i.e. those from Servizio Elettrico Nazionale, the
            ex-monopoly-of-energy company) have custom signatures that rely on an old
            OpenSSL implementation that breaks the current one that sees them as malformed,
            so we cannot read those files. Also, we couldn't find an alternative way to use
            OpenSSL to just get the same result without getting the error.

            A new fallback method has been added that reads the ASN1 file structure and
            takes the encoded pkcs7-data tag content out of it, regardless of the
            signature.

            Being a non-optimized pure Python implementation, it takes about 2x the time
            than the regular method, so it's better used as a fallback. We didn't use an
            existing library not to further pollute the dependencies space.

            task-3502910
        """
        with freeze_time('2019-01-01'):
            self._assert_import_invoice('IT09633951000_NpFwF.xml.p7m', [{
                'ref': '333333333333333',
                'invoice_date': fields.Date.from_string('2023-09-08'),
                'amount_untaxed': 39.54,
                'amount_tax': 3.95,
            }])

    def test_import_invoice_with_multiple_same_vat(self):
        (self.italian_partner_a | self.italian_partner_b).update({
            'vat': "IT06655971007",
            'l10n_it_codice_fiscale': '06655971007',
        })
        self._assert_import_invoice('IT01234567892_FPR01.xml', [{
            'partner_id': self.italian_partner_b.id,
        }], move_type="out_invoice")
        self.italian_partner_b.active = False
        self._assert_import_invoice('IT01234567892_FPR01.xml', [{
            'partner_id': self.italian_partner_a.id,
        }], move_type="out_invoice")

    def test_receive_bill_sequence(self):
        """ Ensure that the received bill gets assigned the right sequence. """
        def mock_commit(self):
            pass

        super_create = self.env.registry['account.move'].create
        created_moves = []

        def mock_create(self, vals_list):
            moves = super_create(self, vals_list)
            created_moves.extend(moves)
            return moves

        filename = 'IT01234567890_FPR02.xml'
        with (patch.object(self.proxy_user.__class__, '_decrypt_data', return_value=self.fake_test_content),
              patch.object(sql_db.Cursor, "commit", mock_commit),
              patch.object(self.env.registry['account.move'], 'create', mock_create),
              freeze_time('2019-01-01')):
            self.env['account.move'].with_company(self.company)._l10n_it_edi_process_downloads({
                '999999999': {
                    'filename': filename,
                    'file': "whatever",  # _decrypt_data is patched
                    'key': str(uuid.uuid4()),
                }},
                self.proxy_user,
            )
            self.assertEqual(len(created_moves), 1)

    def test_cron_receives_bill_in_preferred_journal(self):
        """ Ensure that the received bill is in the preferred journal set from the setting. """
        preferred_journal = self.company_data_2['default_journal_purchase'].copy()
        preferred_journal.default_account_id = False
        filename = 'IT01234567890_FPR02.xml'

        with self.assertRaisesRegex(ValidationError, "The Italian default purchase journal requires a default account."):
            self.company.l10n_it_edi_purchase_journal_id = preferred_journal

        preferred_journal.default_account_id = self.company_data_2['default_journal_purchase'].default_account_id.id
        # Retry setting the company's default purchase journal: no error since default_account_id is set
        self.company.l10n_it_edi_purchase_journal_id = preferred_journal

        with tools.file_open(f'{self.module}/tests/import_xmls/{filename}', mode='rb') as fd:
            fake_bill_content = fd.read()

        with (patch.object(self.env.registry['account_edi_proxy_client.user'], '_decrypt_data', return_value=fake_bill_content),
              freeze_time('2019-01-01')):
            self.env['account.move'].with_company(self.company)._l10n_it_edi_process_downloads({
                '999999999': {
                    'filename': filename,
                    'file': "whatever",  # _decrypt_data is patched
                    'key': str(uuid.uuid4()),
                }},
                self.proxy_user,
            )

        imported_bill = self.env['account.move'].with_company(self.company).search([])
        self.assertEqual(len(imported_bill), 1)
        self.assertRecordValues(imported_bill.journal_id, [{
            'id': preferred_journal.id,
            'default_account_id': self.company_data_2['default_journal_purchase'].default_account_id.id,
        }])

    def test_cron_receives_bill_from_another_company(self):
        """ Ensure that when from one of your company, you bill the other, the
        import isn't impeded because of conflicts with the filename """
        other_company = self.company_data['company']
        filename = 'IT01234567890_FPR02.xml'
        def mock_commit(self):
            pass

        invoice = self.env['account.move'].with_company(other_company).create({
            'move_type': 'out_invoice',
            'invoice_line_ids': [
                Command.create({
                    'name': "something not price included",
                    'price_unit': 800.40,
                    'tax_ids': [Command.set(self.company_data['default_tax_sale'].ids)],
                }),
            ],
        })
        self.env['ir.attachment'].with_company(other_company).create({
            'name': filename,
            'raw': self.fake_test_content,
            'res_model': 'account.move',
            'res_id': invoice.id,
            'res_field': 'l10n_it_edi_attachment_file',
        })

        with (patch.object(self.proxy_user.__class__, '_decrypt_data', return_value=self.fake_test_content),
              patch.object(sql_db.Cursor, "commit", mock_commit)):
            self.env['account.move'].with_company(self.company)._l10n_it_edi_process_downloads(
                {'999999999': {
                    'filename': filename,
                    'file': "whatever",  # _decrypt_data is patched
                    'key': str(uuid.uuid4()),
                }},
                self.proxy_user,
            )

        attachment = self.env['ir.attachment'].search([
            ('name', '=', 'IT01234567890_FPR02.xml'),
            ('res_model', '=', 'account.move'),
            ('res_field', '=', 'l10n_it_edi_attachment_file'),
            ('company_id', '=', self.company.id),
        ])
        self.assertTrue(attachment)
        self.assertTrue(self.env['account.move'].browse(attachment.res_id))

    def test_receive_same_vendor_bill_twice(self):
        """ Test that the second time we are receiving an SdiCoop invoice, the second is discarded """

        # Our test content is not encrypted
        ProxyUser = self.env['account_edi_proxy_client.user']
        proxy_user = ProxyUser.create({
            'company_id': self.company.id,
            'proxy_type': 'l10n_it_edi',
            'id_client': str(uuid.uuid4()),
            'edi_identification': ProxyUser._get_proxy_identification(self.company, 'l10n_it_edi'),
            'private_key_id': self.private_key_id.id,
        })

        filename = 'IT01234567890_FPR02.xml'

        def mock_commit(self):
            pass

        with (patch.object(proxy_user.__class__, '_decrypt_data', return_value=self.fake_test_content),
              patch.object(sql_db.Cursor, "commit", mock_commit),
              tools.mute_logger("odoo.addons.l10n_it_edi.models.account_move")):
            for _dummy in range(2):
                processed = self.env['account.move']._l10n_it_edi_process_downloads({
                    '999999999': {
                        'filename': filename,
                        'file': "whatever",  # _decrypt_data is patched
                        'key': str(uuid.uuid4()),
                    }},
                    proxy_user,
                )
                # The Proxy ACK must be sent in both cases of import success and failure.
                self.assertEqual(processed['proxy_acks'], ['999999999'])

        # There should be one attachement with this filename
        attachments = self.env['ir.attachment'].search([
            ('name', '=', 'IT01234567890_FPR02.xml'),
            ('res_model', '=', 'account.move'),
            ('res_field', '=', 'l10n_it_edi_attachment_file'),
        ])
        self.assertEqual(len(attachments), 1)

    def test_receive_bill_on_invoice_with_lines(self):
        """ Posting a FatturaPA file in the chatter of an invoice that already has lines must not decode it """
        bill = self._assert_import_invoice('IT01234567890_FPR01.xml', [{
            'move_type': 'in_invoice',
            'amount_untaxed': 5.0,
        }])
        existing_lines = bill.invoice_line_ids

        with tools.file_open(f'{self.module}/tests/import_xmls/IT01234567890_FPR01.xml', mode='rb') as fd:
            attachment = self.env['ir.attachment'].create({
                'name': 'IT01234567890_FPR01.xml',
                'raw': fd.read(),
            })
        bill.message_post(message_type='comment', attachment_ids=attachment.ids)

        self.assertEqual(bill.invoice_line_ids, existing_lines)
        self.assertTrue(bill.message_ids.filtered(lambda m: m.body and "The invoice already contains lines." in m.body))

    def test_receive_bill_with_global_discount(self):
        applied_xml = """
            <xpath expr="//FatturaElettronicaBody/DatiGenerali/DatiGeneraliDocumento" position="inside">
                <ScontoMaggiorazione>
                    <Tipo>SC</Tipo>
                    <Importo>2</Importo>
                </ScontoMaggiorazione>
            </xpath>
        """

        self._assert_import_invoice('IT01234567890_FPR01.xml', [{
            'invoice_date': fields.Date.from_string('2014-12-18'),
            'amount_untaxed': 5.0,
            'amount_tax': 1.1,
            'invoice_line_ids': [
                {
                    'quantity': 5.0,
                    'name': 'DESCRIZIONE DELLA FORNITURA',
                    'price_unit': 1.0,
                },
            ],
        }], applied_xml)

    def test_receive_bill_bank_account_01(self):
        """ When importing a vendor bill, if IBAN is present and the partner's found,
            the related bank account must be linked or created.
        """
        banksy_partner = self.env['res.partner'].create({
            'name': 'Banksy',
            'vat': 'IT00313371213',
            'l10n_it_codice_fiscale': '00313371213',
            'country_id': self.env.ref('base.it').id,
            'company_id': self.company.id,
            'invoice_edi_format': 'it_edi_xml',
            'is_company': False,
        })

        iban = "IT75F0200839061000400xxxxx"
        applied_xml = f"""
            <xpath expr="//FatturaElettronicaBody/DatiPagamento/DettaglioPagamento" position="inside">
                <IBAN>{iban}</IBAN>
            </xpath>
        """

        # Import but don't check yet
        invoice = self._assert_import_invoice('IT01234567889_FPR03.xml', [{}], applied_xml)

        # Check the created bank account
        partner_bank_account = self.env['res.partner.bank'].search([
            *self.env['res.company']._check_company_domain(self.company),
            ('account_number', '=', iban),
            ('partner_id', '=', banksy_partner.id),
        ])
        self.assertEqual(partner_bank_account, banksy_partner.bank_ids)
        self.assertFalse(partner_bank_account.allow_out_payment)

        # Check the bank account being correct and linked to the invoice
        self.assertRecordValues(invoice, [{
            'partner_id': banksy_partner.id,
            'partner_bank_id': partner_bank_account.id,
            'invoice_date_due': fields.Date.from_string('2015-02-28'),
        }])

        banksy_partner.invalidate_recordset(['is_company'])
        self.assertTrue(invoice.partner_id.is_company)

    def test_receive_bill_bank_account_02(self):
        """ When importing a vendor bill, if IBAN is present but the partner's not found, then:
            - Partner is created
            - Account is created
        """
        self.italian_partner_a.l10n_it_codice_fiscale = '00465840031'
        existing_partners = self.env['res.partner'].search([])
        iban = "IT75F0200839061000400xxxxx"
        invoice = self._assert_import_invoice('IT01234567889_FPR03.xml', [{}], f"""
            <xpath expr="//FatturaElettronicaBody/DatiPagamento/DettaglioPagamento" position="inside">
                <IBAN>{iban}</IBAN>
            </xpath>
        """)
        self.assertRecordValues(invoice.partner_id, [{
            'name': "SOCIETA' ALPHA SRL",
            'street': 'Viale Roma 543',
            'city': 'Sassari',
            'zip': '07100',
            'phone': '321321312',
            'email': 'vacinna@tulullu.it',
            'is_company': True,
        }])
        self.assertTrue(invoice.partner_id not in existing_partners)
        self.assertRecordValues(invoice.partner_bank_id, [{'account_number': iban, 'allow_out_payment': False}])

    def test_receive_bill_bank_account_03(self):
        """Partner retrieved by ``name``, not ``l10n_it_codice_fiscale``
           ``is_company`` must stay False, and not be updated to True
        """
        self.italian_partner_a.l10n_it_codice_fiscale = '00465840031'
        alpha_partner = self.env['res.partner'].create({
            'name': "SOCIETA' ALPHA SRL",
            'country_id': self.env.ref('base.it').id,
            'company_id': self.company.id,
            'invoice_edi_format': 'it_edi_xml',
            'is_company': False,
        })

        # Import but don't check yet
        self._assert_import_invoice('IT01234567889_FPR03.xml', [{}])

        alpha_partner.invalidate_recordset(['is_company'])
        self.assertFalse(alpha_partner.is_company)

    def test_receive_bill_bank_account_riba(self):
        """ When importing a RiBa (MP12) vendor bill, our company's IBAN must not be added to the vendor's bank accounts. """
        vendor = self.env['res.partner'].create({
            'name': "SOCIETA' ALPHA SRL",
            'vat': 'IT00313371213',
            'l10n_it_codice_fiscale': '00313371213',
            'country_id': self.env.ref('base.it').id,
            'is_company': True,
        })
        vendor_bank = self.env['res.partner.bank'].create({
            'partner_id': vendor.id,
            'account_number': 'IT94W0333201600000001112418',
        })
        invoice = self._assert_import_invoice('IT01234567889_FPR03.xml', [{}], f"""
            <xpath expr="//FatturaElettronicaBody/DatiPagamento/DettaglioPagamento/ModalitaPagamento" position="replace">
                <ModalitaPagamento>MP12</ModalitaPagamento>
            </xpath>
            <xpath expr="//FatturaElettronicaBody/DatiPagamento/DettaglioPagamento" position="inside">
                <IBAN>{self.test_bank.account_number}</IBAN>
            </xpath>
        """)
        self.assertEqual(invoice.partner_id, vendor)
        self.assertEqual(vendor.bank_ids, vendor_bank)
        self.assertEqual(invoice.partner_bank_id, vendor_bank)

    def test_receive_bill_bank_account_own_iban(self):
        """ If the IBAN in the XML is one of our own company accounts, it must not be duplicated on the vendor. """
        invoice = self._assert_import_invoice('IT01234567889_FPR03.xml', [{}], f"""
            <xpath expr="//FatturaElettronicaBody/DatiPagamento/DettaglioPagamento" position="inside">
                <IBAN>{self.test_bank.account_number}</IBAN>
            </xpath>
        """)
        self.assertFalse(invoice.partner_bank_id)
        self.assertFalse(invoice.partner_id.bank_ids)
        self.assertEqual(self.env['res.partner.bank'].search([('account_number', '=', self.test_bank.account_number)]), self.test_bank)

    def test_import_due_date_on_issued_invoice(self):
        """ DataScadenzaPagamento and CodicePagamento populate
        invoice_date_due and payment_reference on out_invoice and
        in_refund too. The bank account block stays incoming-only
        and never writes the XML IBAN on res.partner.bank.
        """
        iban = "IT75F0200839061000400xxxxx"
        applied_xml = f"""
            <xpath expr="//FatturaElettronicaBody/DatiPagamento/DettaglioPagamento/DataScadenzaPagamento" position="replace">
                <DataScadenzaPagamento>2020-02-29</DataScadenzaPagamento>
            </xpath>
            <xpath expr="//FatturaElettronicaBody/DatiPagamento/DettaglioPagamento" position="inside">
                <CodicePagamento>REF-OUT-2020-001</CodicePagamento>
                <IBAN>{iban}</IBAN>
            </xpath>
        """
        self._assert_import_invoice(
            'IT01234567890_FPR01.xml',
            [{
                'invoice_date_due': fields.Date.from_string('2020-02-29'),
                'payment_reference': 'REF-OUT-2020-001',
            }],
            applied_xml,
            move_type='out_invoice',
        )
        # Bank account block stays incoming-only: no res.partner.bank
        # carries the XML IBAN.
        self.assertFalse(self.env['res.partner.bank'].search([
            ('account_number', '=', iban),
        ]))

    def test_receive_bill_with_multiple_discounts_in_line(self):
        applied_xml = """
            <xpath expr="//FatturaElettronicaBody/DatiBeniServizi/DettaglioLinee[1]" position="inside">
                <ScontoMaggiorazione>
                    <Tipo>SC</Tipo>
                    <Percentuale>50.00</Percentuale>
                </ScontoMaggiorazione>
                <ScontoMaggiorazione>
                    <Tipo>SC</Tipo>
                    <Percentuale>25.00</Percentuale>
                </ScontoMaggiorazione>
                <ScontoMaggiorazione>
                    <Tipo>SC</Tipo>
                    <Percentuale>20.00</Percentuale>
                </ScontoMaggiorazione>
            </xpath>

            <xpath expr="//FatturaElettronicaBody/DatiBeniServizi/DettaglioLinee[1]/PrezzoTotale" position="replace">
                <PrezzoTotale>1.50000000</PrezzoTotale>
            </xpath>
        """

        self._assert_import_invoice('IT01234567890_FPR01.xml', [{
            'invoice_date': fields.Date.from_string('2014-12-18'),
            'amount_untaxed': 1.5,
            'amount_tax': 0.33,
            'invoice_line_ids': [
                {
                    'quantity': 5.0,
                    'name': 'DESCRIZIONE DELLA FORNITURA',
                    'price_unit': 1.0,
                    'discount': 70.0,
                }
            ],
        }], applied_xml)

    def test_receive_two_bills_in_one_file(self):
        self._assert_import_invoice('IT01234567890_FPR03.xml', [
        {
            'invoice_date': fields.Date.from_string('2014-12-18'),
            'amount_tax': 5.5,
            'amount_untaxed': 25.0,
            'invoice_line_ids': [
                {
                    'name': 'DESCRIZIONE DELLA FORNITURA',
                    'price_unit': 1.0,
                    'quantity': 5.0,
                },
                {
                    'name': 'FORNITURE VARIE PER UFFICIO',
                    'price_unit': 2.0,
                    'quantity': 10.0,
                }
            ],
        },
        {
            'invoice_date': fields.Date.from_string('2014-12-20'),
            'amount_untaxed': 2000.0,
            'amount_tax': 440.0,
            'invoice_line_ids': [{
                'name': 'DESCRIZIONE DEL SERVIZIO',
                'price_unit': 2000.0,
                'quantity': 1.0,
            }],
        },
    ])

    def test_receive_bill_with_maggiorazione_discount(self):
        """ Test a sample e-invoice file with a discount of type MG (Maggiorazione). """
        applied_xml = """
            <xpath expr="//FatturaElettronicaBody/DatiBeniServizi/DettaglioLinee[1]" position="inside">
                <ScontoMaggiorazione>
                    <Tipo>MG</Tipo>
                    <Percentuale>10.00</Percentuale>
                </ScontoMaggiorazione>
            </xpath>

            <xpath expr="//FatturaElettronicaBody/DatiBeniServizi/DettaglioLinee[1]/PrezzoTotale" position="replace">
                <PrezzoTotale>5.50</PrezzoTotale>
            </xpath>
        """

        self._assert_import_invoice('IT01234567890_FPR01.xml', [{
            'invoice_date': fields.Date.from_string('2014-12-18'),
            'amount_untaxed': 5.5,
            'amount_tax': 1.21,
            'invoice_line_ids': [
                {
                    'quantity': 5.0,
                    'name': 'DESCRIZIONE DELLA FORNITURA',
                    'price_unit': 1.0,
                    'discount': -10.000000000000014,
                },
            ],
        }], applied_xml)

    def test_receive_bill_with_discount_rounding_issue(self):
        applied_xml = """
            <xpath expr="//FatturaElettronicaBody/DatiBeniServizi/DettaglioLinee[1]" position="inside">
                <ScontoMaggiorazione>
                    <Tipo>SC</Tipo>
                    <Percentuale>50.00</Percentuale>
                </ScontoMaggiorazione>
            </xpath>

            <xpath expr="//FatturaElettronicaBody/DatiBeniServizi/DettaglioLinee[1]/PrezzoUnitario" position="replace">
                <PrezzoUnitario>11.85</PrezzoUnitario>
            </xpath>
            <xpath expr="//FatturaElettronicaBody/DatiBeniServizi/DettaglioLinee[1]/Quantita" position="replace">
                <Quantita>3</Quantita>
            </xpath>
            <xpath expr="//FatturaElettronicaBody/DatiBeniServizi/DettaglioLinee[1]/PrezzoTotale" position="replace">
                <PrezzoTotale>17.78</PrezzoTotale>
            </xpath>
        """

        self._assert_import_invoice('IT01234567890_FPR01.xml', [{
            'invoice_date': fields.Date.from_string('2014-12-18'),
            'amount_untaxed': 17.78,
            'amount_tax': 3.91,
            'invoice_line_ids': [
                {
                    'quantity': 3.0,
                    'name': 'DESCRIZIONE DELLA FORNITURA',
                    'price_unit': 11.85,
                    'discount': 50.0,
                },
            ],
        }], applied_xml)

    def test_invoice_user_can_compute_is_self_invoice(self):
        """Ensure that a user having only group_account_invoice can compute field l10n_it_edi_is_self_invoice"""
        user = new_test_user(self.env, login='jag', groups='account.group_account_invoice')
        move = self.env['account.move'].create({'move_type': 'in_invoice'})
        move.with_user(user).read(['l10n_it_edi_is_self_invoice'])  # should not raise

    def test_l10n_it_payment_method_correctly_imported(self):
        self._assert_import_invoice('IT01234567890_FPR01.xml', [{
            'move_type': 'in_invoice',
            'invoice_date': fields.Date.from_string('2014-12-18'),
            'amount_untaxed': 5.0,
            'amount_tax': 1.1,
            'invoice_line_ids': [{
                'quantity': 5.0,
                'price_unit': 1.0,
                'debit': 5.0,
            }],
            'l10n_it_payment_method': 'MP01',
        }])

    def test_import_vendor_bill_with_ref_service_valid_tax(self):
        """Ensure that importing vendor bill with a referenced service product, with a service tax of 22% S
        only applies one tax on the product
        """
        sale_tax = self.env['account.tax'].search([('display_name', '=', '22%'), ('type_tax_use', '=', 'sale'), ('company_id', '=', self.company.id)])[0]
        supplier_tax = self.env['account.tax'].search([('display_name', '=', '22% S'), ('type_tax_use', '=', 'purchase'), ('company_id', '=', self.company.id)])[0]
        self.env['product.product'].create({
            'name': 'Servizio tecnico',
            'default_code': 'abcdefgh',
            'type': 'service',
            'list_price': 150.0,
            'taxes_id': [Command.set([sale_tax.id])],
            'supplier_taxes_id': [Command.set([supplier_tax.id])],
        })

        self._assert_import_invoice('IT01234567889_FPR03.xml', [{
            'move_type': 'in_invoice',
            'invoice_date': fields.Date.from_string('2014-12-18'),
            'amount_untaxed': 25.0,
            'amount_tax': 5.5,
        }])

    def test_cron_import_bill_from_another_company_without_conflicts(self):
        """
        Ensure that in a multi-company environment, importing a bill containing products
        restricted to another company does not fail due to company inconsistencies.
        """
        test_product = self.env['product.product'].create({
            'name': 'Test Product',
            'default_code': 'TEST',
            'barcode': 'TEST',
            'standard_price': 75.0,
            'company_id': self.company_data['company'].id,
        })
        self.env['product.supplierinfo'].create({
            'product_id': test_product.id,
            'product_code': 'TEST',
            'partner_id': self.company_data_2["company"].partner_id.id,
        })

        applied_xml = """
            <xpath expr="//FatturaElettronicaBody/DatiBeniServizi/DettaglioLinee" position="after">
                <DettaglioLinee>
                    <NumeroLinea>2</NumeroLinea>
                    <CodiceArticolo>
                        <CodiceTipo>EAN</CodiceTipo>
                        <CodiceValore>TEST</CodiceValore>
                    </CodiceArticolo>
                    <Descrizione>[TEST] Test Product</Descrizione>
                    <Quantita>1.00</Quantita>
                    <PrezzoUnitario>5.00</PrezzoUnitario>
                    <PrezzoTotale>5.00</PrezzoTotale>
                    <AliquotaIVA>22.00</AliquotaIVA>
                </DettaglioLinee>
                <DettaglioLinee>
                    <NumeroLinea>3</NumeroLinea>
                    <CodiceArticolo>
                        <CodiceTipo>INTERNAL</CodiceTipo>
                        <CodiceValore>TEST</CodiceValore>
                    </CodiceArticolo>
                    <Descrizione>[TEST] Test Product</Descrizione>
                    <Quantita>2.00</Quantita>
                    <PrezzoUnitario>4.00</PrezzoUnitario>
                    <PrezzoTotale>8.00</PrezzoTotale>
                    <AliquotaIVA>22.00</AliquotaIVA>
                </DettaglioLinee>
            </xpath>
        """

        self._assert_import_invoice('IT01234567890_FPR01.xml', [{
            'move_type': 'in_invoice',
            'invoice_date': fields.Date.from_string('2014-12-18'),
            'amount_untaxed': 18.0,
            'amount_tax': 3.96,
            'invoice_line_ids': [
                {
                    "product_id": False,
                    'name': 'DESCRIZIONE DELLA FORNITURA',
                    'quantity': 5.0,
                    'price_unit': 1.0,
                    'debit': 5.0,
                },
                {
                    'product_id': False,
                    'name': '[TEST] Test Product',
                    'quantity': 1.0,
                    'price_unit': 5.0,
                    'debit': 5.0,
                },
                {
                    'product_id': False,
                    'name': '[TEST] Test Product',
                    'quantity': 2.0,
                    'price_unit': 4.0,
                    'debit': 8.0,
                },
            ],
        }], applied_xml)

    def test_decrypt_invoice_from_IAP(self):
        filename = "IT123456789012_10001.xml"
        invoice_content = "Invoice content here"
        invoice_content_bytes = invoice_content.encode()
        Move = self.env['account.move'].with_company(self.company)

        symm_encrypted_invoice = Fernet(self.symmetric_key).encrypt(invoice_content_bytes)

        result = Move._l10n_it_edi_check_and_decrypt_content(
            filename=filename,
            content=base64.b64encode(symm_encrypted_invoice),
            key=base64.b64encode(self.asymm_encrypted_symmetric_key),
            proxy_user=self.base_proxy_user,
        )

        self.assertTrue(result)
        result_filename, result_content = result
        self.assertEqual(result_filename, filename)
        self.assertEqual(result_content, invoice_content_bytes)

    def test_receive_bill_with_attachment(self):
        """ Test that a bill with embedded attachments saves attachments and the original xml file."""
        # must build file from scratch in order to check l10n_it_edi_attachment_file
        filename = 'IT01234567890_FPR02.xml'
        embedded_files = {
            'testfile.txt': ('TXT', 'This is a test file.'),
            'testfile2.txt': ('', 'Test file without FormatoAttachment.'),
            'testfile3.xml': ('XML', '<hello>How are you?</hello>'),
        }
        attachments_data = [
            f"""
                <Allegati>
                    <NomeAttachment>{filename}</NomeAttachment>
                    <FormatoAttachment>{extension}</FormatoAttachment>
                    <DescrizioneAttachment>An embedded attachment.</DescrizioneAttachment>
                    <Attachment>{base64.b64encode(raw.encode()).decode()}</Attachment>
                </Allegati>
            """
            for filename, (extension, raw) in embedded_files.items()
        ]
        attachments_str = "\n".join(attachments_data)
        applied_xml = f'<xpath expr="//FatturaElettronicaBody/DatiGenerali" position="after">{attachments_str}</xpath>'

        tree = self.with_applied_xpath(
            etree.fromstring(self.fake_test_content),
            applied_xml
        )
        import_content = etree.tostring(tree)

        # import the xml
        move = self.env['account.move']._l10n_it_edi_process_downloads_attachments(
            self.company,
            [{
                'name': filename,
                'raw': import_content,
                'type': 'binary',
            }])

        # There should be one attachment with this filename, and it should match the original XML.
        it_edi_attachment = self.env['ir.attachment'].search([
            ('name', '=', filename),
            ('res_model', '=', 'account.move'),
            ('res_field', '=', 'l10n_it_edi_attachment_file'),
        ])
        self.assertEqual(len(it_edi_attachment), 1)
        self.assertEqual(move.l10n_it_edi_attachment_name, 'IT01234567890_FPR02.xml')
        self.assertEqual(move.l10n_it_edi_attachment_file.decode(), import_content.decode())

        # ensure that the embedded files are imported correctly
        for filename, (extension, raw) in embedded_files.items():
            chatter_attachments = self.env['ir.attachment'].search([
                ('name', '=', filename),
                ('res_model', '=', 'account.move'),
                ('res_id', '=', move.id),
                ('res_field', '=', False),
            ])
            self.assertEqual(len(chatter_attachments), 1)
            self.assertEqual(chatter_attachments.raw.decode(), raw)

    def test_transaction_id_several_bills_in_fewer_files(self):
        invoices_data = {}
        transaction_ids = [f'{1:0>11}', f'{2:0>11}']
        for filename, transaction_id in zip(('IT01234567890_FPR03.xml', 'IT01234567890_FPR02.xml.p7m'), transaction_ids):
            invoices_data.update({
                transaction_id: {
                    'filename': filename,
                    'file': '',
                    'key': str(uuid.uuid4()),
            }})

        # import the xml
        path = f'{self.module}/tests/import_xmls/IT01234567890_FPR03.xml'
        with tools.file_open(path, mode='rb') as fd:
            import_content = fd.read()

        def mock_commit(self):
            pass

        super_create = self.env.registry['account.move'].create
        created_moves = []

        def mock_create(self, vals_list):
            moves = super_create(self, vals_list)
            created_moves.extend(moves)
            return moves

        with (patch.object(self.proxy_user.__class__, '_decrypt_data', return_value=import_content),
              patch.object(sql_db.Cursor, "commit", mock_commit),
              patch.object(self.env.registry['account.move'], 'create', mock_create),
              freeze_time('2019-01-01')):
            self.env['account.move'].with_company(self.company)._l10n_it_edi_process_downloads(
                invoices_data,
                self.proxy_user,
            )
        moves = self.env['account.move']
        for m in created_moves:
            moves |= m
        self.assertRecordValues(moves, [
            {'l10n_it_edi_attachment_name': 'IT01234567890_FPR03.xml',
            'l10n_it_edi_transaction': f'{1:0>11}',
            },
            {'l10n_it_edi_attachment_name': 'IT01234567890_FPR02.xml.p7m',
            'l10n_it_edi_transaction': f'{2:0>11}',
            },
            {'l10n_it_edi_attachment_name': 'IT01234567890_FPR03_2.xml',
            'l10n_it_edi_transaction': f'{1:0>11}',
            },
            {'l10n_it_edi_attachment_name': 'IT01234567890_FPR02.xml_2.p7m',
            'l10n_it_edi_transaction': f'{2:0>11}',
            },
        ])

    def test_receive_multiple_body_bill_xml_and_p7m(self):
        """ Test the correct import of an XML file containing multiple bodies."""
        single_body_data = {
            'invoice_date': fields.Date.from_string('2026-03-26'),
            'ref': 'INV/2026/00010',
            'amount_untaxed': 750.0,
            'amount_tax': 165.0,
            'amount_total': 915.0,
            'invoice_line_ids': [
                {
                    'name': '[DESK0006] Customizable Desk (Black, Custom) 160x80cm, with large legs',
                    'quantity': 1.0,
                    'price_unit': 750.0,
                },
            ],
        }
        # Check xml file
        self._assert_import_invoice('IT01654010345_10099.xml', [single_body_data] * 3)
        # Check p7m file
        self._assert_import_invoice('IT01654010345_10099.xml.p7m', [single_body_data] * 3)

    def test_import_simplified_invoice_zero_base(self):
        """Test the import of a xml bill where the total amount equals the tax amount (Importo == Imposta)."""

        self._assert_import_invoice('IT01234567890_FPR05.xml', [{
            'move_type': 'in_refund',
            'amount_untaxed': 0.0,
            'invoice_line_ids': [
                {
                    'name': 'IVA ANNO PRECEDENTE',
                    'quantity': 1.0,
                    'price_unit': 9.20,
                },
                {
                    'name': 'TOTALE IMPORTO IN ADDEBITO',
                    'quantity': 1.0,
                    'price_unit': -9.20,
                }
            ],
        }])

    def test_import_pension_fund_specific_natura(self):
        """ Ensure that the pension fund tax is only applied to lines matching the VAT rate and the exemption reason (Natura) """

        pension_tax = self.env['account.tax'].search([
            ('amount', '=', 4.0),
            ('type_tax_use', '=', 'purchase'),
            *self.env['account.tax']._check_company_domain(self.company),
            ('l10n_it_pension_fund_type', '=', 'TC22'),
        ], limit=1)

        applied_xml = """
            <xpath expr="//FatturaElettronicaBody/DatiBeniServizi" position="replace">
                <DatiBeniServizi>
                    <DettaglioLinee>
                        <NumeroLinea>1</NumeroLinea>
                        <Descrizione>Compenso professionale</Descrizione>
                        <Quantita>1.00</Quantita>
                        <PrezzoUnitario>750.00</PrezzoUnitario>
                        <PrezzoTotale>750.00</PrezzoTotale>
                        <AliquotaIVA>0.00</AliquotaIVA>
                        <Natura>N2.1</Natura>
                    </DettaglioLinee>
                    <DettaglioLinee>
                        <NumeroLinea>2</NumeroLinea>
                        <Descrizione>Imposta di bollo</Descrizione>
                        <Quantita>1.00</Quantita>
                        <PrezzoUnitario>2.00</PrezzoUnitario>
                        <PrezzoTotale>2.00</PrezzoTotale>
                        <AliquotaIVA>0.00</AliquotaIVA>
                        <Natura>N1</Natura>
                    </DettaglioLinee>
                    <DatiRiepilogo>
                        <AliquotaIVA>0.00</AliquotaIVA>
                        <Natura>N2.1</Natura>
                        <ImponibileImporto>750.00</ImponibileImporto>
                        <Imposta>0.00</Imposta>
                    </DatiRiepilogo>
                    <DatiRiepilogo>
                        <AliquotaIVA>0.00</AliquotaIVA>
                        <Natura>N1</Natura>
                        <ImponibileImporto>2.00</ImponibileImporto>
                        <Imposta>0.00</Imposta>
                    </DatiRiepilogo>
                </DatiBeniServizi>
            </xpath>
            <xpath expr="//FatturaElettronicaBody/DatiGenerali/DatiGeneraliDocumento/ImportoTotaleDocumento" position="replace">
                <ImportoTotaleDocumento>782.00</ImportoTotaleDocumento>
            </xpath>
            <xpath expr="//FatturaElettronicaBody/DatiPagamento/DettaglioPagamento/ImportoPagamento" position="replace">
                <ImportoPagamento>782.00</ImportoPagamento>
            </xpath>
        """

        invoice = self._assert_import_invoice('IT00470550013_pfun3.xml', [{
            'move_type': 'in_invoice',
            'amount_untaxed': 752.00,
            'amount_tax': 30.00,
            'invoice_line_ids': [
                {'quantity': 1.0, 'price_unit': 750.00},
                {'quantity': 1.0, 'price_unit': 2.00},
            ],
        }], applied_xml)
        self.assertEqual(
            [line.tax_ids for line in invoice.invoice_line_ids],
            [
                self.vat_0_N2_1_purchase | pension_tax,
                self.vat_0_N1_purchase,
            ]
        )

    def test_import_vendor_bill_no_vat_seller(self):
        """Do not match an existing partner with vat='/' when the seller has no IdFiscaleIVA"""

        self.env['res.partner'].create({
            'name': 'Decoy Partner',
            'vat': '/',
            'company_id': self.company.id,
        })
        existing_partners = self.env['res.partner'].search([])

        # Strip IdFiscaleIVA from the seller so _l10n_it_edi_get_partner_info returns vat='/'
        applied_xml = """
            <xpath expr="//CedentePrestatore/DatiAnagrafici/IdFiscaleIVA" position="replace"/>
            <xpath expr="//CedentePrestatore/DatiAnagrafici/CodiceFiscale" position="replace">
                <CodiceFiscale>MRTMTT91D08F205J</CodiceFiscale>
            </xpath>
        """
        invoice = self._assert_import_invoice(
            'IT01234567888_FPR01.xml',
            [{'move_type': 'in_invoice'}],
            applied_xml,
        )

        self.assertNotIn(
            invoice.partner_id, existing_partners,
            "A FatturaPA seller with no VAT number must not match any existing partner "
            "(including partners with '/' as a placeholder VAT). A new partner should be created.",
        )

    def test_generate_pdf_when_xml_does_not_provide_one(self):

        report_cls = self.env.registry['ir.actions.report']
        pre_render_qweb_pdf = report_cls._pre_render_qweb_pdf

        def _pre_render_qweb_pdf(self, *args, **kwargs):
            return pre_render_qweb_pdf(self.with_context(force_report_rendering=True), *args, **kwargs)

        def _run_pdf_engine_without_processing(*args, **kwargs):
            return PDF_RAW

        with (
            patch.object(report_cls, '_pre_render_qweb_pdf', _pre_render_qweb_pdf),
            patch.object(report_cls, '_run_pdf_engine_without_processing', _run_pdf_engine_without_processing),
        ):
            invoice = self._assert_import_invoice('IT01234567890_FPR01.xml', [{'move_type': 'in_invoice'}])
            self.assertEqual(invoice.message_main_attachment_id.mimetype, 'application/pdf')

    # -----------------------------
    # Tax selection on import
    # -----------------------------

    def _tax_selection_ref(self, xmlid):
        return self.env['account.chart.template'].with_company(self.company).with_context(active_test=False).ref(xmlid)

    def _import_tax_selection_bill(self, lines):
        """ Import a bill with the given lines: [(description, rate, natura or None)]. """
        details = ''.join(f"""
            <DettaglioLinee>
                <NumeroLinea>{i}</NumeroLinea>
                <Descrizione>{description}</Descrizione>
                <Quantita>1.00</Quantita>
                <PrezzoUnitario>100.00</PrezzoUnitario>
                <PrezzoTotale>100.00</PrezzoTotale>
                <AliquotaIVA>{rate:.2f}</AliquotaIVA>
                {f'<Natura>{natura}</Natura>' if natura else ''}
            </DettaglioLinee>""" for i, (description, rate, natura) in enumerate(lines, start=1))
        xml = f"""
            <xpath expr="//FatturaElettronicaBody/DatiBeniServizi" position="replace">
                <DatiBeniServizi>{details}</DatiBeniServizi>
            </xpath>
            <xpath expr="//DatiGeneraliDocumento/Numero" position="replace">
                <Numero>{uuid.uuid4().hex[:10]}</Numero>
            </xpath>
        """
        return self._assert_import_invoice('IT01234567890_FPR01.xml', [{'move_type': 'in_invoice'}], xml)

    def _tax_selection_notes(self, bill):
        return ' '.join(bill.message_ids.mapped('body'))

    # ------------------------------------------------------------------
    # Candidates among active taxes
    # ------------------------------------------------------------------

    def test_account_default_tax_wins(self):
        """ Among several candidates, the default tax of the line account wins. """
        second_22 = self.env['account.tax'].with_company(self.company).create({
            'name': '22% second', 'amount': 22.0, 'type_tax_use': 'purchase', 'sequence': 999,
        })
        bill = self._import_tax_selection_bill([("Cancelleria", 22.0, None)])
        account = bill.invoice_line_ids.account_id
        account.tax_ids = second_22
        bill = self._import_tax_selection_bill([("Cancelleria", 22.0, None)])
        self.assertEqual(bill.invoice_line_ids.tax_ids, second_22)

    def test_vendor_history_wins(self):
        """ Among several candidates, the tax used for the vendor on a similar description wins. """
        second_22 = self.env['account.tax'].with_company(self.company).create({
            'name': '22% second', 'amount': 22.0, 'type_tax_use': 'purchase', 'sequence': 999,
        })
        first = self._import_tax_selection_bill([("Consulenza informatica mensile", 22.0, None)])
        self.assertNotEqual(first.invoice_line_ids.tax_ids, second_22, "No history yet: first candidate")
        first.invoice_line_ids.tax_ids = second_22
        first.action_post()

        bill = self._import_tax_selection_bill([
            ("Consulenza informatica mensile", 22.0, None),
            ("Cancelleria", 22.0, None),
        ])
        consulting, stationery = bill.invoice_line_ids.sorted('sequence')
        self.assertEqual(consulting.tax_ids, second_22)
        # Without a similar description, the most recent vendor line carrying a candidate wins.
        self.assertEqual(stationery.tax_ids, second_22)

        # Without any vendor history on the candidates: the first one, as today.
        first.button_draft()
        first.unlink()
        bill = self._import_tax_selection_bill([("Consulenza informatica mensile", 22.0, None)])
        self.assertNotEqual(bill.invoice_line_ids.tax_ids, second_22)

    def test_vendor_history_older_than_last_bills(self):
        """ A candidate used on an old bill is still found after many newer bills of
            the vendor that carry none of the candidates. """
        second_22 = self.env['account.tax'].with_company(self.company).create({
            'name': '22% second', 'amount': 22.0, 'type_tax_use': 'purchase', 'sequence': 999,
        })
        other_rate = self.env['account.tax'].with_company(self.company).create({
            'name': '10% other', 'amount': 10.0, 'type_tax_use': 'purchase',
        })
        old = self._import_tax_selection_bill([("Consulenza informatica mensile", 22.0, None)])
        old.invoice_line_ids.tax_ids = second_22
        old.invoice_date = '2020-01-01'
        old.action_post()

        newer = self.env['account.move'].with_company(self.company).create([{
            'move_type': 'in_invoice',
            'partner_id': old.partner_id.id,
            'journal_id': old.journal_id.id,
            'invoice_date': '2021-01-01',
            'invoice_line_ids': [Command.create({
                'name': "Consulenza informatica mensile",
                'price_unit': 100.0,
                'tax_ids': [Command.set(other_rate.ids)],
            })],
        } for _i in range(101)])
        newer.action_post()

        bill = self._import_tax_selection_bill([("Consulenza informatica mensile", 22.0, None)])
        self.assertEqual(bill.invoice_line_ids.tax_ids, second_22)

    def test_vendor_history_through_fiscal_position(self):
        """ The vendor's past lines carry the taxes after the fiscal position mapping:
            the candidate mapped to the tax found in the history wins. """
        second_22 = self.env['account.tax'].with_company(self.company).create({
            'name': '22% second', 'amount': 22.0, 'type_tax_use': 'purchase', 'sequence': 999,
        })
        fiscal_position = self.env['account.fiscal.position'].with_company(self.company).create({
            'name': 'Remap second 22%',
        })
        # Another rate, so it can only land on the line through the mapping.
        mapped_tax = self.env['account.tax'].with_company(self.company).create({
            'name': '10% mapped', 'amount': 10.0, 'type_tax_use': 'purchase',
            'fiscal_position_ids': [Command.set(fiscal_position.ids)],
            'original_tax_ids': [Command.set(second_22.ids)],
        })
        first = self._import_tax_selection_bill([("Noleggio stampante", 22.0, None)])
        first.partner_id.with_company(self.company).property_account_position_id = fiscal_position
        first.fiscal_position_id = fiscal_position
        first.invoice_line_ids.tax_ids = mapped_tax
        first.action_post()

        bill = self._import_tax_selection_bill([("Noleggio stampante", 22.0, None)])
        self.assertEqual(bill.fiscal_position_id, fiscal_position)
        self.assertEqual(bill.invoice_line_ids.tax_ids, mapped_tax)

    # ------------------------------------------------------------------
    # Never a tax of another rate / kind
    # ------------------------------------------------------------------

    def test_no_candidate_no_other_rate(self):
        """ A 0% line without any matching tax stays without tax, even if the
            history says 22% for that description. """
        first = self._import_tax_selection_bill([("Merce esportata", 22.0, None)])
        first.action_post()
        # N3.3 has no tax at all in the chart.
        bill = self._import_tax_selection_bill([("Merce esportata", 0.0, 'N3.3')])
        self.assertFalse(bill.invoice_line_ids.tax_ids)
        self.assertIn("please check it manually", self._tax_selection_notes(bill))

    def test_pension_fund_never_line_vat(self):
        """ A 4% book purchase never receives '4% INPS'. """
        inps = self._tax_selection_ref('4ainps')
        bill = self._import_tax_selection_bill([("Libro", 4.0, None)])
        line_tax = bill.invoice_line_ids.tax_ids
        self.assertNotIn(inps, line_tax)
        self.assertEqual(line_tax.amount, 4.0)
        self.assertFalse(line_tax.l10n_it_pension_fund_type or line_tax.l10n_it_withholding_type)

    # ------------------------------------------------------------------
    # Archived taxes
    # ------------------------------------------------------------------

    def test_archived_by_default_activated(self):
        tax = self._tax_selection_ref('00a_n31')
        self.assertFalse(tax.active)
        bill = self._import_tax_selection_bill([("Merce", 0.0, 'N3.1')])
        self.assertEqual(bill.invoice_line_ids.tax_ids, tax)
        self.assertTrue(tax.active)
        self.assertIn(f"Tax {tax.name} was archived, it has been activated and applied.", self._tax_selection_notes(bill))

    def test_used_archived_tax_never_activated(self):
        """ A tax archived by default, then used and archived again, is never activated. """
        tax = self._tax_selection_ref('00a_n31')
        tax.active = True
        used = self._import_tax_selection_bill([("Merce", 0.0, 'N3.1')])
        self.assertEqual(used.invoice_line_ids.tax_ids, tax)
        used.action_post()
        tax.active = False
        bill = self._import_tax_selection_bill([("Merce", 0.0, 'N3.1')])
        self.assertFalse(bill.invoice_line_ids.tax_ids)
        self.assertFalse(tax.active)
