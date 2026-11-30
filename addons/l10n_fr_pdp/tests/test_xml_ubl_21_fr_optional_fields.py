from lxml import etree

from odoo import Command
from odoo.fields import Date
from odoo.tests import tagged

from odoo.addons.account_edi_ubl_cii.tools.ubl_20_optional_fields import PEPPOL_INVOICE_OPTIONAL_FIELDS, \
    PEPPOL_INVOICE_OPTIONAL_LINE_FIELDS, PEPPOL_CREDIT_NOTE_OPTIONAL_FIELDS, PEPPOL_CREDIT_NOTE_OPTIONAL_LINE_FIELDS

from .common import TestL10nFrPdpCommon


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestL10nFrPdpOptionalFields(TestL10nFrPdpCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.ubl_namespaces = {
            'cbc': "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2",
            'cac': "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2",
        }

        # Delivery address of partner_a, distinct from its invoicing address (Lille).
        cls.partner_a_delivery = cls.env['res.partner'].create({
            'name': 'SUPER FRENCH PARTNER - Entrepôt Marseille',
            'type': 'delivery',
            'parent_id': cls.partner_a.id,
            'street': 'Quai de la Joliette, 42',
            'zip': '13002',
            'city': 'Marseille',
            'country_id': cls.env.ref('base.fr').id,
            'is_company': True,
        })

        # create the account.move fields.
        model_id = cls.env["ir.model"]._get_id("account.move")
        cls.env["ir.model.fields"].create([{
            "name": field_name,
            "model": "account.move",
            "model_id": model_id,
            "ttype": field_config['supported_types'][0],
            "state": "manual",
        }
            for field_name, field_config in
            (PEPPOL_INVOICE_OPTIONAL_FIELDS | PEPPOL_CREDIT_NOTE_OPTIONAL_FIELDS).items()
        ])

        # create the account.move.line fields.
        model_id = cls.env["ir.model"]._get_id("account.move.line")
        cls.env["ir.model.fields"].create([{
            "name": field_name,
            "model": "account.move.line",
            "model_id": model_id,
            "ttype": field_config['supported_types'][0],
            "state": "manual",
        }
            for field_name, field_config in (
                    PEPPOL_INVOICE_OPTIONAL_LINE_FIELDS | PEPPOL_CREDIT_NOTE_OPTIONAL_LINE_FIELDS
            ).items()
        ])

    @classmethod
    def subfolders(cls):
        return 'ubl_21_fr', 'invoice', 'fr'

    def _assert_delivery_address(self, xml_tree):
        """ The delivery address (partner_shipping_id) must be exported in cac:Delivery, distinct from the
        customer's postal address (partner_id).
        """

        def get_texts(node, xpaths):
            return {xpath: node.findtext(xpath, namespaces=self.ubl_namespaces) for xpath in xpaths}

        address_xpaths = [
            'cbc:StreetName',
            'cbc:CityName',
            'cbc:PostalZone',
            'cac:Country/cbc:IdentificationCode',
        ]

        delivery_nodes = xml_tree.findall('./cac:Delivery', self.ubl_namespaces)
        self.assertEqual(len(delivery_nodes), 1)
        delivery_node = delivery_nodes[0]

        self.assertEqual(
            get_texts(delivery_node.find('./cac:DeliveryLocation/cac:Address', self.ubl_namespaces), address_xpaths),
            {
                'cbc:StreetName': 'Quai de la Joliette, 42',
                'cbc:CityName': 'Marseille',
                'cbc:PostalZone': '13002',
                'cac:Country/cbc:IdentificationCode': 'FR',
            },
        )
        self.assertEqual(
            delivery_node.findtext('./cac:DeliveryParty/cac:PartyName/cbc:Name', namespaces=self.ubl_namespaces),
            'SUPER FRENCH PARTNER - Entrepôt Marseille',
        )

        # The customer keeps its own (invoicing) postal address.
        customer_address_node = xml_tree.find(
            './cac:AccountingCustomerParty/cac:Party/cac:PostalAddress', self.ubl_namespaces,
        )
        self.assertEqual(
            get_texts(customer_address_node, address_xpaths),
            {
                'cbc:StreetName': 'Rue Fabricy, 16',
                'cbc:CityName': 'Lille',
                'cbc:PostalZone': '59000',
                'cac:Country/cbc:IdentificationCode': 'FR',
            },
        )

    def test_export_invoice_optional_fields_ubl_21(self):
        invoice = self.env['account.move'].create({
            'partner_id': self.partner_a.id,
            'partner_shipping_id': self.partner_a_delivery.id,
            'move_type': 'out_invoice',
            'invoice_line_ids': [
                Command.create({
                    'product_id': self.product_a.id,
                    'x_studio_peppol_order_line_reference_id': "order_line1-1234",
                    'x_studio_peppol_buyers_item_id': "item1-1234",
                }),
                Command.create({
                    'product_id': self.product_a.id,
                    'x_studio_peppol_order_line_reference_id': "order_line2-1234",
                    'x_studio_peppol_buyers_item_id': "item2-1234",
                })
            ],
            'x_studio_peppol_tax_point_date': "2028-01-01",
            'x_studio_peppol_contract_document_reference_id': "contract-1234",
            'x_studio_peppol_despatch_document_reference_id': "despatch-1234",
            'x_studio_peppol_accounting_cost': "88.5",
            'x_studio_peppol_project_reference_id': "project-1234",
            'x_studio_peppol_order_reference_id': "order-1234",
            'x_studio_peppol_invoice_period_start_date': "2028-01-01",
            'x_studio_peppol_invoice_period_end_date': "2028-02-01",
        })

        invoice.action_post()

        xml_content = self.env['account.edi.xml.ubl_21_fr']._export_invoice(invoice)[0]
        xml_tree = etree.fromstring(xml_content)

        self._assert_delivery_address(xml_tree)

        tax_point_date = xml_tree.find('.//cbc:TaxPointDate', self.ubl_namespaces)
        self.assertEqual(tax_point_date.text, '2028-01-01')

        contract_document_reference_id = xml_tree.find('.//cac:ContractDocumentReference/cbc:ID', self.ubl_namespaces)
        self.assertEqual(contract_document_reference_id.text, 'contract-1234')

        despatch_document_reference_id = xml_tree.find('.//cac:DespatchDocumentReference/cbc:ID', self.ubl_namespaces)
        self.assertEqual(despatch_document_reference_id.text, 'despatch-1234')

        accounting_cost = xml_tree.find('.//cbc:AccountingCost', self.ubl_namespaces)
        self.assertEqual(accounting_cost.text, '88.5')

        project_reference_id = xml_tree.find('.//cac:ProjectReference/cbc:ID', self.ubl_namespaces)
        self.assertEqual(project_reference_id.text, 'project-1234')

        order_reference_id = xml_tree.find('.//cac:OrderReference/cbc:ID', self.ubl_namespaces)
        self.assertEqual(order_reference_id.text, 'order-1234')

        invoice_period_start_date = xml_tree.find('.//cac:InvoicePeriod/cbc:StartDate', self.ubl_namespaces)
        self.assertEqual(invoice_period_start_date.text, '2028-01-01')

        invoice_period_end_date = xml_tree.find('.//cac:InvoicePeriod/cbc:EndDate', self.ubl_namespaces)
        self.assertEqual(invoice_period_end_date.text, '2028-02-01')

        order_line_reference_id = xml_tree.findall('.//cac:InvoiceLine/cac:OrderLineReference/cbc:LineID',
                                                   self.ubl_namespaces)
        self.assertEqual(order_line_reference_id[0].text, 'order_line1-1234')
        self.assertEqual(order_line_reference_id[1].text, 'order_line2-1234')

        buyers_item_id = xml_tree.findall('.//cac:InvoiceLine/cac:Item/cac:BuyersItemIdentification/cbc:ID',
                                          self.ubl_namespaces)
        self.assertEqual(buyers_item_id[0].text, 'item1-1234')
        self.assertEqual(buyers_item_id[1].text, 'item2-1234')

    def test_export_credit_note_optional_fields_ubl_21(self):
        invoice = self.env['account.move'].create({
            'partner_id': self.partner_a.id,
            'partner_shipping_id': self.partner_a_delivery.id,
            'move_type': 'out_refund',
            'invoice_line_ids': [Command.create({
                'product_id': self.product_a.id,
                'x_studio_peppol_order_line_reference_id': "order_line1-1234",
                'x_studio_peppol_buyers_item_id': "item1-1234",
            }),
                Command.create({
                    'product_id': self.product_a.id,
                    'x_studio_peppol_order_line_reference_id': "order_line2-1234",
                    'x_studio_peppol_buyers_item_id': "item2-1234",
                })
            ],
            'x_studio_peppol_tax_point_date': "2028-01-01",
            'x_studio_peppol_contract_document_reference_id': "contract-1234",
            'x_studio_peppol_despatch_document_reference_id': "despatch-1234",
            'x_studio_peppol_accounting_cost': "88.5",
            'x_studio_peppol_order_reference_id': "order-1234",
            'x_studio_peppol_invoice_period_start_date': "2028-01-01",
            'x_studio_peppol_invoice_period_end_date': "2028-02-01",
        })

        invoice.action_post()

        xml_content = self.env['account.edi.xml.ubl_21_fr']._export_invoice(invoice)[0]
        xml_tree = etree.fromstring(xml_content)

        self._assert_delivery_address(xml_tree)

        tax_point_date = xml_tree.find('.//cbc:TaxPointDate', self.ubl_namespaces)
        self.assertEqual(tax_point_date.text, '2028-01-01')

        contract_document_reference_id = xml_tree.find('.//cac:ContractDocumentReference/cbc:ID', self.ubl_namespaces)
        self.assertEqual(contract_document_reference_id.text, 'contract-1234')

        despatch_document_reference_id = xml_tree.find('.//cac:DespatchDocumentReference/cbc:ID', self.ubl_namespaces)
        self.assertEqual(despatch_document_reference_id.text, 'despatch-1234')

        accounting_cost = xml_tree.find('.//cbc:AccountingCost', self.ubl_namespaces)
        self.assertEqual(accounting_cost.text, '88.5')

        order_reference_id = xml_tree.find('.//cac:OrderReference/cbc:ID', self.ubl_namespaces)
        self.assertEqual(order_reference_id.text, 'order-1234')

        invoice_period_start_date = xml_tree.find('.//cac:InvoicePeriod/cbc:StartDate', self.ubl_namespaces)
        self.assertEqual(invoice_period_start_date.text, '2028-01-01')

        invoice_period_end_date = xml_tree.find('.//cac:InvoicePeriod/cbc:EndDate', self.ubl_namespaces)
        self.assertEqual(invoice_period_end_date.text, '2028-02-01')

        order_line_reference_id = xml_tree.findall('.//cac:CreditNoteLine/cac:OrderLineReference/cbc:LineID',
                                                   self.ubl_namespaces)
        self.assertEqual(order_line_reference_id[0].text, 'order_line1-1234')
        self.assertEqual(order_line_reference_id[1].text, 'order_line2-1234')

        buyers_item_id = xml_tree.findall('.//cac:CreditNoteLine/cac:Item/cac:BuyersItemIdentification/cbc:ID',
                                          self.ubl_namespaces)
        self.assertEqual(buyers_item_id[0].text, 'item1-1234')
        self.assertEqual(buyers_item_id[1].text, 'item2-1234')

    def test_import_invoice_optional_fields_ubl_21(self):
        invoice = self._import_invoice_as_attachment_on(
            test_name='ubl_21_fr_in_optional_fields',
            journal=self.company_data['default_journal_purchase'],
        )

        self.assertRecordValues(invoice, [{
            'x_studio_peppol_tax_point_date': Date.from_string('2026-02-28'),
            'x_studio_peppol_contract_document_reference_id': 'whatever_peppol_contract_document_reference_id',
            'x_studio_peppol_despatch_document_reference_id': 'whatever_peppol_despatch_document_reference_id',
            'x_studio_peppol_accounting_cost': '123',
            'x_studio_peppol_order_reference_id': 'whatever_peppol_order_reference_id',
            'x_studio_peppol_invoice_period_start_date': Date.from_string('2026-02-27'),
            'x_studio_peppol_invoice_period_end_date': Date.from_string('2026-02-28'),
            'x_studio_peppol_project_reference_id': 'whatever_project_reference_id',
        }])

        self.assertRecordValues(invoice.invoice_line_ids, [{
            'x_studio_peppol_order_line_reference_id': 'whatever_order_line_reference_id',
            'x_studio_peppol_buyers_item_id': 'whatever_buyers_item_id',
        }])

    def test_import_credit_note_optional_fields_ubl_21(self):
        invoice = self._import_invoice_as_attachment_on(
            test_name='ubl_21_fr_in_credit_note_optional_fields',
            journal=self.company_data['default_journal_purchase'],
        )

        self.assertRecordValues(invoice, [{
            'x_studio_peppol_tax_point_date': Date.from_string('2026-02-28'),
            'x_studio_peppol_contract_document_reference_id': 'whatever_peppol_contract_document_reference_id',
            'x_studio_peppol_despatch_document_reference_id': 'whatever_peppol_despatch_document_reference_id',
            'x_studio_peppol_accounting_cost': '123',
            'x_studio_peppol_order_reference_id': 'whatever_peppol_order_reference_id',
            'x_studio_peppol_invoice_period_start_date': Date.from_string('2026-02-27'),
            'x_studio_peppol_invoice_period_end_date': Date.from_string('2026-02-28'),
        }])

        self.assertRecordValues(invoice.invoice_line_ids, [{
            'x_studio_peppol_order_line_reference_id': 'whatever_order_line_reference_id',
            'x_studio_peppol_buyers_item_id': 'whatever_buyers_item_id',
        }])
