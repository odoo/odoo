# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo.tests import Form, TransactionCase, tagged

from odoo.addons.l10n_pa_postal_code.tools.postal_code import decode_postal_code


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestL10nPaPostalCode(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.corregimiento = cls.env.ref('l10n_pa.correg_pa_8_10_4')  # Mateo Iturralde, San Miguelito
        cls.poblado = cls.env.ref('l10n_pa_address.poblado_pa_8_10_4_2')  # Paraíso
        cls.barrio = cls.env.ref('l10n_pa_address.barrio_pa_8_10_4_2_1')  # Paraíso

    def test_decode_postal_code(self):
        decoded = decode_postal_code('AMAXG-FL434')
        self.assertAlmostEqual(decoded.lat, 9.033004, places=6)
        self.assertAlmostEqual(decoded.lng, -79.500010, places=6)
        self.assertEqual(decoded.level, 'pico')
        # the estafeta prefix, separators and case don't matter
        self.assertEqual(decode_postal_code('axgfl434'), decoded)
        self.assertEqual(decode_postal_code('AXG FL434').level, 'pico')
        self.assertEqual(decode_postal_code('AXGFL4').level, 'nano')
        for malformed in ('', 'AXGFL43', 'AXGFL43O', 'AMAXGFL4342Z', False):
            with self.subTest(code=malformed):
                self.assertIsNone(decode_postal_code(malformed))

    def test_locate_postal_code(self):
        Partner = self.env['res.partner']
        self.assertEqual(
            Partner._l10n_pa_locate_postal_code('AMAXG-FL434'),
            (self.corregimiento, self.poblado, self.barrio, None),
        )
        for code, expected_warning in (
            ('AXGFL43O', "Invalid postal code"),
            ('ZZ', "Corregimiento not found"),  # in the Pacific Ocean
        ):
            with self.subTest(code=code):
                *records, warning = Partner._l10n_pa_locate_postal_code(code)
                self.assertFalse(any(records))
                self.assertEqual(warning['title'], expected_warning)

    def test_partner_address_from_postal_code(self):
        with Form(self.env['res.partner']) as partner_form:
            partner_form.name = 'Ana Pérez'
            partner_form.country_id = self.env.ref('base.pa')
            partner_form.zip = 'AMAXG-FL434'
            self.assertEqual(partner_form.city_id, self.env.ref('l10n_pa.city_pa_8_10'))
            self.assertEqual(partner_form.l10n_pa_corregimiento, self.corregimiento)
            self.assertEqual(partner_form.l10n_pa_poblado, self.poblado)
            self.assertEqual(partner_form.l10n_pa_barrio, self.barrio)

    def test_company_address_from_postal_code(self):
        company = self.env['res.company'].create({'name': 'PA Address Company', 'country_id': self.env.ref('base.pa').id})
        with Form(company) as company_form:
            company_form.zip = 'AMAXG-FL434'
            self.assertEqual(company_form.city, 'San Miguelito')
            self.assertEqual(company_form.state_id, self.env.ref('base.state_pa_8'))
            self.assertEqual(company_form.l10n_pa_corregimiento, self.corregimiento)
            self.assertEqual(company_form.l10n_pa_barrio, self.barrio)
