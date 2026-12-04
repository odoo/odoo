from odoo import Command
from odoo.addons.account_edi_ubl_cii.tests.test_ubl_import_bis3_invoice_be import TestUblImportBis3InvoiceBE
from odoo.tests import tagged

from freezegun import freeze_time


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestUblImportBis3InvoiceBERetrievePartner(TestUblImportBis3InvoiceBE):

    _test_user_groups = None  # FIXME list needed groups

    @freeze_time('2020-01-01')
    def test_import_partner_creation(self):
        self.partner_be.unlink()
        self.assertFalse(self.env['res.partner'].search([('vat', '=', 'BE0477472701')]))

        # Test the partner has been created.
        invoice = self._import_invoice_as_attachment_on(
            test_name='test_import_partner_creation',
            journal=self.company_data['default_journal_sale'],
        )
        partner = invoice.partner_id
        self.assertRecordValues(partner, [{
            'name': "My Belgian Partner",
            'street': "Rue des Trucs 9",
            'city': "Bidule",
            'zip': "6713",
            'vat': 'BE0477472701',
            'routing_identifier': '0208:0477472701',
        }])

        # Test the partner has been retrieved.
        invoice = self._import_invoice_as_attachment_on(
            test_name='test_import_partner_creation',
            journal=self.company_data['default_journal_sale'],
        )
        self.assertRecordValues(invoice.partner_id, [{'id': partner.id}])

    def test_import_partner_creation_unknown_endpoint_scheme(self):
        """ The endpoint is dropped when its scheme (GLN) is not one a partner can hold: the partner is
        created, with the routing identifier of its VAT number.
        """
        self.partner_be.unlink()

        invoice = self._import_invoice_as_attachment_on(
            test_name='test_import_partner_creation_unknown_endpoint_scheme',
            journal=self.company_data['default_journal_sale'],
        )
        self.assertRecordValues(invoice.partner_id, [{
            'name': "My Belgian Partner",
            'vat': 'BE0477472701',
            'routing_identifier': '0208:0477472701',
        }])

    def test_import_partner_vat_in_other_country(self):
        """ Test that the country is taken into account when matching partners by VAT. """
        bill = self._import_invoice_as_attachment_on(test_name='test_import_partner_vat_in_other_country')
        branch = bill.partner_id

        self.assertNotEqual(branch, self.partner_be)
        self.assertRecordValues(branch, [{
            'name': "partner_be, Dutch branch",
            'vat': 'BE0477472701',
            'country_id': self.env.ref('base.nl').id,
            'city': "Amsterdam",
            'is_company': True,
        }])

    def test_import_partner_vat_in_two_countries(self):
        """ Test that the partner of the document's country is picked among the partners sharing its VAT. """
        partner_nl = self._create_partner_be(name="partner_be, Dutch branch", country_id=self.env.ref('base.nl').id)

        # The Dutch partner comes first in the search order
        invoice = self._import_invoice_as_attachment_on(
            test_name='test_import_partner_creation',
            journal=self.company_data['default_journal_sale'],
        )
        self.assertEqual(invoice.partner_id, self.partner_be)

        # The Belgian partner comes first in the search order
        self.partner_be.supplier_rank = 1
        bill = self._import_invoice_as_attachment_on(test_name='test_import_partner_vat_in_other_country')
        self.assertEqual(bill.partner_id, partner_nl)

    @freeze_time('2020-01-01')
    def test_import_partner_vat_no_prefix(self):
        """
        Ensure that the partner is matched by VAT and kept, instead of being considered as a VAT mismatch
        and creating a duplicate, when the country prefix is missing either from the stored VAT
        or from the document (the country being only given by the address).
        """
        for stored_vat, test_name in (
            ('0477472701', 'test_import_partner_creation'),  # Prefix missing in the DB
            ('BE0477472701', 'test_partial_import_partner_document_vat_no_prefix'),  # Prefix missing in the document
        ):
            with self.subTest(stored_vat=stored_vat, test_name=test_name):
                self.partner_be.vat = stored_vat
                partner_count = self.env['res.partner'].search_count([])
                invoice = self._import_invoice_as_attachment_on(
                    test_name=test_name,
                    journal=self.company_data['default_journal_sale'],
                )
                self.assertEqual(invoice.partner_id, self.partner_be)
                self.assertEqual(self.env['res.partner'].search_count([]), partner_count)

    def test_check_vat_match_country_prefixes(self):
        """ Ensure that the VAT comparison ignores the country prefixes, including VAT-specific ones. """
        AccountEdiCommon = self.env['account.edi.common']
        for country_code, stored_vat, document_vat, expected in (
            ('BE', '0477472701', 'BE0477472701', True),
            ('BE', 'BE0477472701', '0477472701', True),
            ('BE', '0477472701', 'BE0403170701', False),
            ('GR', '047747270', 'GR047747270', True),
            ('GR', 'EL047747270', '047747270', True),
            ('GR', 'GR047747270', 'EL047747270', True),
            ('GB', '123456789', 'GB123456789', True),
            ('GB', 'XI123456789', '123456789', True),
            ('GB', 'GB123456789', 'XI123456789', True),
            ('JP', '7000012050002', 'JP7000012050002', True),
            ('JP', 'T7000012050002', '7000012050002', True),
            ('JP', 'JP7000012050002', 'T7000012050002', True),
        ):
            with self.subTest(country_code=country_code, stored_vat=stored_vat, document_vat=document_vat):
                partner = self.env['res.partner'].with_context(no_vat_validation=True).create(
                    {
                        'name': "Test Partner",
                        'vat': stored_vat,
                    }
                )
                collected_values = {'customer_values': {'country_code': country_code}}
                self.assertEqual(
                    AccountEdiCommon._check_customer_vat_match(partner, document_vat, collected_values),
                    expected,
                )

    @freeze_time('2020-01-01')
    def test_import_partner_creation_ch(self):
        """
        Ensure that a CH partner can be created and re-matched on subsequent imports,
        including when the partner's stored VAT uses a different language suffix
        (TVA/IVA/MWST) than the one present in the EDI document.
        """
        self.assertFalse(self.env['res.partner']._retrieve_partner(vat='CHE-107.787.577 TVA'))

        # Test the partner has been created.
        invoice = self._import_invoice_as_attachment_on(
            test_name='test_import_partner_creation_ch',
            journal=self.company_data['default_journal_sale'],
        )
        partner = invoice.partner_id
        self.assertRecordValues(partner, [{
            'name': "CH Supplier",
            'street': "Swiss 1",
            'city': "Swiss",
            'zip': "12345",
            'vat': 'CHE-107.787.577 TVA',
            'routing_identifier': '9927:CHE-107.787.577TVA',
        }])

        # Test the partner has been retrieved.
        invoice = self._import_invoice_as_attachment_on(
            test_name='test_import_partner_creation_ch',
            journal=self.company_data['default_journal_sale'],
        )
        self.assertRecordValues(invoice.partner_id, [{'id': partner.id}])

        # Test that other lang suffixes are correctly matched
        partner.vat = 'CHE-107.787.577 IVA'
        invoice_iva = self._import_invoice_as_attachment_on(
            test_name='test_import_partner_creation_ch',
            journal=self.company_data['default_journal_sale'],
        )
        self.assertRecordValues(invoice_iva.partner_id, [{'id': partner.id}])

        partner.vat = 'CHE-107.787.577 MWST'
        invoice_mwst = self._import_invoice_as_attachment_on(
            test_name='test_import_partner_creation_ch',
            journal=self.company_data['default_journal_sale'],
        )
        self.assertRecordValues(invoice_mwst.partner_id, [{'id': partner.id}])

    @freeze_time('2020-01-01')
    def test_import_partner_creation_email(self):
        self.partner_be.unlink()
        self.assertFalse(self.env['res.partner'].search([('vat', '=', 'DE0477472701')]))

        # Test the partner has been created.
        invoice = self._import_invoice_as_attachment_on(
            test_name='test_import_partner_creation_email',
            journal=self.company_data['default_journal_sale'],
        )
        partner = invoice.partner_id
        self.assertRecordValues(partner, [{
            'name': "My Belgian Partner",
            'street': "Rue des Trucs 9",
            'city': "Bidule",
            'zip': "6713",
            'vat': 'BE0477472701',
            'routing_scheme': 'EM',
            'routing_endpoint': 'info@belgium.test',
        }])

        # Test the partner has been retrieved.
        invoice = self._import_invoice_as_attachment_on(
            test_name='test_import_partner_creation_email',
            journal=self.company_data['default_journal_sale'],
        )
        self.assertRecordValues(invoice.partner_id, [{'id': partner.id}])

    @freeze_time('2020-01-01')
    def test_import_partner_creation_b2c(self):
        """
        Ensure we can create a B2C partner when importing a ubl,
        even if the partner doesn't have a VAT number.
        """

        # Test the partner has been created.
        invoice = self._import_invoice_as_attachment_on(
            test_name='test_import_partner_creation_b2c',
            journal=self.company_data['default_journal_sale'],
        )
        partner = invoice.partner_id
        self.assertRecordValues(partner, [{
            'name': "Jean-Claude",
            'street': "Rue des Trucs 9",
            'city': "Bidule",
            'zip': "6713",
        }])

        # Test the partner has been retrieved.
        invoice = self._import_invoice_as_attachment_on(
            test_name='test_import_partner_creation_b2c',
            journal=self.company_data['default_journal_sale'],
        )
        self.assertRecordValues(invoice.partner_id, [{'id': partner.id}])

    @freeze_time('2020-01-01')
    def test_import_partner_retrieval_no_contact(self):
        self.env['res.partner'].create({
            'parent_id': self.partner_be.id,
            'name': 'My contact',
            'company_id': self.partner_be.company_id.id,
        })

        # Test the partner has been retrieved.
        invoice = self._import_invoice_as_attachment_on(
            test_name='test_import_partner_creation',
            journal=self.company_data['default_journal_sale'],
        )
        self.assertEqual(self.partner_be, invoice.partner_id, "We find the belgian partner, not his contact")

    def test_import_bill_vat_in_party_identification(self):
        """ Some Peppol emitters add the supplier VAT only in
        cac:PartyIdentification/cbc:ID, not in PartyTaxScheme/cbc:CompanyID.
        """
        invoice = self._import_invoice_as_attachment_on(
            test_name='test_import_bill_vat_in_party_identification',
            journal=self.company_data['default_journal_purchase'],
        )
        self.assertEqual(invoice.partner_id.vat, 'BE0239843188')
        self.assertEqual(invoice.partner_bank_id.partner_id, invoice.partner_id)

    def test_import_bill_endpoint_in_party_tax_scheme(self):
        """Test that if the supplier has no VAT and PartyTaxScheme/cbc:CompanyID
        is filled with the Peppol endpoint, it is not imported as the VAT."""
        self.partner_be.write({'vat': False, 'additional_identifiers': False})
        self.assertRecordValues(self.partner_be, [{'vat': False, 'routing_scheme': False, 'routing_endpoint': False}])

        invoice = self._import_invoice_as_attachment_on(
            test_name='test_import_bill_endpoint_in_party_tax_scheme',
            journal=self.company_data['default_journal_purchase'],
        )
        self.assertEqual(invoice.partner_id, self.partner_be)
        self.assertRecordValues(self.partner_be, [{'vat': False, 'routing_scheme': False, 'routing_endpoint': False}])

    def test_partial_import_partner_retrieval_bank_account_number(self):
        """Check that the bank account number is used to retrieve the vendor when importing a Bis 3 bill."""
        partner_bank = self.env['res.partner.bank'].create({
            'account_number': 'BE43200112345678',
            'partner_id': self.partner_a.id,
            'allow_out_payment': True,
        })
        # Update partner_a and link it with the bank account we created
        self.partner_a.update({
            'name': "Test Partner",
            'street': "42 Maze street",
            'city': "Berlin",
            'zip': "6534",
            'vat': False,  # Clear the VAT field so the partner can only be found through the bank account number
            'country_id': self.env.ref('base.be').id,
            'bank_ids': partner_bank.ids,
        })
        invoice = self._import_invoice_as_attachment_on(
            test_name='test_partial_import_partner_retrieval_bank_account_number',
            journal=self.company_data['default_journal_purchase'],
        )
        # partner_a should be matched through the bank account number and its VAT should be filled in from the XML
        self.assertEqual(invoice.partner_id, self.partner_a)
        self.assertEqual(invoice.partner_id.vat, self.partner_a.vat)

        # Change the VAT to trigger the VAT mismatch logic
        self.partner_a.vat = 'BE0403170701'
        # A new partner should be created
        invoice = self._import_invoice_as_attachment_on(
            test_name='test_partial_import_partner_retrieval_bank_account_number',
            journal=self.company_data['default_journal_purchase'],
        )
        self.assertRecordValues(invoice.partner_id, [{
            'name': "My Belgian Partner",
            'street': "Rue des Trucs 9",
            'city': "Bidule",
            'zip': "6713",
            'vat': 'BE0727720427',
            'country_id': self.env.ref('base.be').id,
        }])

    def test_partial_import_partner_retrieval_own_bank_account_number(self):
        """ Test that for a customer invoice, the PayeeFinancialAccount is the company's own bank account,
        it must not be used to retrieve the customer.
        """
        invoice = self._import_invoice_as_attachment_on(
            test_name='test_partial_import_partner_retrieval_own_bank_account_number',
            journal=self.company_data['default_journal_sale'],
        )
        # The own bank account must not match the company's partner: a new customer is created instead
        customer = invoice.partner_id
        self.assertNotEqual(customer, self.env.company.partner_id)
        self.assertRecordValues(customer, [{
            'name': "Partner without VAT",
            'email': "partner.without@vat.com",
            'vat': False,
            'country_id': self.env.ref('base.be').id,
        }])

        # Once the customer exists, it is retrieved with its email
        invoice = self._import_invoice_as_attachment_on(
            test_name='test_partial_import_partner_retrieval_own_bank_account_number',
            journal=self.company_data['default_journal_sale'],
        )
        self.assertEqual(invoice.partner_id, customer)

    def test_import_bill_multiple_payment_means(self):
        """ A bill listing several PaymentMeans must keep the reference once
        and use the bank account already trusted by the supplier instead of a "random" one
        """
        supplier = self._create_partner_be(
            bank_ids=[Command.create({'account_number': 'BE00001', 'allow_out_payment': True})],
        )
        trusted_bank = supplier.bank_ids
        invoice = self._import_invoice_as_attachment_on(test_name='test_import_bill_multiple_payment_means')
        self.assertRecordValues(invoice, [{
            'partner_id': supplier.id,
            'payment_reference': '+++987/6543/12345+++',
            'partner_bank_id': trusted_bank.id,
        }])
        self.assertEqual(
            set(supplier.bank_ids.mapped('sanitized_account_number')),
            {'BE00001', 'BE00002', 'BE00003'},
        )
        self.assertEqual(supplier.bank_ids.filtered('allow_out_payment'), trusted_bank)
