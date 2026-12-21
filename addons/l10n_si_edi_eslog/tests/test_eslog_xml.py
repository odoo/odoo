from odoo import Command, fields
from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.addons.l10n_si_edi_eslog.tests.test_eslog_common import TestL10nSiEslogCommon
from odoo.tests import tagged
from odoo.tools import misc


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestL10nSiEslogXml(TestL10nSiEslogCommon, AccountTestInvoicingCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

    def test_export_invoice_from_account_edi_xml_eslog_complex(self):
        """
        Test content of a generated basic invoice in Slovenian eSlog format.
        """
        self.setup_partner_as_si(self.env.company.partner_id)
        self.setup_partner_as_si_alt(self.partner_a)
        product_b = self.env['product.product'].create({
            'name': 'Product B',
            'default_code': 'PB',
            'lst_price': 200.0,
            'standard_price': 200.0,
        })
        invoice = self.create_move(
            products=[self.product_a, product_b],
            taxes=[
                self.env['account.chart.template'].ref('gd_taxr_1'),
                self.env['account.chart.template'].ref('gd_taxr_2'),
                self.env['account.chart.template'].ref('gd_taxr_3'),
            ],
            discount=[0.0, 10.0, 0.0, -10.0],
        )
        #print("--- DEBUG: generated move values: ---\n",
        #      invoice.amount_untaxed, "\n",
        #      invoice.amount_total, "\n",
        #      invoice.amount_total_in_currency_signed)
        #for line in invoice.invoice_line_ids:
        #    print(" ->", line.amount_currency, line.discount)
        actual_content, _dummy = self.env['account.edi.xml.eslog'].with_context(lang='en_US')._export_invoice(invoice)

        """
        if self.env['ir.module.module'].search([('name', '=', 'product_unspsc'), ('state', '=', 'installed')], limit=1):
            with misc.file_open(f'addons/{self.test_module}/tests/test_files/test_invoice_unspsc_complex.xml', 'wb') as file:
                file.write(actual_content)
                file.close()
        else:
            with misc.file_open(f'addons/{self.test_module}/tests/test_files/test_invoice_complex.xml', 'wb') as file:
                file.write(actual_content)
                file.close()
        return  # """

        if self.env['ir.module.module'].search([('name', '=', 'product_unspsc'), ('state', '=', 'installed')], limit=1):
            test_file = f'addons/{self.test_module}/tests/test_files/test_invoice_unspsc_complex.xml'
        else:
            test_file = f'addons/{self.test_module}/tests/test_files/test_invoice_complex.xml'
        with misc.file_open(test_file, 'rb') as file:
            expected_content = file.read()
        self.assertXmlTreeEqual(
            self.get_xml_tree_from_string(actual_content),
            self.get_xml_tree_from_string(expected_content),
        )

    def test_export_invoice_from_account_edi_xml_eslog_epd(self):
        """
        Test content of a generated invoice with early payment discount in Slovenian eSlog format.
        """
        if self.env['ir.module.module']._get('accountant').state != 'installed':
            self.skipTest("Accountant module is not installed")

        self.setup_partner_as_si(self.env.company.partner_id)
        self.setup_partner_as_si_alt(self.partner_a)
        pay_terms = self.env['account.payment.term'].create({
            'name': '3% Before 15 Days',
            'note': 'Payment terms: 3% Before 15 Days',
            'early_discount': True,
            'discount_days': 15,
            'discount_percentage': 3.0,
            'early_pay_discount_computation': 'included',
            'line_ids': [Command.create({
                'value': 'percent',
                'value_amount': 100.0,
                'nb_days': 30,
            })],
        })
        partner = self.partner_a
        partner.property_payment_term_id = pay_terms.id
        partner.property_supplier_payment_term_id = pay_terms.id

        invoice = self.create_move()
        actual_content, _dummy = self.env['account.edi.xml.eslog'].with_context(lang='en_US')._export_invoice(invoice)

        """
        if self.env['ir.module.module'].search([('name', '=', 'product_unspsc'), ('state', '=', 'installed')], limit=1):
            with misc.file_open(f'addons/{self.test_module}/tests/test_files/test_invoice_unspsc_epd.xml', 'wb') as file:
                file.write(actual_content)
                file.close()
        else:
            with misc.file_open(f'addons/{self.test_module}/tests/test_files/test_invoice_epd.xml', 'wb') as file:
                file.write(actual_content)
                file.close()
        return  # """

        if self.env['ir.module.module'].search([('name', '=', 'product_unspsc'), ('state', '=', 'installed')], limit=1):
            test_file = f'addons/{self.test_module}/tests/test_files/test_invoice_unspsc_epd.xml'
        else:
            test_file = f'addons/{self.test_module}/tests/test_files/test_invoice_epd.xml'
        with misc.file_open(test_file, 'rb') as file:
            expected_content = file.read()
        self.assertXmlTreeEqual(
            self.get_xml_tree_from_string(actual_content),
            self.get_xml_tree_from_string(expected_content),
        )

    def test_export_credit_note_from_account_edi_xml_eslog_simple(self):
        """
        Test content of a generated basic invoice in Slovenian eSlog format.
        """
        self.setup_partner_as_si(self.env.company.partner_id)
        self.setup_partner_as_si_alt(self.partner_a)
        invoice = self.create_move(
            move_type='out_refund',
        )
        actual_content, _dummy = self.env['account.edi.xml.eslog'].with_context(lang='en_US')._export_invoice(invoice)

        """
        if self.env['ir.module.module'].search([('name', '=', 'product_unspsc'), ('state', '=', 'installed')], limit=1):
            with misc.file_open(f'addons/{self.test_module}/tests/test_files/test_credit_note_unspsc_simple.xml', 'wb') as file:
                file.write(actual_content)
                file.close()
        else:
            with misc.file_open(f'addons/{self.test_module}/tests/test_files/test_credit_note_simple.xml', 'wb') as file:
                file.write(actual_content)
                file.close()
        return  # """

        if self.env['ir.module.module'].search([('name', '=', 'product_unspsc'), ('state', '=', 'installed')], limit=1):
            test_file = f'addons/{self.test_module}/tests/test_files/test_credit_note_unspsc_simple.xml'
        else:
            test_file = f'addons/{self.test_module}/tests/test_files/test_credit_note_simple.xml'
        with misc.file_open(test_file, 'rb') as file:
            expected_content = file.read()
        self.assertXmlTreeEqual(
            self.get_xml_tree_from_string(actual_content),
            self.get_xml_tree_from_string(expected_content),
        )

    def test_import_invoice_eslog_complex(self):
        """
        Test that an eSLOG document is imported correctly as invoice
        """
        self.setup_partner_as_si(self.env.company.partner_id)
        self.setup_partner_as_si_alt(self.partner_a)
        self.env['product.product'].create({
            'name': 'Product B',
            'default_code': 'PB',
            'lst_price': 200.0,
            'standard_price': 200.0,
        })
        with misc.file_open(f'addons/{self.test_module}/tests/test_files/test_invoice_complex.xml', 'rb') as file:
            attachment = self.env["ir.attachment"].create({
                "name": "test_invoice.xml",
                "raw": file.read(),
                "type": "binary",
                "mimetype": "application/xml",
            })
        move = self.env['account.move'].create({
            'state': 'draft',
            'move_type': 'out_invoice',
        })
        move._extend_with_attachments(attachment, new=True)
        self.assertRecordValues(move, [{
            'date': fields.Date.to_date("2025-01-01"),
            'invoice_date': fields.Date.to_date("2025-01-01"),
            'l10n_si_process_type': 'P1',
            'l10n_si_reference_type': 'ON',
            'ref': '123456',
            'amount_total': 3352.20,
            'payment_reference': False,
        }])
        self.assertRecordValues(move.partner_id, [{
            'vat': 'SI20000006',
            'name': 'partner_a',
            'street': 'Slovenian Street 2',
            'street2': False,
            'city': 'Other Slovenian City',
            'zip': '5678',
            'email': 'test3@test.test',
        }])
        self.assertEqual(move.currency_id.name, 'EUR')
        self.assertEqual(move.partner_id.country_id.code, 'SI')
        self.assertEqual(len(move.invoice_line_ids), 4)

        self.assertRecordValues(move.invoice_line_ids[0], [{
            'amount_currency': -100.0,
            'quantity': 1.0,
            'discount': 0.0,
        }])
        self.assertRecordValues(move.invoice_line_ids[0].product_id, [{
            'default_code': 'PRA',
            'name': "product_a",
        }])
        self.assertEqual(len(move.invoice_line_ids[0].tax_ids), 1)
        self.assertEqual(move.invoice_line_ids[0].tax_ids[0], self.env['account.chart.template'].ref('gd_taxr_1'))
        self.assertRecordValues(move.invoice_line_ids[0].tax_ids[0], [{
            'amount': 0.0,
        }])

        self.assertRecordValues(move.invoice_line_ids[1], [{
            'amount_currency': -360.0,
            'quantity': 2.0,
            'discount': 10.0,
        }])
        self.assertRecordValues(move.invoice_line_ids[1].product_id, [{
            'default_code': 'PB',
            'name': "Product B",
        }])
        self.assertEqual(len(move.invoice_line_ids[1].tax_ids), 1)
        self.assertEqual(move.invoice_line_ids[1].tax_ids[0], self.env['account.chart.template'].ref('gd_taxr_2'))
        self.assertRecordValues(move.invoice_line_ids[1].tax_ids[0], [{
            'amount': 9.5,
        }])

        self.assertRecordValues(move.invoice_line_ids[2], [{
            'amount_currency': -900.0,
            'quantity': 3.0,
            'discount': 0.0,
        }])
        self.assertRecordValues(move.invoice_line_ids[2].product_id, [{
            'default_code': 'PRA',
            'name': "product_a",
        }])
        self.assertEqual(len(move.invoice_line_ids[2].tax_ids), 1)
        self.assertEqual(move.invoice_line_ids[2].tax_ids[0], self.env['account.chart.template'].ref('gd_taxr_3'))
        self.assertRecordValues(move.invoice_line_ids[2].tax_ids[0], [{
            'amount': 22.0,
        }])

        self.assertRecordValues(move.invoice_line_ids[3], [{
            'amount_currency': -1760.0,
            'quantity': 4.0,
            'discount': -10.0,
        }])
        self.assertRecordValues(move.invoice_line_ids[3].product_id, [{
            'default_code': 'PB',
            'name': "Product B",
        }])
        self.assertEqual(len(move.invoice_line_ids[3].tax_ids), 1)
        self.assertEqual(move.invoice_line_ids[3].tax_ids[0], self.env['account.chart.template'].ref('gd_taxr_1'))
        self.assertRecordValues(move.invoice_line_ids[3].tax_ids[0], [{
            'amount': 0.0,
        }])

    def test_import_bill_eslog_complex(self):
        """
        Test that an eSLOG document is imported correctly as a vendor bill (doc: invoice with flipped customer and supplier)
        """
        self.setup_partner_as_si(self.env.company.partner_id)
        self.setup_partner_as_si_alt(self.partner_a)
        self.env['product.product'].create({
            'name': 'Product B',
            'default_code': 'PB',
            'lst_price': 200.0,
            'standard_price': 200.0,
        })
        with misc.file_open(f'addons/{self.test_module}/tests/test_files/test_bill_complex.xml', 'rb') as file:
            attachment = self.env["ir.attachment"].create({
                "name": "test_bill.xml",
                "raw": file.read(),
                "type": "binary",
                "mimetype": "application/xml",
            })
        move = self.env['account.move'].create({
            'state': 'draft',
            'move_type': 'in_invoice',
        })
        move._extend_with_attachments(attachment, new=True)
        self.assertRecordValues(move, [{
            'date': fields.Date.to_date("2025-01-01"),
            'invoice_date': fields.Date.to_date("2025-01-01"),
            'l10n_si_process_type': 'P1',
            'l10n_si_reference_type': 'ON',
            'ref': '123456',
            'amount_total': 3352.20,
        }])
        self.assertRecordValues(move.partner_id, [{
            'vat': 'SI20000006',
            'name': 'partner_a',
            'street': 'Slovenian Street 2',
            'street2': False,
            'city': 'Other Slovenian City',
            'zip': '5678',
            'email': 'test3@test.test',
        }])
        self.assertEqual(move.currency_id.name, 'EUR')
        self.assertEqual(move.partner_id.country_id.code, 'SI')
        self.assertEqual(len(move.invoice_line_ids), 4)

        self.assertRecordValues(move.invoice_line_ids[0], [{
            'amount_currency': 100.0,
            'quantity': 1.0,
            'discount': 0.0,
        }])
        self.assertRecordValues(move.invoice_line_ids[0].product_id, [{
            'default_code': 'PRA',
            'name': "product_a",
        }])
        self.assertEqual(len(move.invoice_line_ids[0].tax_ids), 1)
        self.assertEqual(move.invoice_line_ids[0].tax_ids[0], self.env['account.chart.template'].ref('gd_taxp_1'))
        self.assertRecordValues(move.invoice_line_ids[0].tax_ids[0], [{
            'amount': 0.0,
        }])

        self.assertRecordValues(move.invoice_line_ids[1], [{
            'amount_currency': 360.0,
            'quantity': 2.0,
            'discount': 10.0,
        }])
        self.assertRecordValues(move.invoice_line_ids[1].product_id, [{
            'default_code': 'PB',
            'name': "Product B",
        }])
        self.assertEqual(len(move.invoice_line_ids[1].tax_ids), 1)
        self.assertEqual(move.invoice_line_ids[1].tax_ids[0], self.env['account.chart.template'].ref('gd_taxp_2'))
        self.assertRecordValues(move.invoice_line_ids[1].tax_ids[0], [{
            'amount': 9.5,
        }])

        self.assertRecordValues(move.invoice_line_ids[2], [{
            'amount_currency': 900.0,
            'quantity': 3.0,
            'discount': 0.0,
        }])
        self.assertRecordValues(move.invoice_line_ids[2].product_id, [{
            'default_code': 'PRA',
            'name': "product_a",
        }])
        self.assertEqual(len(move.invoice_line_ids[2].tax_ids), 1)
        self.assertEqual(move.invoice_line_ids[2].tax_ids[0], self.env['account.chart.template'].ref('gd_taxp_3'))
        self.assertRecordValues(move.invoice_line_ids[2].tax_ids[0], [{
            'amount': 22.0,
        }])

        self.assertRecordValues(move.invoice_line_ids[3], [{
            'amount_currency': 1760.0,
            'quantity': 4.0,
            'discount': -10.0,
        }])
        self.assertRecordValues(move.invoice_line_ids[3].product_id, [{
            'default_code': 'PB',
            'name': "Product B",
        }])
        self.assertEqual(len(move.invoice_line_ids[3].tax_ids), 1)
        self.assertEqual(move.invoice_line_ids[3].tax_ids[0], self.env['account.chart.template'].ref('gd_taxp_1'))
        self.assertRecordValues(move.invoice_line_ids[3].tax_ids[0], [{
            'amount': 0.0,
        }])
