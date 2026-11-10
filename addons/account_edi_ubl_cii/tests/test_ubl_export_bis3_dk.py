from lxml import etree

from odoo.addons.account_edi_ubl_cii.tests.common import TestUblBis3Common
from odoo.tests import tagged


@tagged('post_install_l10n', 'post_install', '-at_install', *TestUblBis3Common.extra_tags)
class TestUblExportBis3DK(TestUblBis3Common):

    @classmethod
    def _create_company(cls, **create_values):
        company = super()._create_company(**create_values)
        company.partner_id.write({
            'street': "Nørregade 1",
            'zip': "1165",
            'city': "København",
            'vat': 'DK12345674',
            'additional_identifiers': {'DK_CVR': '12345674'},
            'country_id': cls.env.ref('base.dk').id,
        })
        return company

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.partner_dk = cls.env['res.partner'].create({
            **cls._create_partner_default_values(),
            'name': 'partner_dk',
            'street': "Vesterbrogade 1",
            'zip': "1620",
            'city': "København",
            'vat': 'DK88146328',
            'additional_identifiers': {'DK_CVR': '88146328'},
            'country_id': cls.env.ref('base.dk').id,
            'routing_identifier': '0088:5790000000005',  # GLN
        })
        cls.invoice = cls._create_invoice_one_line(product_id=cls.product_a, partner_id=cls.partner_dk, post=True)

    def _export_party_legal_entity_company_id(self, invoice, party):
        xml, errors = self.env['account.edi.xml.ubl_bis3']._export_invoice(invoice)
        node = etree.fromstring(xml).find(
            f'.//{{*}}{party}/{{*}}Party/{{*}}PartyLegalEntity/{{*}}CompanyID'
        )
        return node, errors

    def test_export_party_legal_entity_cvr(self):
        """ DK-R-014 / DK-R-017: PartyLegalEntity/CompanyID must be the CVR number with schemeID 0184,
        even when the routing endpoint of the partner is not a CVR number (e.g. GLN). """
        for party, cvr in (('AccountingSupplierParty', '12345674'), ('AccountingCustomerParty', '88146328')):
            node, errors = self._export_party_legal_entity_company_id(self.invoice, party)
            self.assertFalse(errors)
            self.assertEqual(node.text, cvr)
            self.assertEqual(node.get('schemeID'), '0184')
