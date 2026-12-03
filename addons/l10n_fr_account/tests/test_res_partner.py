from odoo.tests.common import TransactionCase, tagged
from odoo.tools import mute_logger

from odoo.addons.account.tests.common import AccountTestInvoicingHttpCommon


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestL10nFrAccountResPartner(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.country_fr = cls.env.ref('base.fr')
        cls.vat = 'FR23334175221'
        cls.siret_1 = '78467169500087'
        cls.siret_2 = '71204961800739'

        cls.partner_1 = cls.env['res.partner'].create({
            'name': 'FR Company 1',
            'country_id': cls.country_fr.id,
            'vat': cls.vat,
        })
        cls.partner_2 = cls.env['res.partner'].create({
            'name': 'FR Company 2',
            'country_id': cls.country_fr.id,
            'vat': cls.vat,
        })

    def test_same_vat_different_siret(self):
        self.partner_1.l10n_fr_siret = self.siret_1
        self.partner_2.l10n_fr_siret = self.siret_2

        self.assertFalse(self.partner_2.same_vat_partner_id)

    def test_same_vat_same_siret(self):
        self.partner_1.l10n_fr_siret = self.siret_1
        self.partner_2.l10n_fr_siret = self.siret_1

        self.assertEqual(self.partner_2.same_vat_partner_id, self.partner_1)

    def test_same_vat_only_one_siret(self):
        self.partner_1.l10n_fr_siret = self.siret_1
        self.partner_2.l10n_fr_siret = False

        self.assertEqual(self.partner_2.same_vat_partner_id, self.partner_1)

    def test_same_vat_no_siret(self):
        self.partner_1.l10n_fr_siret = False
        self.partner_2.l10n_fr_siret = False

        self.assertEqual(self.partner_2.same_vat_partner_id, self.partner_1)


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestL10nFrAccountPortalAddress(AccountTestInvoicingHttpCommon):

    @mute_logger('odoo.http')
    def test_portal_address_siren(self):
        """The SIREN is offered on the portal and checkout address forms of a French (or overseas)
        address, and like the VAT, it can't be changed once an invoice has been issued."""
        country_fr = self.quick_ref('base.fr')
        country_re = self.quick_ref('base.re')
        country_be = self.quick_ref('base.be')
        portal_user = self._create_new_portal_user()
        partner = portal_user.partner_id
        self.authenticate(portal_user.login, portal_user.login)

        fr_info = self.make_jsonrpc_request(f'/my/address/country_info/{country_fr.id}', {'address_type': 'billing'})
        self.assertIn('FR_SIREN', fr_info['additional_identifiers_metadata'])
        self.assertNotIn('FR_SIRET', fr_info['additional_identifiers_metadata'])
        re_info = self.make_jsonrpc_request(f'/my/address/country_info/{country_re.id}', {'address_type': 'billing'})
        self.assertIn('FR_SIREN', re_info['additional_identifiers_metadata'])
        be_info = self.make_jsonrpc_request(f'/my/address/country_info/{country_be.id}', {'address_type': 'billing'})
        self.assertNotIn('FR_SIREN', be_info['additional_identifiers_metadata'])

        address_values = {
            'csrf_token': self.csrf_token(),
            'partner_id': partner.id,
            'name': "French Customer",
            'email': 'customer@example.com',
            'phone': '+33123456789',
            'street': "12 rue de Rivoli",
            'city': "Paris",
            'zip': '75001',
            'country_id': country_fr.id,
        }
        res = self.url_open('/my/address/submit', data={**address_values, 'FR_SIREN': '732829320'}).json()
        self.assertEqual(res, {'redirectUrl': '/my/addresses'})
        self.assertEqual(partner._get_additional_identifier('FR_SIREN'), '732829320')

        self.init_invoice('out_invoice', partner, amounts=[100], post=True)

        res = self.url_open('/my/address/submit', data={**address_values, 'FR_SIREN': '552008443'}).json()
        self.assertIn('FR_SIREN', res['invalid_fields'])
        self.assertEqual(partner._get_additional_identifier('FR_SIREN'), '732829320')
