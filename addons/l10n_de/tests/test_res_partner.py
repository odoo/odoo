# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.tests import TransactionCase, tagged


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestResPartnerDE(TransactionCase):
    _test_user_groups = None  # FIXME list needed groups

    def test_suggested_invoice_edi_format(self):
        company_de, company_us = self.env['res.company'].create([
            {'name': 'DE', 'country_id': self.env.ref('base.de').id},
            {'name': 'US', 'country_id': self.env.ref('base.us').id},
        ])
        partner_de, partner_at = self.env['res.partner'].with_company(company_de).create([
            {'name': 'Kunde DE', 'country_id': self.env.ref('base.de').id},
            {'name': 'Kunde AT', 'country_id': self.env.ref('base.at').id},
        ])
        self.assertEqual(partner_de.invoice_edi_format, 'zugferd')
        self.assertEqual(partner_de._get_peppol_edi_format(), 'ubl_bis3')
        self.assertFalse(partner_de.with_company(company_us).invoice_edi_format)
        self.assertFalse(partner_at.invoice_edi_format)

        partner_de.additional_identifiers = {'DE_LTW': '991-12345-67'}
        self.assertEqual(partner_de.invoice_edi_format, 'xrechnung')
        self.assertEqual(partner_de._get_peppol_edi_format(), 'xrechnung')

        partner_de.invoice_edi_format = False
        self.assertFalse(partner_de.invoice_edi_format)
