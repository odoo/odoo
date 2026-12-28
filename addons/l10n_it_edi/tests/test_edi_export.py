# Part of Odoo. See LICENSE file for full copyright and licensing details.
from unittest import SkipTest
from lxml import etree
from odoo import Command
from odoo.exceptions import UserError
from odoo.tests import freeze_time, tagged
from odoo.addons.l10n_it_edi.tests.common import TestItEdi


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestItEdiExport(TestItEdi):

    _test_user_groups = None  # FIXME list needed groups

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        cls.italian_partner_b = cls.env['res.partner'].create({
            'name': 'pa partner',
            'vat': 'IT06655971007',
            'l10n_it_codice_fiscale': '06655971007',
            'l10n_it_pa_index': '123456',
            'country_id': cls.env.ref('base.it').id,
            'street': 'Via Test PA',
            'zip': '32121',
            'city': 'PA Town',
        })

        cls.italian_partner_no_address_codice = cls.env['res.partner'].create({
            'name': 'Alessi',
            'l10n_it_codice_fiscale': '00465840031',
        })

        cls.italian_partner_no_address_VAT = cls.env['res.partner'].create({
            'name': 'Alessi',
            'vat': 'IT00465840031',
        })

        cls.american_partner = cls.env['res.partner'].create({
            'name': 'Alessi',
            'vat': '00465840031',
            'country_id': cls.env.ref('base.us').id,
        })

    def test_vat_not_equals_codice(self):
        self.company.partner_id.vat = '01698911003'
        self.company.l10n_it_codice_fiscale = '07149930583'

        invoice = self.env['account.move'].with_company(self.company).create({
            'move_type': 'out_invoice',
            'invoice_date': '2022-03-24',
            'invoice_date_due': '2022-03-24',
            'partner_id': self.italian_partner_a.id,
            'invoice_line_ids': [
                Command.create({
                    'name': 'line1',
                    'price_unit': 800.40,
                    'tax_ids': [Command.set(self.default_tax.ids)],
                }),
            ],
        })
        invoice.action_post()
        self._assert_export_invoice(invoice, 'invoice_vat_not_equals_codice.xml')

    def test_export_invoice_price_included_taxes(self):
        """ When the tax is price included, there should be a rounding value added to the xml, if the
        sum(subtotals) * tax_rate is not equal to taxable base * tax rate (there is a constraint in the edi where
        taxable base * tax rate = tax amount, but also taxable base = sum(subtotals) + rounding amount).
        """
        tax_included = self.env['account.tax'].with_company(self.company).create({
            'name': "22% price included tax",
            'amount': 22.0,
            'amount_type': 'percent',
            'price_include_override': 'tax_included',
        })

        invoice = self.env['account.move'].with_company(self.company).create({
            'move_type': 'out_invoice',
            'invoice_date': '2022-03-24',
            'invoice_date_due': '2022-03-24',
            'partner_id': self.italian_partner_a.id,
            'invoice_line_ids': [
                Command.create({
                    'name': "something price included",
                    'price_unit': 800.40,
                    'tax_ids': [Command.set(tax_included.ids)],
                }),
                Command.create({
                    'name': "something else price included",
                    'price_unit': 800.40,
                    'tax_ids': [Command.set(tax_included.ids)],
                }),
                Command.create({
                    'name': "something not price included",
                    'price_unit': 800.40,
                    'tax_ids': [Command.set(self.default_tax.ids)],
                }),
            ],
        })
        invoice.action_post()
        self._assert_export_invoice(invoice, 'invoice_price_included_taxes.xml')

    def test_export_invoice_partially_discounted(self):
        invoice = self.env['account.move'].with_company(self.company).create({
            'move_type': 'out_invoice',
            'invoice_date': '2022-03-24',
            'invoice_date_due': '2022-03-24',
            'partner_id': self.italian_partner_a.id,
            'invoice_line_ids': [
                Command.create({
                    'name': 'no discount',
                    'price_unit': 800.40,
                    'tax_ids': [Command.set(self.default_tax.ids)],
                }),
                Command.create({
                    'name': 'special discount',
                    'price_unit': 800.40,
                    'discount': 50,
                    'tax_ids': [Command.set(self.default_tax.ids)],
                }),
                Command.create({
                    'name': "an offer you can't refuse",
                    'price_unit': 800.40,
                    'discount': 100,
                    'tax_ids': [Command.set(self.default_tax.ids)],
                }),
            ],
        })
        invoice.action_post()
        self._assert_export_invoice(invoice, 'invoice_partially_discounted.xml')

    def test_invoice_fully_discounted(self):
        invoice = self.env['account.move'].with_company(self.company).create({
            'move_type': 'out_invoice',
            'invoice_date': '2022-03-24',
            'invoice_date_due': '2022-03-24',
            'partner_id': self.italian_partner_a.id,
            'invoice_line_ids': [
                Command.create({
                    'name': 'nothing shady just a gift for my friend',
                    'price_unit': 800.40,
                    'discount': 100,
                    'tax_ids': [Command.set(self.default_tax.ids)],
                }),
            ],
        })
        invoice.action_post()
        self._assert_export_invoice(invoice, 'invoice_fully_discounted.xml')

    def test_invoice_non_latin_and_latin(self):
        invoice = self.env['account.move'].with_company(self.company).create({
            'move_type': 'out_invoice',
            'invoice_date': '2022-03-24',
            'invoice_date_due': '2022-03-24',
            'partner_id': self.italian_partner_a.id,
            'invoice_line_ids': [
                Command.create({
                    'name': 'ʢ◉ᴥ◉ʡ',
                    'price_unit': 800.40,
                    'tax_ids': [Command.set(self.default_tax.ids)],
                }),
                Command.create({
                    'name': '--',
                    'price_unit': 800.40,
                    'tax_ids': [Command.set(self.default_tax.ids)],
                }),
                Command.create({
                    'name': 'this should be the same as it was',
                    'price_unit': 800.40,
                    'tax_ids': [Command.set(self.default_tax.ids)],
                }),
            ],
        })
        invoice.action_post()
        self._assert_export_invoice(invoice, 'invoice_non_latin_and_latin.xml')

    def test_simplified_invoice_with_multiple_taxes_with_natura(self):
        self.default_tax.write({'l10n_it_exempt_reason': 'N3.1'})
        natura_tax = self.env['account.tax'].with_company(self.company).create({
            'name': 'Exempt tax',
            'amount_type': 'percent',
            'amount': 4,
        })

        invoice = self.env['account.move'].with_company(self.company).create({
            'move_type': 'out_invoice',
            'partner_id': self.italian_partner_no_address_codice.id,
            'invoice_line_ids': [
                Command.create({
                    'name': 'line_with_multiple_taxes',
                    'price_unit': 100.0,
                    'tax_ids': [Command.set((self.default_tax + natura_tax).ids)],
                }),
            ],
        })
        invoice.action_post()

        xml = invoice._l10n_it_edi_render_xml()
        xml_root = etree.fromstring(xml)

        natura_node = xml_root.xpath('.//DatiBeniServizi/Natura', namespaces={'p': 'http://ivaservizi.agenziaentrate.gov.it/docs/xsd/fatture/v1.0'})

        self.assertTrue(natura_node, "The exported simplified invoice should contain a Natura node.")
        self.assertEqual(natura_node[0].text, "N3.1")

    def test_invoice_below_400_codice_simplified(self):
        invoice = self.env['account.move'].with_company(self.company).create({
            'move_type': 'out_invoice',
            'invoice_date': '2022-03-24',
            'invoice_date_due': '2022-03-24',
            'partner_id': self.italian_partner_no_address_codice.id,
            'invoice_line_ids': [
                Command.create({
                    'name': 'cheap_line',
                    'price_unit': 100.00,
                    'tax_ids': [Command.set(self.default_tax.ids)],
                }),
                Command.create({
                    'name': 'cheap_line_2',
                    'quantity': 2,
                    'price_unit': 10.0,
                    'tax_ids': [Command.set(self.default_tax.ids)],
                }),
            ],
        })
        invoice.action_post()
        self._assert_export_invoice(invoice, 'invoice_below_400_codice_simplified.xml')

    def test_invoice_total_400_VAT_simplified(self):
        self.company.l10n_it_codice_fiscale = '07149930583'
        invoice = self.env['account.move'].with_company(self.company).create({
            'move_type': 'out_invoice',
            'invoice_date': '2022-03-24',
            'invoice_date_due': '2022-03-24',
            'partner_id': self.italian_partner_no_address_VAT.id,
            'invoice_line_ids': [
                Command.create({
                    'name': '400_line',
                    'price_unit': 327.87,
                    'tax_ids': [Command.set(self.default_tax.ids)],
                }),
            ],
        })
        invoice.action_post()
        self._assert_export_invoice(invoice, 'invoice_total_400_VAT_simplified.xml')

    def test_invoice_more_400_is_not_simplified(self):
        invoice = self.env['account.move'].with_company(self.company).create({
            'move_type': 'out_invoice',
            'invoice_date': '2022-03-24',
            'invoice_date_due': '2022-03-24',
            'partner_id': self.italian_partner_no_address_codice.id,
            'invoice_line_ids': [
                Command.create({
                    'name': 'standard_line',
                    'price_unit': 800.40,
                    'tax_ids': [Command.set(self.default_tax.ids)],
                }),
            ],
        })
        self.assertFalse(invoice._l10n_it_edi_is_simplified())
        checks = invoice._l10n_it_edi_export_data_check()
        self.assertEqual(['l10n_it_edi_partner_config_missing'], list(checks))
        self.assertEqual(['incomplete_address'], self._get_failed_check_codes(invoice, checks, key='l10n_it_edi_partner_config_missing'))

    def test_invoice_non_domestic_is_not_simplified(self):
        invoice = self.env['account.move'].with_company(self.company).create({
            'move_type': 'out_invoice',
            'invoice_date': '2022-03-24',
            'invoice_date_due': '2022-03-24',
            'partner_id': self.american_partner.id,
            'invoice_line_ids': [
                Command.create({
                    'name': 'cheap_line',
                    'price_unit': 100.00,
                    'tax_ids': [Command.set(self.default_tax.ids)],
                }),
            ],
        })
        self.assertFalse(invoice._l10n_it_edi_is_simplified())
        checks = invoice._l10n_it_edi_export_data_check()
        self.assertEqual(['l10n_it_edi_partner_config_missing'], list(checks))
        self.assertEqual(['incomplete_address'], self._get_failed_check_codes(invoice, checks, key='l10n_it_edi_partner_config_missing'))

    def test_bill_refund_no_reconcile(self):
        Move = self.env['account.move'].with_company(self.company)
        purchase_tax = self.env['account.tax'].with_company(self.company).create({
            'name': 'Tax 4%',
            'amount': 4.0,
            'amount_type': 'percent',
            'type_tax_use': 'purchase',
            'invoice_repartition_line_ids': self.repartition_lines(
                self.RepartitionLine(100, 'base', ('+03', )),
                self.RepartitionLine(100, 'tax', ('+5v', ))),
            'refund_repartition_line_ids': self.repartition_lines(
                self.RepartitionLine(100, 'base', ('-03', )),
                self.RepartitionLine(100, 'tax', False))
        })
        values = {
            'invoice_date': '2022-03-24',
            'invoice_date_due': '2022-03-24',
            'partner_id': self.italian_partner_a.id,
            'partner_bank_id': self.test_bank.id,
            'l10n_it_payment_method': 'MP05',
            'invoice_line_ids': [
                Command.create({
                    'name': "Product A",
                    'price_unit': 800.40,
                    'tax_ids': [Command.set(purchase_tax.ids)],
                })
            ]
        }

        bill = Move.create({'move_type': 'in_invoice', **values})
        credit_note = Move.create({'move_type': 'in_refund', **values})
        (bill + credit_note).action_post()
        credit_note.reversed_entry_id = bill
        self._assert_export_invoice(credit_note, 'credit_note_refund_no_reconcile.xml')

    def test_invoice_negative_price(self):
        tax_10 = self.env['account.tax'].create({
            'name': '10% tax',
            'amount': 10.0,
            'amount_type': 'percent',
            'company_id': self.company.id,
        })

        invoice = self.env['account.move'].with_company(self.company).create({
            'move_type': 'out_invoice',
            'invoice_date': '2022-03-24',
            'invoice_date_due': '2022-03-24',
            'partner_id': self.italian_partner_a.id,
            'partner_bank_id': self.test_bank.id,
            'invoice_line_ids': [
                Command.create({
                    'name': 'standard_line',
                    'quantity': 2,
                    'price_unit': 800.40,
                    'tax_ids': [Command.set(self.default_tax.ids)],
                }),
                Command.create({
                    'name': 'negative_line',
                    'price_unit': -100.0,
                    'tax_ids': [Command.set(self.default_tax.ids)],
                }),
            ],
        })
        invoice.action_post()

        with self.subTest('invoice'):
            self._assert_export_invoice(invoice, 'invoice_negative_price.xml')

        credit_note = invoice._reverse_moves([{
            'invoice_date': '2022-03-24',
        }])
        credit_note.action_post()

        with self.subTest('credit note'):
            self._assert_export_invoice(credit_note, 'credit_note_negative_price.xml')

    def test_invoice_more_decimal_price_unit(self):
        decimal_precision_name = self.env['account.move.line']._fields['price_unit']._digits
        decimal_precision = self.env['decimal.precision'].search([('name', '=', decimal_precision_name)])
        decimal_precision.digits = 4
        invoice = self.env['account.move'].with_company(self.company).create({
            'move_type': 'out_invoice',
            'invoice_date': '2022-03-24',
            'invoice_date_due': '2022-03-24',
            'partner_id': self.italian_partner_a.id,
            'partner_bank_id': self.test_bank.id,
            'invoice_line_ids': [
                Command.create({
                    'name': 'standard_line',
                    'price_unit': 3.156,
                    'quantity': 10,
                    'tax_ids': [Command.set(self.default_tax.ids)],
                }),
            ],
        })
        invoice.action_post()

        self._assert_export_invoice(invoice, 'invoice_decimal_precision_product.xml')

    def test_send_and_print_invoice_with_fallback_pdf(self):
        self.italian_partner_a.zip = False  # invalid configuration for partner -> proforma pdf
        invoice = self.env['account.move'].with_company(self.company).create({
            'partner_id': self.italian_partner_a.id,
            'invoice_date': '2024-03-24',
            'move_type': 'out_invoice',
            'invoice_line_ids': [
                Command.create({
                    'name': 'Example Product',
                    'price_unit': 500,
                    'tax_ids': [Command.set(self.default_tax.ids)],
                }),
            ],
        })
        invoice.action_post()
        invoice._generate_and_send()
        self.assertIn(
            'INV_2024_00001_proforma.pdf',
            invoice.attachment_ids.mapped('name'),
            "The proforma PDF should have been generated.",
        )

    def test_export_foreign_currency(self):

        tax_zero_percent_us = self.env['account.tax'].with_company(self.company).create({
            'name': '0 % US',
            'amount': 0.0,
            'amount_type': 'percent',
            'l10n_it_exempt_reason': 'N3.1',
            'invoice_legal_notes': 'Art. 8, c.1, lett.a - D.P.R. 633/1972',
        })

        american_partner_b = self.env['res.partner'].create({
            'name': 'US Partner',
            'city': 'Test city',
            'country_id': self.env.ref('base.us').id,
            'zip': '12345',
            'street': '123 Rainbow Road',
            'vat': 'OO99999999999',
        })

        # =============== create invoices ===============
        usd = self.env.ref('base.USD')

        self.env['res.currency.rate'].create({
            'name': '2024-08-05',
            'rate': 1.0789,
            'currency_id': usd.id,
            'company_id': self.company.id,
        })

        # usd simple discount % on the product
        invoice = self.env['account.move'].with_company(self.company).create({
            'move_type': 'out_invoice',
            'invoice_date': '2024-08-07',
            'invoice_date_due': '2024-08-07',
            'partner_id': american_partner_b.id,
            'currency_id': usd.id,
            'invoice_line_ids': [
                Command.create({
                    'name': 'A productive product',
                    'price_unit': 1068.11,
                    'quantity': 1,
                    'tax_ids': [Command.set(tax_zero_percent_us.ids)],
                    'discount': 15,
                }),
            ],
        })
        invoice.action_post()
        self._assert_export_invoice(invoice, 'export_foreign_currency_simple_discount.xml')

        # usd discount both on product in % + a global one (negative aml)
        invoice = self.env['account.move'].with_company(self.company).create({
            'move_type': 'out_invoice',
            'invoice_date': '2024-08-06',
            'invoice_date_due': '2024-08-06',
            'partner_id': american_partner_b.id,
            'currency_id': usd.id,
            'invoice_line_ids': [
                Command.create({
                    'name': 'A productive product',
                    'price_unit': 712.07,
                    'quantity': 1,
                    'tax_ids': [Command.set(tax_zero_percent_us.ids)],
                    'discount': 15,
                }),
                Command.create({
                    'name': 'A global discount',
                    'price_unit': -100,
                    'quantity': 1,
                    'tax_ids': [Command.set(tax_zero_percent_us.ids)],
                }),
            ],
        })
        invoice.action_post()
        self._assert_export_invoice(invoice, 'export_foreign_currency_global_simple_discount.xml')

        # usd discount global (negative aml)
        invoice = self.env['account.move'].with_company(self.company).create({
            'move_type': 'out_invoice',
            'invoice_date': '2024-08-07',
            'invoice_date_due': '2024-08-07',
            'partner_id': american_partner_b.id,
            'currency_id': usd.id,
            'invoice_line_ids': [
                Command.create({
                    'name': 'A productive product',
                    'price_unit': 712.07,
                    'quantity': 1,
                    'tax_ids': [Command.set(tax_zero_percent_us.ids)],
                }),
                Command.create({
                    'name': 'A global discount',
                    'price_unit': -200,
                    'quantity': 1,
                    'tax_ids': [Command.set(tax_zero_percent_us.ids)],
                }),
            ],
        })
        invoice.action_post()
        self._assert_export_invoice(invoice, 'export_foreign_currency_global_discount.xml')

    @freeze_time("2025-02-03")
    def test_export_invoice_with_two_downpayments(self):
        self.ensure_installed('sale')

        sale_order = self.env['sale.order'].with_company(self.company).sudo().create({
            'partner_id': self.italian_partner_a.id,
            'order_line': [
                Command.create({'product_id': self.service_product.id, 'price_unit': 200.00}),
            ],
        })
        sale_order.name = 'SO-IT0001'
        sale_order.action_confirm()

        for amount in (50, 100):
            self.env['account.move'].with_company(self.company).browse(
                self.env['sale.advance.payment.inv'].sudo().create([{
                    'advance_payment_method': 'downpayment',
                    'amount': amount,
                    'sale_order_ids': [Command.link(sale_order.id)],
                }]).create_invoices()['res_id']
            ).action_post()

        invoice = self.env['account.move'].with_company(self.company).browse(
            self.env['sale.advance.payment.inv'].sudo().create([{
                'advance_payment_method': 'delivered',
                'sale_order_ids': [Command.link(sale_order.id)],
            }]).create_invoices()['res_id']
        )
        invoice.action_post()
        self._assert_export_invoice(invoice, 'test_export_invoice_with_two_downpayments.xml')

    @freeze_time("2025-02-03")
    def test_export_credit_note_on_downpayment_only_lists_origin_invoice(self):
        """ A credit note crediting a down payment invoice directly must only reference
            that invoice in DatiFattureCollegate, not every other move ever linked to the
            same down payment sale order line (see 'downpayment_moves' in
            _l10n_it_edi_export_data).
        """
        if self.env['ir.module.module']._get('sale').state != 'installed':
            self.skipTest("sale module is not installed")

        sale_order = self.env['sale.order'].with_company(self.company).sudo().create({  # noqa: OLS03001
            'partner_id': self.italian_partner_a.id,
            'order_line': [
                Command.create({'product_id': self.service_product.id, 'price_unit': 200.00}),
            ],
        })
        sale_order.action_confirm()

        downpayment_invoice = self.env['account.move'].with_company(self.company).browse(
            self.env['sale.advance.payment.inv'].sudo().create([{
                'advance_payment_method': 'downpayment',
                'amount': 50,
                'sale_order_ids': [Command.link(sale_order.id)],
            }]).create_invoices()['res_id']
        )
        downpayment_invoice.action_post()

        # Credit the down payment invoice directly, without reconciling it against
        # anything else, so DatiFattureCollegate must fall back to reversed_entry_id.
        credit_note = downpayment_invoice._reverse_moves()
        credit_note.action_post()

        xml = credit_note._l10n_it_edi_render_xml()
        xml_root = etree.fromstring(xml)
        id_documento_nodes = xml_root.xpath('.//DatiFattureCollegate/IdDocumento')

        self.assertEqual(
            [node.text for node in id_documento_nodes],
            [downpayment_invoice.name],
            "DatiFattureCollegate must reference only the down payment invoice this credit "
            "note credits, not itself nor any other move sharing the down payment line.",
        )

    @freeze_time('2025-03-07')
    def test_send_prezzo_unitario_converted_to_company_currency(self):
        """
        Test that the prezzo unitario is converted to the company currency when the invoice is in a foreign currency
        """
        usd = self.env.ref('base.USD')
        self.env['res.currency.rate'].create({
            'name': '2025-01-01',
            'rate': 1.54639273,
            'currency_id': usd.id,
            'company_id': self.company.id,
        })

        invoice = self.init_invoice(
            move_type='out_invoice',
            partner=self.italian_partner_a,
            invoice_date='2025-02-24',
            post=True,
            amounts=[100],
            taxes=[self.default_tax],
            company=self.company,
            currency=usd,
        )

        self._assert_export_invoice(invoice, 'prezzio_unitario_converted_company_currency.xml')

    def test_export_XML_lowercase_fields_and_payment_method(self):
        partner = self.env['res.partner'].create({
            'name': 'Alessi',
            'l10n_it_codice_fiscale': 'Mrtmtt91d08f205j',
            'l10n_it_pa_index': 'N8mimm9',
        })

        invoice = self.env['account.move'].with_company(self.company).create({
            'move_type': 'out_invoice',
            'invoice_date': '2022-03-24',
            'invoice_date_due': '2022-03-24',
            'partner_id': partner.id,
            'invoice_line_ids': [
                Command.create({
                    'name': 'line1',
                    'price_unit': 800.40,
                    'tax_ids': [Command.set(self.default_tax.ids)],
                }),
            ],
            'l10n_it_payment_method': 'MP15',
        })
        invoice.action_post()
        self._assert_export_invoice(invoice, 'invoice_lowercase_fields.xml')

    def test_export_XML_product_with_multiline_description_field(self):
        invoice = self.env['account.move'].with_company(self.company).create({
            'move_type': 'out_invoice',
            'invoice_date': '2022-03-24',
            'invoice_date_due': '2022-03-24',
            'partner_id': self.italian_partner_a.id,
            'invoice_line_ids': [
                Command.create({
                    'product_id': self.product_a.id,
                    'name': 'High-quality ergonomic office chair.\nBreathable mesh back and cushioned seat.\nAdjustable height and lumbar support.\nSupports up to 120 kg weight capacity.\nIdeal for home and corporate workspaces.',
                    'price_unit': 800.40,
                    'tax_ids': [Command.set(self.default_tax.ids)],
                }),
            ],
        })
        invoice.action_post()
        self._assert_export_invoice(invoice, 'invoice_with_multiple_product_description_fields.xml')

    def test_export_invoice_with_rounding_lines_value(self):
        """Test that invoices with rounding lines are correctly exported with exempt tax 'N2.2'."""
        self.env['res.config.settings'].create({
            'company_id': self.company.id,
            'group_cash_rounding': True
        })

        cash_rounding_add_invoice_line = self.env['account.cash.rounding'].with_company(self.company).create({
            'name': 'Rounding to 0.05',
            'rounding': 0.05,
            'strategy': 'add_invoice_line',
            'profit_account_id': self.company_data_2['default_account_revenue'].id,
            'loss_account_id': self.company_data_2['default_account_expense'].id,
            'rounding_method': 'HALF-UP',
        })

        invoice = self.env['account.move'].with_company(self.company).create({
            'move_type': 'out_invoice',
            'partner_id': self.italian_partner_a.id,
            'invoice_date': '2022-03-24',
            'invoice_date_due': '2022-03-24',
            'invoice_cash_rounding_id': cash_rounding_add_invoice_line.id,
            'invoice_line_ids': [
                Command.create({
                    'name': 'standard_line',
                    'price_unit': 100.02,
                    'tax_ids': [Command.set(self.default_tax.ids)],
                }),
            ]
        })
        invoice.action_post()

        self._assert_export_invoice(invoice, 'invoice_with_rounding_line.xml')

    def test_export_invoice_exclude_postdated_moves(self):
        """Test that in case of Credit note A, originated from Invoice A but reconciled
           with Invoice B, we consider for DatiFattureCollegate xml element only
           documents dated not after credit note A
        """
        invoice_a = self.env['account.move'].with_company(self.company).create({
            'move_type': 'out_invoice',
            'invoice_date': '2022-03-24',
            'invoice_date_due': '2022-03-24',
            'partner_id': self.italian_partner_a.id,
            'invoice_line_ids': [
                Command.create({
                    'name': "Product A",
                    'price_unit': 800.40,
                    'tax_ids': [Command.set(self.default_tax.ids)],
                })
            ]
        })
        invoice_a.action_post()

        credit_note = invoice_a._reverse_moves([{
            'invoice_date': '2022-03-24',
        }])
        credit_note.write({
            'invoice_line_ids': [
                Command.clear(),
                Command.create({
                    'name': "Product A",
                    'price_unit': 500.0,
                    'tax_ids': [Command.set(self.default_tax.ids)],
                })
            ]
        })
        credit_note.action_post()
        credit_note.line_ids.filtered(lambda l: l.account_type == 'asset_receivable').remove_move_reconcile()

        invoice_b = self.env['account.move'].with_company(self.company).create({
            'move_type': 'out_invoice',
            'invoice_date': '2022-03-25',
            'invoice_date_due': '2022-03-25',
            'partner_id': self.italian_partner_a.id,
            'invoice_line_ids': [
                Command.create({
                    'name': "Product A",
                    'price_unit': 600,
                    'tax_ids': [Command.set(self.default_tax.ids)],
                })
            ]
        })
        invoice_b.action_post()
        (invoice_b.line_ids + credit_note.line_ids).filtered(lambda line: line.account_type in ('asset_receivable')).reconcile()
        self._assert_export_invoice(credit_note, 'invoice_exclude_postdated_moves.xml')

    def test_export_attachment(self):
        invoice_a = self.env['account.move'].with_company(self.company).create({
            'move_type': 'out_invoice',
            'invoice_date': '2022-03-24',
            'invoice_date_due': '2022-03-24',
            'partner_id': self.italian_partner_a.id,
            'invoice_line_ids': [
                Command.create({
                    'name': "Product A",
                    'price_unit': 800.40,
                    'tax_ids': [Command.set(self.default_tax.ids)],
                })
            ],
        })
        invoice_a.action_post()
        extra_attachment = self.env['ir.attachment'].create({
            'name': 'goodbye.pdf',
            'raw': b'i\'ve come to talk with you again',
        })

        self._assert_export_invoice(invoice_a, 'invoice_with_attachment.xml', pdf_values={
            'name': 'hello.pdf',
            'raw': b'hello darkness my old friend',
        }, extra_attachments=[{
            'id': extra_attachment.id,
            'manual': True,
            'name': extra_attachment.name,
        }])

    def test_export_XML_oss_tax(self):
        be_partner = self.env['res.partner'].create({
            'name': 'Alessi',
            'vat': 'BE0477472701',
            'country_id': self.env.ref('base.be').id,
            'is_company': True,
        })
        oss_tag = self.env.ref('l10n_eu_oss.tag_oss', raise_if_not_found=False)
        if not oss_tag:
            raise SkipTest("l10n_eu_oss Module not installed")

        oss_tax = self.env['account.tax'].create({
            'name': 'OSS Tax',
            'type_tax_use': 'sale',
            'amount': 20,
            'country_id': self.company.account_fiscal_country_id.id,
            'company_id': self.company.id,
            'invoice_repartition_line_ids': [
                Command.create({'repartition_type': 'base'}),
                Command.create({
                    'repartition_type': 'tax',
                    'tag_ids': [Command.set(oss_tag.ids)],
                }),
            ],
        })

        invoice = self.env['account.move'].with_company(self.company).create({
            'move_type': 'out_invoice',
            'invoice_date': '2022-03-24',
            'invoice_date_due': '2022-03-24',
            'partner_id': be_partner.id,
            'invoice_line_ids': [
                Command.create({
                    'name': "Product A",
                    'price_unit': 100,
                    'tax_ids': [Command.set(oss_tax.ids)],
                })
            ],
        })
        invoice.action_post()
        self._assert_export_invoice(invoice, 'invoice_with_oss_tax.xml')

    def test_export_invoice_uom_unicode_normalization(self):
        """Test that non-standard Unicode characters (e.g. m², m³) are correctly normalized for XML invoices."""

        self.product_a.uom_id = self.product_a.uom_id.copy({'name': 'm²'})
        invoice = self._create_invoice(
            partner_id=self.italian_partner_a,
            post=True,
            invoice_line_ids=[self._prepare_invoice_line(product_id=self.product_a, price_unit=800.40)],
        )

        xml = invoice._l10n_it_edi_render_xml()
        invoice_tree = etree.fromstring(xml)

        uom_nodes = invoice_tree.xpath("//*[local-name()='DettaglioLinee']/*[local-name()='UnitaMisura']")
        self.assertEqual(uom_nodes[0].text, 'm2')

    # Simplified tests ----------------------------------------------------
    def _force_simplified(self, partner, price_unit=100.00, document_type_code='TD07', move_type='out_invoice'):
        document_type = self.env['l10n_it.document.type'].search([('code', '=', document_type_code)], limit=1)
        return self.env['account.move'].with_company(self.company).create({
            'move_type': move_type,
            'invoice_date': '2022-03-24',
            'invoice_date_due': '2022-03-24',
            'partner_id': partner.id,
            'invoice_line_ids': [
                Command.create({
                    'name': 'cheap_line',
                    'price_unit': price_unit,
                    'tax_ids': [Command.set(self.default_tax.ids)],
                }),
            ],
            'l10n_it_document_type': document_type.id,
        })

    def _create_simplified_debit_note(self, partner, document_type_code=None):
        origin = self._force_simplified(partner, document_type_code='TD01')
        origin.action_post()
        debit_note = self._force_simplified(partner, document_type_code=document_type_code or 'TD05')
        debit_note.write({
            'debit_origin_id': origin.id,
            'ref': 'Price adjustment',
            'l10n_it_document_type': document_type_code and debit_note.l10n_it_document_type.id,
        })
        debit_note.action_post()
        return origin, debit_note

    def test_invoice_non_domestic_force_simplified(self):
        """ If the user forces a simplified document type (i.e. TD07) on a non-italian partner, an error is raised """
        invoice = self._force_simplified(self.american_partner)
        self.assertIn('simplified_partner', self._get_failed_check_codes(invoice))

    def test_invoice_domestic_force_simplified(self):
        """ If the user forces a simplified document type (i.e. TD07) on an italian partner, it works """
        invoice = self._force_simplified(self.italian_partner_a)
        self.assertEqual([], self._get_failed_check_codes(invoice))

    def test_invoice_pa_force_simplified(self):
        """ If the user forces a simplified document type (i.e. TD07) on an italian PA partner, errors are raised """
        invoice = self._force_simplified(self.italian_partner_b)
        self.assertIn('simplified_partner', self._get_failed_check_codes(invoice))

    def test_invoice_pa_force_simplified_partner_fails_checks(self):
        """ TD07 forced on a PA partner with a complete address must be blocked """
        invoice = self._force_simplified(self.italian_partner_b)
        invoice.action_post()
        self.assertIn('simplified_partner', self._get_failed_check_codes(invoice))

    def test_pa_invoice_missing_origin_document_type(self):
        """ A Public Administration invoice without Origin Document Type gets the Origin Document banner """
        invoice = self._force_simplified(self.italian_partner_b, document_type_code='TD01')
        alert = invoice._l10n_it_edi_export_data_check()['l10n_it_edi_move_missing_origin_document_type']
        self.assertEqual(['pa_origin_document'], alert['codes'])
        self.assertEqual(
            "Set the following missing information: Origin Document Type field on the Electronic Invoicing tab.",
            alert['message'],
        )

    def test_forced_simplified_document_types_foreign_partner_fails_checks(self):
        """ Simplified document types (TD07, TD08, TD09) forced on a foreign partner must be blocked """
        for code in ('TD07', 'TD08', 'TD09'):
            with self.subTest(document_type=code):
                invoice = self._force_simplified(self.american_partner, document_type_code=code)
                invoice.action_post()

                self.assertIn('simplified_partner', self._get_failed_check_codes(invoice))

                with self.assertRaises(UserError):
                    self.env['account.move.send']._generate_and_send_invoices(invoice, sending_methods=['manual'])
                self.assertFalse(invoice.l10n_it_edi_attachment_file)

    def test_forced_simplified_uses_simplified_template(self):
        """ Test that Template and FormatoTrasmissione are both simplified """
        invoice = self._force_simplified(self.italian_partner_a)
        invoice.action_post()
        tree = etree.fromstring(invoice._l10n_it_edi_render_xml())

        self.assertEqual(etree.QName(tree).localname, 'FatturaElettronicaSemplificata')
        self.assertEqual(tree.findtext('.//FormatoTrasmissione'), 'FSM10')
        self.assertEqual(tree.findtext('.//TipoDocumento'), 'TD07')

    def test_forced_simplified_price_over_threshold(self):
        """ If the user forces a simplified document type (i.e. TD07) on a price over the threshold (400€), errors are raised """
        invoice = self._force_simplified(self.italian_partner_a, price_unit=500.00)
        self.assertEqual(['simplified_amount'], self._get_failed_check_codes(invoice))

    def test_td01_under_threshold_complete_address_exported_as_td01(self):
        """ TD01 under 400€ to a domestic partner with a complete address gets exported as an ordinary invoice """
        invoice = self._force_simplified(self.italian_partner_a, document_type_code='TD01')
        invoice.action_post()
        tree = etree.fromstring(invoice._l10n_it_edi_render_xml())

        self.assertEqual(invoice.l10n_it_document_type.code, 'TD01')
        self.assertEqual(etree.QName(tree).localname, 'FatturaElettronica')
        self.assertEqual(tree.findtext('.//FormatoTrasmissione'), 'FPR12')

    def test_td01_price_under_threshold_missing_address_exported_as_td07(self):
        """ TD01 under 400€ to a domestic partner without address gets exported as simplified invoice (TD07) """
        invoice = self._force_simplified(self.italian_partner_no_address_codice, document_type_code='TD01')
        invoice.action_post()
        tree = etree.fromstring(invoice._l10n_it_edi_render_xml())

        self.assertEqual(invoice._l10n_it_edi_get_document_type(), 'TD07')
        self.assertEqual(etree.QName(tree).localname, 'FatturaElettronicaSemplificata')
        self.assertEqual(tree.findtext('.//FormatoTrasmissione'), 'FSM10')
        self.assertEqual(tree.findtext('.//TipoDocumento'), 'TD07')

    def test_td04_price_under_threshold_missing_address_exported_as_td08(self):
        """ TD04 under 400€ to a domestic partner without address gets exported as simplified credit note (TD08) """
        credit_note = self._force_simplified(self.italian_partner_no_address_codice, document_type_code='TD04', move_type='out_refund')
        credit_note.action_post()
        tree = etree.fromstring(credit_note._l10n_it_edi_render_xml())

        self.assertEqual(credit_note._l10n_it_edi_get_document_type(), 'TD08')
        self.assertEqual(etree.QName(tree).localname, 'FatturaElettronicaSemplificata')
        self.assertEqual(tree.findtext('.//FormatoTrasmissione'), 'FSM10')
        self.assertEqual(tree.findtext('.//TipoDocumento'), 'TD08')

    def test_td05_price_under_threshold_missing_address_exported_as_td09(self):
        """ TD05 under 400€ to a domestic partner without address gets exported as simplified debit note (TD09) """
        origin, debit_note = self._create_simplified_debit_note(self.italian_partner_no_address_codice, document_type_code='TD05')
        tree = etree.fromstring(debit_note._l10n_it_edi_render_xml())

        self.assertEqual(debit_note._l10n_it_edi_get_document_type(), 'TD09')
        self.assertEqual(etree.QName(tree).localname, 'FatturaElettronicaSemplificata')
        self.assertEqual(tree.findtext('.//FormatoTrasmissione'), 'FSM10')
        self.assertEqual(tree.findtext('.//TipoDocumento'), 'TD09')
        self.assertEqual(tree.findtext('.//DatiFatturaRettificata/NumeroFR'), origin.name)

    def test_debit_note_missing_address_computed_as_td09(self):
        """ A debit note without document type, under 400€ to a domestic partner without address, is computed as TD09 (not TD07) """
        _origin, debit_note = self._create_simplified_debit_note(self.italian_partner_no_address_codice)
        self.assertEqual(debit_note.l10n_it_document_type.code, 'TD09')

    def test_debit_note_complete_address_computed_as_td05(self):
        """ A debit note to a domestic partner with a complete address stays an ordinary debit note (TD05) """
        _origin, debit_note = self._create_simplified_debit_note(self.italian_partner_a)
        tree = etree.fromstring(debit_note._l10n_it_edi_render_xml())

        self.assertEqual(debit_note.l10n_it_document_type.code, 'TD05')
        self.assertEqual(etree.QName(tree).localname, 'FatturaElettronica')
        self.assertEqual(tree.findtext('.//TipoDocumento'), 'TD05')

    def test_td01_price_over_threshold_exported_as_td01(self):
        """ TD01 over 400€ to a domestic partner gets exported as an ordinary invoice """
        invoice = self._force_simplified(self.italian_partner_a, price_unit=500.00, document_type_code='TD01')
        invoice.action_post()
        tree = etree.fromstring(invoice._l10n_it_edi_render_xml())

        self.assertEqual(invoice.l10n_it_document_type.code, 'TD01')
        self.assertEqual(etree.QName(tree).localname, 'FatturaElettronica')
        self.assertEqual(tree.findtext('.//FormatoTrasmissione'), 'FPR12')
        self.assertEqual(tree.findtext('.//TipoDocumento'), 'TD01')

    def test_wizard_alerts_with_only_edi_format(self):
        """ When the Partner has the FatturaPA EDI format set, but nothing is ticked
        on the wizard, the checks raise an error before the XML is generated """
        invoice = self._force_simplified(self.italian_partner_no_VAT_no_codice)
        invoice.action_post()
        wizard = self.env['account.move.send.wizard'].with_context(active_model='account.move', active_ids=invoice.ids).create({})
        self.assertIn('vat_codice', self._get_failed_check_codes(invoice, wizard.alerts, key='l10n_it_edi_partner_config_missing'))

    def test_forced_simplified_no_vat_fails_checks(self):
        """ If partner has no VAT and Codice Fiscale the sending must be blocked """
        self.italian_partner_no_VAT_no_codice.invoice_edi_format = 'it_edi_xml'
        invoice = self._force_simplified(self.italian_partner_no_VAT_no_codice)
        invoice.action_post()

        self.assertNotIn('simplified_partner', self._get_failed_check_codes(invoice))
        self.assertIn('vat_codice', self._get_failed_check_codes(invoice, key='l10n_it_edi_partner_config_missing'))

        with self.assertRaises(UserError):
            self.env['account.move.send']._generate_and_send_invoices(invoice, sending_methods=['manual'])
        self.assertFalse(invoice.l10n_it_edi_attachment_file)

    def test_wizard_forced_simplified_success(self):
        """ Test the happy path for the wizard, partner has a VAT number, amount is correct, XML is generated """
        invoice = self._force_simplified(self.italian_partner_a)
        invoice.action_post()
        self.env['account.move.send']._generate_and_send_invoices(invoice, sending_methods=['manual'], extra_edis=[])
        self.assertTrue(invoice.l10n_it_edi_attachment_file)
