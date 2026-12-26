# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo.tests import Form, TransactionCase, tagged


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestL10nPaAddress(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.corregimiento = cls.env.ref('l10n_pa.correg_pa_8_10_4')  # Mateo Iturralde, San Miguelito
        cls.poblado = cls.env.ref('l10n_pa_address.poblado_pa_8_10_4_2')  # Paraíso
        cls.barrio = cls.env.ref('l10n_pa_address.barrio_pa_8_10_4_2_1')  # Paraíso

    def test_code_matches_parent(self):
        """The DGI code of a poblado or barrio is the code of its parent plus its own number."""
        poblados = self.env['l10n_pa.res.city.corregimiento.poblado'].search([])
        self.assertFalse(poblados.filtered(
            lambda poblado: not poblado.l10n_pa_code.startswith(f'{poblado.corregimiento_id.l10n_pa_code}-'),
        ).mapped('l10n_pa_code'))
        barrios = self.env['l10n_pa.res.city.corregimiento.poblado.barrio'].search([])
        self.assertFalse(barrios.filtered(
            lambda barrio: not barrio.l10n_pa_code.startswith(f'{barrio.poblado_id.l10n_pa_code}-'),
        ).mapped('l10n_pa_code'))

    def test_partner_address_levels(self):
        with Form(self.env['res.partner']) as partner_form:
            partner_form.name = 'Ana Pérez'
            partner_form.country_id = self.env.ref('base.pa')

            # choosing a barrio fills in its poblado, corregimiento and district
            partner_form.l10n_pa_barrio = self.barrio
            self.assertEqual(partner_form.l10n_pa_poblado, self.poblado)
            self.assertEqual(partner_form.l10n_pa_corregimiento, self.corregimiento)
            self.assertEqual(partner_form.city_id, self.env.ref('l10n_pa.city_pa_8_10'))

            # changing to a corregimiento elsewhere clears the poblado and barrio
            partner_form.l10n_pa_corregimiento = self.env.ref('l10n_pa.correg_pa_8_10_2')
            self.assertFalse(partner_form.l10n_pa_poblado)
            self.assertFalse(partner_form.l10n_pa_barrio)
