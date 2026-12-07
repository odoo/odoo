from lxml import etree

from odoo import Command, fields
from .common import TestUblBis3Common, TestUblCiiBECommon
from odoo.tests import tagged


@tagged('post_install_l10n', 'post_install', '-at_install', *TestUblBis3Common.extra_tags)
class TestUblExportBis3SelfInvoiceBE(TestUblBis3Common, TestUblCiiBECommon):

    _test_user_groups = None  # FIXME list needed groups

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.self_billing_journal = cls.env['account.journal'].create({
            'name': 'Self Billing',
            'code': 'SB',
            'type': 'purchase',
            'is_self_billing': True,
        })

    @classmethod
    def subfolders(cls):
        subfolder_format, _subfolder_document, subfolder_country = super().subfolders()
        return subfolder_format, 'invoice_selfbilling', subfolder_country

    def test_export_selfbilling(self):
        self.env['res.partner'].create({
            'name': 'custom delivery address',
            'parent_id': self.company.partner_id.id,
            'type': 'delivery',
            'street': 'Chaussée de Namur 40',
            'city': 'Ramillies',
            'zip': '1367',
            'global_location_number': '9780471117094',
            'country_id': self.ref('base.be'),
        })
        tax_21 = self.percent_tax(21.0, type_tax_use='purchase')
        product = self._create_product(standard_price=100.0, supplier_taxes_id=tax_21.ids)
        invoice = self._create_invoice_one_line(
            move_type='in_invoice',
            journal_id=self.self_billing_journal.id,
            product_id=product,
            partner_id=self.partner_be,
            post=True,
        )

        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'test_invoice_selfbilling')

    def test_invoice_selfbilling_reverse_charge(self):
        # We add a VAT number so that the reverse-charge tax is correctly given TaxCategoryCode K (intra-community supply)
        self.partner_lu_dig.write({
            'routing_identifier': '9938:LU12345613',
            'vat': 'LU12345613',
        })
        tax_21_reverse_charge = self.percent_tax(
            21.0,
            type_tax_use='purchase',
            invoice_repartition_line_ids=[
                Command.create({'repartition_type': 'base', 'factor_percent': 100.0}),
                Command.create({'repartition_type': 'tax', 'factor_percent': 100.0}),
                Command.create({'repartition_type': 'tax', 'factor_percent': -100.0}),
            ],
            refund_repartition_line_ids=[
                Command.create({'repartition_type': 'base', 'factor_percent': 100.0}),
                Command.create({'repartition_type': 'tax', 'factor_percent': 100.0}),
                Command.create({'repartition_type': 'tax', 'factor_percent': -100.0}),
            ],
        )
        product = self._create_product(standard_price=100.0, supplier_taxes_id=tax_21_reverse_charge.ids)

        invoice = self._create_invoice_one_line(
            move_type='in_invoice',
            journal_id=self.self_billing_journal.id,
            product_id=product,
            partner_id=self.partner_lu_dig,
            post=True,
        )

        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'test_invoice_selfbilling_reverse_charge')

    def test_credit_note_selfbilling(self):
        tax_21 = self.percent_tax(21.0, type_tax_use='purchase')
        product = self._create_product(standard_price=100.0, supplier_taxes_id=tax_21.ids)

        invoice = self._create_invoice_one_line(
            move_type='in_refund',
            journal_id=self.self_billing_journal.id,
            product_id=product,
            partner_id=self.partner_be,
            post=True,
        )

        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'test_credit_note_selfbilling')

    def test_credit_note_self_billing_payment_mandate_active(self):
        self.ensure_installed('account_sepa_direct_debit')
        self.env.company.sdd_creditor_identifier = 'BE30ZZZ300D000000042'
        self._create_sdd_mandate(
            partner=self.partner_be,
            account_number='BE68539007547034',
            end_date=fields.Date.add(fields.Date.today(), days=5),
        )
        tax_21 = self.percent_tax(21.0, type_tax_use='purchase')
        product = self._create_product(standard_price=100.0, supplier_taxes_id=tax_21.ids)
        credit_note = self._create_invoice_one_line(
            journal_id=self.self_billing_journal.id,
            product_id=product,
            partner_id=self.partner_be,
            move_type='in_refund',
            post=True,
        )
        self._generate_invoice_ubl_file(credit_note)
        self._assert_invoice_ubl_file(credit_note, 'test_credit_note_self_billing_payment_mandate_active')

    def test_credit_note_self_billing_payment_mandate_expired(self):
        """Ensure inactive mandate (expired) will not be exported as a PaymentMandate node"""
        self.ensure_installed('account_sepa_direct_debit')
        self.env.company.sdd_creditor_identifier = 'BE30ZZZ300D000000042'
        self._create_sdd_mandate(
            partner=self.partner_be,
            account_number='BE68539007547034',
            start_date=fields.Date.subtract(fields.Date.today(), days=3),
            end_date=fields.Date.subtract(fields.Date.today(), days=1),
        )
        tax_21 = self.percent_tax(21.0, type_tax_use='purchase')
        product = self._create_product(standard_price=100.0, supplier_taxes_id=tax_21.ids)
        invoice = self._create_invoice_one_line(
            journal_id=self.self_billing_journal.id,
            product_id=product,
            partner_id=self.partner_be,
            move_type='in_refund',
            post=True,
        )
        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'test_credit_note_self_billing_payment_mandate_expired')

    def test_credit_note_selfbilling_billing_reference(self):
        """ [BT-25] A self-billed credit note references the self-billed invoice it is reconciled with. """
        tax_21 = self.percent_tax(21.0, type_tax_use='purchase')
        product = self._create_product(standard_price=100.0, supplier_taxes_id=tax_21.ids)
        invoice = self._create_invoice_one_line(
            move_type='in_invoice',
            journal_id=self.self_billing_journal.id,
            product_id=product,
            partner_id=self.partner_be,
            post=True,
        )
        credit_note = self._create_invoice_one_line(
            move_type='in_refund',
            journal_id=self.self_billing_journal.id,
            product_id=product,
            partner_id=self.partner_be,
            post=True,
        )
        (invoice + credit_note).line_ids.filtered(lambda line: line.display_type == 'payment_term').reconcile()

        xml_tree = etree.fromstring(self.env['account.edi.xml.ubl_bis3']._export_invoice(credit_note)[0])
        billing_reference_ids = [
            node.text
            for node in xml_tree.findall('./{*}BillingReference/{*}InvoiceDocumentReference/{*}ID')
        ]
        self.assertEqual(billing_reference_ids, [invoice.name])
