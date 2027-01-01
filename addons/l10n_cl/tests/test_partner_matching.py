from odoo.tests import TransactionCase, tagged


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestL10nClPartnerMatching(TransactionCase):

    def test_retrieve_partner_chilean_vat_formats(self):
        """A RUT stored in the Chilean format must be found whatever format the incoming VAT uses."""
        partner = self.env['res.partner'].create({
            'name': 'CL Test',
            'country_id': self.ref('base.cl'),
            'l10n_latam_identification_type_id': self.ref('l10n_cl.it_RUT'),
            'vat': '76086428-5',
        })

        for vat in ('76086428-5', '76.086.428-5', '760864285', 'CL760864285'):
            self.assertEqual(self.env['res.partner']._retrieve_partner(vat=vat), partner)

    def test_chilean_vat_variant_invalid_rut(self):
        """A number with a wrong RUT check digit must not produce a Chilean variant."""
        variants = self.env['res.partner']._get_country_specific_vat_variants('760864286', '')
        self.assertFalse(variants)
