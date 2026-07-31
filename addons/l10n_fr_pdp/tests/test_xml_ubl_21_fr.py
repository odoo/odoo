from lxml import etree
from contextlib import closing
from unittest.mock import patch

from odoo import Command
from odoo.models import fields
from odoo.tests import tagged

from odoo.addons.l10n_fr_pdp.models.account_edi_xml_ubl_21_fr import CPRO_INVOICE_IDENTIFIER
from .common import FAKE_UUID, TestL10nFrPdpCommon


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestL10nFrPdpXml(TestL10nFrPdpCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.ubl_namespaces = {
            'cbc': "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2",
            'cac': "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2",
        }

    @classmethod
    def subfolders(cls):
        return 'ubl_21_fr', 'invoice', 'fr'

    def test_export_invoice_partner_fr(self):
        for use_cen16931_builder in ('True', 'False'):
            with self.subTest(use_cen16931_builder=use_cen16931_builder), closing(self.env.cr.savepoint()):
                self.env['ir.config_parameter'].sudo().set_param('l10n_fr_pdp.use_cen16931_builder', use_cen16931_builder)
                invoice = self._create_french_invoice()
                invoice.action_post()
                self._send_patched(invoice)
                self._assert_invoice_ubl_file(invoice, "ubl_21_fr_out_invoice")

    def test_export_invoice_partner_fr_tax_unit(self):
        """
        Under French Single Taxpayer Group rules (Assujetti Unique, CGI art. 256 C):
        - BT-29 (Seller identifier): The Single Taxpayer Group's 9-digit SIREN must appear
          under cac:PartyIdentification with schemeID "0231" (BR-FR-32).
        - BT-21/BT-22: Mandatory note #TXD#MEMBRE_ASSUJETTI_UNIQUE must appear (BR-FR-CO-14).
        - BG-11 (Tax Representative): cac:TaxRepresentativeParty must be present and contain
          the Single Taxpayer Group's VAT under BT-63 (BR-FR-CO-15), along with name (BT-62)
          and postal address (BG-12).
        - BT-31: The member company's own VAT remains under cac:AccountingSupplierParty.
        """
        self.ensure_installed('account_reports')
        other_company = self.env['res.company'].create({
            'name': 'Company 2',
            'country_id': self.env.ref('base.fr').id,
            'currency_id': self.env.company.currency_id.id,
        })
        self.env['account.tax.unit'].create({  # noqa: OLS03001
            'name': 'company_1_data',
            'country_id': self.env.ref('base.fr').id,
            'vat': 'FR05677404089',
            'company_ids': [Command.set((self.env.company + other_company).ids)],
            'main_company_id': self.env.company.id,
        })

        for use_cen16931_builder in ('True', 'False'):
            with self.subTest(use_cen16931_builder=use_cen16931_builder), closing(self.env.cr.savepoint()):
                self.env['ir.config_parameter'].sudo().set_param('l10n_fr_pdp.use_cen16931_builder', use_cen16931_builder)
                invoice = self._create_french_invoice()
                invoice.action_post()
                self._send_patched(invoice)
                self._assert_invoice_ubl_file(invoice, "ubl_21_fr_out_invoice_tax_unit")

    def test_export_invoice_partner_fr_foreign_tax_units(self):
        """ Tax units of other countries are not French Single Taxpayer Groups: they must be ignored. """
        self.ensure_installed('account_reports')
        other_company = self.env['res.company'].create({
            'name': 'Company 2',
            'country_id': self.env.ref('base.fr').id,
            'currency_id': self.env.company.currency_id.id,
        })
        self.env['account.tax.unit'].create([  # noqa: OLS03001
            {
                'name': f'Unit {country_code}',
                'country_id': self.env.ref(f'base.{country_code.lower()}').id,
                'vat': vat,
                'company_ids': [Command.set((self.env.company + other_company).ids)],
                'main_company_id': self.env.company.id,
            }
            for country_code, vat in (('DE', 'DE123456788'), ('ES', 'ESA12345674'))
        ])

        invoice = self._create_french_invoice()
        invoice.action_post()
        self._send_patched(invoice)
        self._assert_invoice_ubl_file(invoice, "ubl_21_fr_out_invoice")

    def test_export_invoice_line_discount(self):
        """ A discounted invoice line should be exported as an AllowanceCharge on the line. """
        invoice = self._create_french_invoice()
        invoice.invoice_line_ids[0].discount = 10.0
        invoice.action_post()
        self._send_patched(invoice)
        self._assert_invoice_ubl_file(invoice, "ubl_21_fr_out_invoice_discount")

    def test_export_invoice_global_discount(self):
        """ A document-level (sale order) discount should be exported as a document AllowanceCharge. """
        order = self._create_sale_order()
        self._apply_sale_order_discount(order, 'percent', 10)
        invoice = self._create_final_invoice(order, post=True)
        self._send_patched(invoice)
        self._assert_invoice_ubl_file(invoice, "ubl_21_fr_out_invoice_global_discount")

    def test_import_invoice_partner_fr(self):
        """ Export a plain invoice, re-import it as a bill, check it comes back. """
        invoice = self._create_french_invoice()
        invoice.action_post()

        xml_content, errors = self.env['account.edi.xml.ubl_21_fr']._export_invoice(invoice)
        self.assertFalse(errors)

        xml_attachment = self.env['ir.attachment'].create({
            'raw': xml_content,
            'name': 'test_invoice.xml',
        })
        imported_invoice = self._import_invoice_as_attachment_on(
            attachment=xml_attachment,
            journal=self.company_data['default_journal_purchase'],
        )

        self.assertEqual(imported_invoice.move_type, 'in_invoice')
        self.assertEqual(len(imported_invoice.invoice_line_ids), len(invoice.invoice_line_ids))
        self.assertEqual(imported_invoice.amount_untaxed, invoice.amount_untaxed)
        self.assertEqual(imported_invoice.amount_total, invoice.amount_total)

    def test_export_invoice_partner_fr_without_pdp(self):
        """
        A French Peppol proxy user must have the BR-FR-05 mandatory notes
        (`PMT`, `PMD`, `AAB`) included in the `ubl_21_fr` exported XML.
        The export is tested directly rather than via send, as the patched
        send does not allow verifying the XML content in all versions.
        """
        self.env.company._reset_peppol_configuration()
        # To be able to generate the same XML as in `test_export_invoice_partner_fr`
        self.env.company.write({
            'peppol_eas': '0225',
            'peppol_endpoint': '968515759_96851575905899',
        })
        # Simulate a company that isn't connected to the PDP proxy at all
        self.proxy_user.unlink()

        invoice = self._create_french_invoice()
        invoice.action_post()

        wizard = self.create_send_and_print(invoice, sending_methods=['manual'], extra_edis=['ubl_21_fr'])
        wizard.action_send_and_print()
        self._assert_invoice_ubl_file(invoice, "ubl_21_fr_out_invoice")

    def test_export_rounding(self):
        """Test that the unit prices have at most 6 decimals. """
        for use_cen16931_builder in ('True', 'False'):
            with self.subTest(use_cen16931_builder=use_cen16931_builder), closing(self.env.cr.savepoint()):
                self.env['ir.config_parameter'].sudo().set_param('l10n_fr_pdp.use_cen16931_builder', use_cen16931_builder)
                invoice = self._create_french_invoice(invoice_line_ids=[Command.create({
                    'product_id': self.product_a.id,
                    'quantity': 6.0,
                    'price_unit': 60.0,
                    'discount': 33.33,
                })])
                invoice.action_post()
                self._send_patched(invoice)
                self._assert_invoice_ubl_file(invoice, "ubl_21_fr_out_invoice_rounding")

    def test_export_invoice_early_payment_discount(self):
        """ A mixed early payment discount term should be exported as a document AllowanceCharge."""
        for use_cen16931_builder in ('True', 'False'):
            with self.subTest(use_cen16931_builder=use_cen16931_builder), closing(self.env.cr.savepoint()):
                self.env['ir.config_parameter'].sudo().set_param('l10n_fr_pdp.use_cen16931_builder', use_cen16931_builder)
                invoice = self._create_french_invoice(
                    invoice_payment_term_id=self._create_mixed_early_payment_term().id,
                )
                invoice.action_post()
                self._send_patched(invoice)
                self._assert_invoice_ubl_file(invoice, "ubl_21_fr_out_invoice_early_payment_discount")

    def test_export_invoice_foreign_currency(self):
        """
        For a foreign-currency invoice, the tax amount must also be reported in the company's
        accounting currency (BR-FR-CO-12), without duplicating the tax breakdown (TaxSubtotal).
        """
        for use_cen16931_builder in ('True', 'False'):
            with self.subTest(use_cen16931_builder=use_cen16931_builder), closing(self.env.cr.savepoint()):
                self.env['ir.config_parameter'].sudo().set_param('l10n_fr_pdp.use_cen16931_builder', use_cen16931_builder)
                currency = self.setup_other_currency('USD')
                invoice = self._create_french_invoice(currency_id=currency.id)
                invoice.action_post()
                self._send_patched(invoice)
                self._assert_invoice_ubl_file(invoice, "ubl_21_fr_out_invoice_foreign_currency")

    def test_export_invoice_BR_S_08_tax_subtotal_taxable_amount(self):
        """ [BR-S-08] The TaxSubtotal taxable amount must equal the sum of the invoice line
        net amounts sharing that tax category, even when fixed taxes included in the base
        amount introduce small rounding discrepancies. """
        for use_cen16931_builder in ('True', 'False'):
            with self.subTest(use_cen16931_builder=use_cen16931_builder), closing(self.env.cr.savepoint()):
                self.env['ir.config_parameter'].sudo().set_param('l10n_fr_pdp.use_cen16931_builder', use_cen16931_builder)
                tax_recupel = self.fixed_tax(1.254, name="RECUPEL", include_base_amount=True)
                tax_auvibel = self.fixed_tax(1.254, name="AUVIBEL", include_base_amount=True)
                tax_21 = self.percent_tax(21.0)
                invoice = self._create_french_invoice(invoice_line_ids=[
                    self._prepare_invoice_line(
                        product_id=self.product_a.id,
                        price_unit=100.0,
                        tax_ids=tax_recupel + tax_21,
                    ),
                    self._prepare_invoice_line(
                        product_id=self.product_a.id,
                        price_unit=100.0,
                        tax_ids=tax_auvibel + tax_21,
                    ),
                ])
                invoice.action_post()
                self._send_patched(invoice)
                self._assert_invoice_ubl_file(invoice, "ubl_21_fr_out_invoice_BR_S_08_tax_subtotal_taxable_amount")

    def test_export_credit_note_partner_fr(self):
        for use_cen16931_builder in ('True', 'False'):
            with self.subTest(use_cen16931_builder=use_cen16931_builder), closing(self.env.cr.savepoint()):
                self.env['ir.config_parameter'].sudo().set_param('l10n_fr_pdp.use_cen16931_builder', use_cen16931_builder)
                self._run_export_credit_note_partner_fr()

    def _run_export_credit_note_partner_fr(self):
        invoice = self._create_french_invoice()

        invoice.action_post()
        self.env['account.move.reversal'].with_company(self.company).create(
            {
                'move_ids': [Command.set((invoice.id,))],
                'date': self.fakenow.date(),
                'journal_id': invoice.journal_id.id,
            }
        ).reverse_moves()
        credit_note = invoice.reversal_move_ids
        credit_note.action_post()
        self._send_patched(credit_note)
        self._assert_invoice_ubl_file(credit_note, "ubl_21_fr_out_credit_note")

    def test_export_invoice_partner_fr_b2g(self):
        if self.env['ir.module.module']._get('l10n_fr_facturx_chorus_pro').state != 'installed':
            self.skipTest("'l10n_fr_facturx_chorus_pro' is not installed")

        self.partner_a.peppol_supported_documents = [CPRO_INVOICE_IDENTIFIER]
        self.assertTrue(self.env['account.edi.xml.ubl_21_fr']._pdp_is_b2g(self.partner_a))

        for use_cen16931_builder in ('True', 'False'):
            with self.subTest(use_cen16931_builder=use_cen16931_builder), closing(self.env.cr.savepoint()):
                self.env['ir.config_parameter'].sudo().set_param('l10n_fr_pdp.use_cen16931_builder', use_cen16931_builder)
                invoice = self._create_french_invoice(
                    buyer_reference="Chorus Pro buyer reference",
                    purchase_order_reference="Chorus Pro purchase order reference",
                )
                invoice.action_post()
                self._send_patched(invoice)
                self._assert_invoice_ubl_file(invoice, "ubl_21_fr_out_invoice_b2g")

    def test_export_downpayments_partner_fr(self):
        for use_cen16931_builder in ('True', 'False'):
            with self.subTest(use_cen16931_builder=use_cen16931_builder), closing(self.env.cr.savepoint()):
                self.env['ir.config_parameter'].sudo().set_param('l10n_fr_pdp.use_cen16931_builder', use_cen16931_builder)
                self._run_export_downpayments_partner_fr()

    def _run_export_downpayments_partner_fr(self):
        self.product_b.taxes_id = self.percent_tax(20.0).ids
        order = self._create_sale_order()
        order.order_line[1].product_uom_qty = 2
        downpayment_pct = 20
        payment_ctx = {
            "active_model": "sale.order",
            "active_ids": [order.id],
            "active_id": order.id,
        }
        wizard = (
            self.env["sale.advance.payment.inv"]
                .with_context(**payment_ctx)
                .create({
                    'advance_payment_method': 'percentage',
                    'amount': downpayment_pct,
                })
        )
        wizard.sudo().create_invoices()
        downpayment_invoice = order.invoice_ids
        downpayment_invoice.action_post()
        self._send_patched(downpayment_invoice)
        self._assert_invoice_ubl_file(downpayment_invoice, "ubl_21_fr_out_downpayment_invoice")

        self.env['account.move.reversal'].with_company(self.company).create(
            {
                'move_ids': [Command.set((downpayment_invoice.id,))],
                'date': self.fakenow.date(),
                'journal_id': downpayment_invoice.journal_id.id,
            }
        ).reverse_moves()
        downpayment_credit_note = downpayment_invoice.reversal_move_ids
        downpayment_credit_note.invoice_line_ids[0].price_unit = 100.0
        downpayment_credit_note.invoice_line_ids[1].price_unit = 40.0
        downpayment_credit_note.action_post()
        self._send_patched(downpayment_credit_note)
        self._assert_invoice_ubl_file(downpayment_credit_note, "ubl_21_fr_out_downpayment_credit_note")

        wizard = (
            self.env["sale.advance.payment.inv"]
                .with_context(**payment_ctx)
                .create({
                    'advance_payment_method': 'delivered',
                })
        )
        wizard.sudo().create_invoices()
        final_invoice = order.invoice_ids.filtered(
            lambda m: m.id not in downpayment_invoice.ids + downpayment_credit_note.ids
        )
        final_invoice.action_post()
        self._send_patched(final_invoice)
        self._assert_invoice_ubl_file(final_invoice, "ubl_21_fr_out_final_invoice")

    def test_export_invoice_with_no_vat(self):
        for use_cen16931_builder in ('True', 'False'):
            with self.subTest(use_cen16931_builder=use_cen16931_builder), closing(self.env.cr.savepoint()):
                self.env['ir.config_parameter'].sudo().set_param('l10n_fr_pdp.use_cen16931_builder', use_cen16931_builder)
                self._run_export_invoice_with_no_vat()

    def _run_export_invoice_with_no_vat(self):
        self.company_data['company'].write({'vat': False, 'siret': '96851575905808'})
        invoice = self._create_french_invoice()
        invoice.action_post()

        wizard = self.create_send_and_print(invoice, sending_methods=['manual'], extra_edis=['ubl_21_fr'])
        wizard.action_send_and_print()
        self._assert_invoice_ubl_file(invoice, "ubl_21_fr_out_no_vat_invoice")

    def test_import_downpayments_partner_fr(self):
        downpayment_invoice = self._import_invoice_as_attachment_on('ubl_21_fr_in_downpayment_invoice')
        self.assertEqual(downpayment_invoice.move_type, 'in_invoice')
        self.assertEqual(downpayment_invoice.amount_untaxed, 280.0)
        self.assertEqual(downpayment_invoice.amount_total, 336.0)
        self.assertRecordValues(downpayment_invoice.invoice_line_ids, [
            {'price_subtotal': 200.0, 'price_total': 240.0},
            {'price_subtotal': 80.0, 'price_total': 96.0},
        ])
        downpayment_refund = self._import_invoice_as_attachment_on('ubl_21_fr_in_downpayment_credit_note')
        self.assertEqual(downpayment_refund.move_type, 'in_refund')
        self.assertEqual(downpayment_refund.amount_untaxed, 140.0)
        self.assertEqual(downpayment_refund.amount_total, 168.0)
        self.assertRecordValues(downpayment_refund.invoice_line_ids, [
            {'price_subtotal': 100.0, 'price_total': 120.0},
            {'price_subtotal': 40.0, 'price_total': 48.0},
        ])
        # first type of final invoice: downpayments lines are copied in the final invoice.
        final_invoice_copied_lines = self._import_invoice_as_attachment_on('ubl_21_fr_in_final_invoice_copied_lines')
        self.assertEqual(final_invoice_copied_lines.move_type, 'in_invoice')
        self.assertEqual(final_invoice_copied_lines.amount_untaxed, 1260.00)
        self.assertEqual(final_invoice_copied_lines.amount_total, 1512.00)
        self.assertRecordValues(final_invoice_copied_lines.invoice_line_ids, [
            {'price_subtotal': 1000.0, 'price_total': 1200.0},
            {'price_subtotal': 400.0, 'price_total': 480.0},
            {'price_subtotal': -100.0, 'price_total': -120.0},
            {'price_subtotal': -40.0, 'price_total': -48.0},
        ])
        # second type of final invoice: downpayments lines are not present in the invoice.
        # downpayment amount is noted as a prepaid amount.
        # At import, we search for the downpayments and copy the lines from them.
        final_invoice_prepaid_amount = self._import_invoice_as_attachment_on('ubl_21_fr_in_final_invoice_prepaid_amount')
        self.assertEqual(final_invoice_prepaid_amount.move_type, 'in_invoice')
        self.assertEqual(final_invoice_prepaid_amount.amount_untaxed, 1260.00)
        self.assertEqual(final_invoice_prepaid_amount.amount_total, 1512.00)
        self.assertRecordValues(final_invoice_prepaid_amount.invoice_line_ids, [
            {'price_subtotal': 100.0, 'price_total': 120.0},
            {'price_subtotal': 40.0, 'price_total': 48.0},
            {'price_subtotal': -200.0, 'price_total': -240.0},
            {'price_subtotal': -80.0, 'price_total': -96.0},
            {'price_subtotal': 1000.0, 'price_total': 1200.0},
            {'price_subtotal': 400.0, 'price_total': 480.0},
        ])

    def test_import_partner_with_siret(self):
        """ Test that Odoo retrieves correctly the partner using the SIRET """
        # partner a is SUPER FRENCH PARTNER with VAT FR23334175221
        self.partner_a.supplier_rank = 10
        other_establishment = self.env['res.partner'].create({
            'name': 'SUPER FRENCH PARTNER PARIS',
            'country_id': self.env.ref('base.fr').id,
            'vat': 'FR23334175221',
            'siret': '33417522100012',
        })
        bill = self._import_invoice_as_attachment_on('ubl_21_fr_in_invoice_establishment')
        self.assertEqual(bill.partner_id, other_establishment)
        self.assertEqual(bill.partner_bank_id.partner_id, other_establishment)

    def test_ubl_use_correct_vat(self):
        """Test that UBL use the foreign VAT when available, else the company VAT."""
        germany = self.env.ref("base.de")

        tax_group = self.env['account.tax.group'].create({
            'name': 'German Taxes',
            'company_id': self.company.id,
            'country_id': germany.id,
        })
        tax = self.env['account.tax'].create({
            'name': 'DE VAT 19%',
            'amount': 19,
            'amount_type': 'percent',
            'type_tax_use': 'sale',
            'country_id': germany.id,
            'tax_group_id': tax_group.id,
        })

        fiscal_position = self.env['account.fiscal.position'].create({
            'name': 'German FP',
            'vat_required': True,
            'foreign_vat': 'DE123456788',
            'country_id': germany.id,
        })

        invoice_with_fp = self.env['account.move'].create({
            'partner_id': self.partner_a.id,
            'move_type': 'out_invoice',
            'fiscal_position_id': fiscal_position.id,
            'invoice_date': fields.Date.from_string('2025-12-22'),
            'invoice_line_ids': [Command.create({
                'product_id': self.product_a.id,
                'tax_ids': [Command.set(tax.ids)],
            })],
        })
        local_invoice = self.env['account.move'].create({
            'partner_id': self.partner_a.id,
            'move_type': 'out_invoice',
            'invoice_date': fields.Date.from_string('2025-12-22'),
            'invoice_line_ids': [Command.create({
                'product_id': self.product_a.id,
            })],
        })
        invoice_with_fp.action_post()
        local_invoice.action_post()

        # Check XML for foreign VAT
        xml_bytes = self.env["account.edi.xml.ubl_21_fr"]._export_invoice(invoice_with_fp)[0]
        xml_tree = etree.fromstring(xml_bytes)
        node = xml_tree.xpath(
            "//cac:AccountingSupplierParty//cac:PartyTaxScheme/cbc:CompanyID",
            namespaces=self.ubl_namespaces,
        )
        self.assertEqual(node[0].text, fiscal_position.foreign_vat, "Foreign Fiscal Position VAT")

        # Check XML for company VAT fallback
        xml_bytes = self.env["account.edi.xml.ubl_21_fr"]._export_invoice(local_invoice)[0]
        xml_tree = etree.fromstring(xml_bytes)
        node = xml_tree.xpath(
            "//cac:AccountingSupplierParty//cac:PartyTaxScheme/cbc:CompanyID",
            namespaces=self.ubl_namespaces,
        )
        self.assertEqual(node[0].text, self.company.vat, "Company VAT fallback")

    def test_import_retrieve_partner(self):
        """ Without the sender identifier of the envelope, the endpoint of the document is not used to check the
        retrieved partner: the matching partner is kept and left untouched.
        """
        invoice = self._import_invoice_from_pdp('ubl_21_fr_in_partial_invoice_retrieve_partner', FAKE_UUID[0])
        self.assertEqual(invoice.peppol_message_uuid, FAKE_UUID[0])
        self.assertEqual(invoice.partner_id, self.partner_a)

        self.partner_a.peppol_eas = False
        self.partner_a.peppol_endpoint = False
        invoice = self._import_invoice_from_pdp('ubl_21_fr_in_partial_invoice_retrieve_partner', FAKE_UUID[1])
        self.assertEqual(invoice.peppol_message_uuid, FAKE_UUID[1])
        self.assertEqual(invoice.partner_id, self.partner_a)
        self.assertRecordValues(self.partner_a, [{'peppol_eas': False, 'peppol_endpoint': False}])

        self.partner_a.peppol_eas = '0225'
        self.partner_a.peppol_endpoint = '968515759_96851575905823'
        partner_count = self.env['res.partner'].search_count([])
        invoice = self._import_invoice_from_pdp('ubl_21_fr_in_partial_invoice_retrieve_partner', FAKE_UUID[2])
        self.assertEqual(invoice.peppol_message_uuid, FAKE_UUID[2])
        self.assertEqual(invoice.partner_id, self.partner_a)
        self.assertEqual(self.env['res.partner'].search_count([]), partner_count)

    def test_import_retrieve_partner_from_sender_identifier(self):
        """ Some platforms only put a SIRET/SIREN as seller endpoint in the document: the '0225' identifier
        to send responses to is then only known from the sender identifier of the envelope, which takes
        precedence over the endpoint in the document.
        """
        sender = '0225:334175221_33417522105821'

        invoice = self._import_invoice_from_pdp(
            'ubl_21_fr_in_partial_invoice_retrieve_partner_siret', 'sender-uuid-match', sender=sender,
        )
        self.assertEqual(invoice.partner_id, self.partner_a)
        self.assertTrue(invoice.pdp_can_send_response)

        self.partner_a.peppol_eas = False
        self.partner_a.peppol_endpoint = False
        invoice = self._import_invoice_from_pdp(
            'ubl_21_fr_in_partial_invoice_retrieve_partner_siret', 'sender-uuid-fill', sender=sender,
        )
        self.assertEqual(invoice.partner_id, self.partner_a)
        self.assertRecordValues(self.partner_a, [{'peppol_eas': '0225', 'peppol_endpoint': '334175221_33417522105821'}])
        self.assertTrue(invoice.pdp_can_send_response)

        self.partner_a.peppol_endpoint = '968515759_96851575905823'
        invoice = self._import_invoice_from_pdp(
            'ubl_21_fr_in_partial_invoice_retrieve_partner_siret', 'sender-uuid-mismatch', sender=sender,
        )
        self.assertNotEqual(invoice.partner_id, self.partner_a)
        self.assertRecordValues(invoice.partner_id, [{
            'name': 'SUPER FRENCH PARTNER',
            'peppol_eas': '0225',
            'peppol_endpoint': '334175221_33417522105821',
        }])
        self.assertTrue(invoice.pdp_can_send_response)

    def test_import_retrieve_partner_from_sender_identifier_case_insensitive(self):
        """ Peppol identifiers are case insensitive and the envelope one comes lowercased from the proxy:
        a partner whose endpoint only differs by its case must be kept, and no duplicate created.
        """
        self.partner_a.peppol_eas = '0225'
        self.partner_a.peppol_endpoint = '334175221_CDVTRF'
        partner_count = self.env['res.partner'].search_count([])
        invoice = self._import_invoice_from_pdp(
            'ubl_21_fr_in_partial_invoice_retrieve_partner_siret', 'sender-uuid-case', sender='0225:334175221_cdvtrf',
        )
        self.assertEqual(invoice.partner_id, self.partner_a)
        self.assertEqual(self.env['res.partner'].search_count([]), partner_count)
        self.assertRecordValues(self.partner_a, [{'peppol_eas': '0225', 'peppol_endpoint': '334175221_CDVTRF'}])
        self.assertTrue(invoice.pdp_can_send_response)

# Tests below tests unusuals invoice line.
# Since ubl 2.1 doesn't include the peppol rule https://docs.peppol.eu/poacc/billing/3.0/rules/ubl-peppol/PEPPOL-EN16931-R120/
# People can ends up with weird invoices that were validated by the Approved Plateform
# At the end, the imported line subtotal should match LineExtensionAmount

    def test_import_partial_invoice_line_charges_price_details(self):
        # Some invoice provider (FedEx) uses allowances and charges to details the price of an items
        invoice = self._import_invoice_as_attachment_on('ubl_21_fr_in_partial_invoice_line_charges_price_details')
        self.assertRecordValues(invoice.invoice_line_ids, [
            {'quantity': 1, 'price_subtotal': 100.0},
        ])

    def test_import_partial_invoice_line_wrong_unit_price(self):
        # Some invoice provider puts the subtotal of the line (without charges and allowances) on the PriceAmount in the price section.
        # Without taking into account the invoiced quantity or the implicite PriceAmount quantity.
        invoice = self._import_invoice_as_attachment_on('ubl_21_fr_in_partial_invoice_line_wrong_unit_price')
        self.assertRecordValues(invoice.invoice_line_ids, [
            {'quantity': 10, 'price_subtotal': 100.0},
        ])

    def test_import_en16931_customization_id(self):
        # Some Approved Platforms only set the EN16931 CustomizationID, but the documents still follow the French rules
        attachment = self._import_invoice_as_attachment('ubl_21_fr_in_partial_invoice_en16931_customization_id')
        tree = etree.fromstring(attachment.raw)
        self.assertEqual(self.env['account.move']._get_ubl_cii_builder_from_xml_tree(tree)._name, 'account.edi.xml.ubl_21_fr')
        invoice = self._import_invoice_as_attachment_on(attachment=attachment)
        self.assertRecordValues(invoice.invoice_line_ids, [
            {'quantity': 10, 'price_unit': 10.0, 'discount': 0.0, 'price_subtotal': 100.0},
        ])

        # Without PDP, the generic format is used
        with patch.object(self.env.registry['res.company'], '_get_peppol_proxy_type', return_value='peppol'):
            self.assertEqual(self.env['account.move']._get_ubl_cii_builder_from_xml_tree(tree)._name, 'account.edi.xml.ubl_21')
