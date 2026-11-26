from odoo.tests.common import TransactionCase, tagged

from odoo.addons.account_peppol.tests.common import (
    mock_can_connect,
    mock_connect,
    mock_lookup_not_found,
    mock_lookup_success,
)


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestL10nFrPdpPartnerOnPeppol(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env['ir.config_parameter'].sudo().set_str('account_peppol.edi.mode', 'test')

        cls.env.company.write({
            'country_id': cls.env.ref('base.be').id,
            'routing_identifier': '0208:0239843188',
            'account_peppol_phone_number': '+32483123456',
            'account_peppol_contact_email': 'yourcompany@test.example.com',
        })

        with mock_can_connect(), mock_connect(peppol_state='sender'), mock_lookup_not_found('0208:0239843188'):
            wizard = cls.env['peppol.registration'].create({})
            wizard.button_register_peppol_participant()

        cls.fr_partner = cls.env['res.partner'].create({
            'name': 'French Peppol Partner',
            'country_id': cls.env.ref('base.fr').id,
            'vat': 'FR23334175221',
            'invoice_edi_format': 'ubl_bis3',
            'routing_identifier': '0225:968515759_96851575905808',
        })

    def test_validate_fr_partner_from_peppol_company(self):
        """Checks that a Peppol (non-PDP) company verifies a 0225 partner through Peppol lookup so it can send BIS3"""
        partner = self.fr_partner
        self.assertEqual(self.env.company._get_peppol_proxy_type(), 'peppol')
        self.assertFalse(partner.l10n_fr_is_pdp)

        with mock_lookup_not_found('0225:968515759_96851575905808'):
            partner.button_account_peppol_check_partner_endpoint()
        self.assertRecordValues(partner, [{
            'peppol_verification_state': 'not_valid',
            'pdp_verification_display_state': 'peppol_not_valid',
            'invoice_edi_format': 'ubl_bis3',
        }])

        with mock_lookup_success('0225:968515759_96851575905808'):
            partner.button_account_peppol_check_partner_endpoint()
        self.assertRecordValues(partner, [{
            'peppol_verification_state': 'valid',
            'pdp_verification_display_state': 'peppol_valid',
            'invoice_edi_format': 'ubl_bis3',
        }])
