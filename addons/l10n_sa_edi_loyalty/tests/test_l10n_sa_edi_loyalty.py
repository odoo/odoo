from lxml import etree

from odoo.tests import tagged

from odoo.addons.l10n_sa_edi.tests.common import TestSaEdiCommon


@tagged('post_install_l10n', '-at_install', 'post_install')
class TestL10nSaEdiLoyalty(TestSaEdiCommon):

    def test_zatca_xml_excludes_gift_card_line(self):
        LoyaltyProgram = self.env['loyalty.program'].sudo()
        program = LoyaltyProgram.browse(LoyaltyProgram.create_from_template('gift_card')['res_id'])
        invoice = self._create_test_invoice(
            partner_id=self.partner_sa,
            invoice_line_ids=[
                {'product_id': self.product_a.id, 'price_unit': 200, 'tax_ids': self.tax_15.ids},
                {'product_id': program.reward_ids.discount_line_product_id.id, 'price_unit': -50},
            ],
        )
        invoice.action_post()
        gift_card_line = invoice.invoice_line_ids.filtered(lambda line: not line.tax_ids)
        self.assertEqual(invoice.amount_total, 180)
        self.assertFalse(gift_card_line._check_edi_line_tax_required())

        xml_root = etree.fromstring(invoice._l10n_sa_generate_zatca_template())
        namespaces = self.env['account.edi.xml.ubl_21.zatca']._l10n_sa_get_namespaces()
        self.assertEqual(len(xml_root.xpath('//cac:InvoiceLine', namespaces=namespaces)), 1)
        self.assertEqual(xml_root.xpath('//cac:LegalMonetaryTotal/cbc:PayableAmount/text()', namespaces=namespaces), ['230.00'])
