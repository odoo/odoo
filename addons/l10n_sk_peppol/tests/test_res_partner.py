from odoo.tests import TransactionCase, tagged


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestL10nSkPeppolPartner(TransactionCase):

    def test_peppol_endpoint_dic_without_sk(self):
        """ The 0245 endpoint is the DIČ without the 'SK' prefix, even if the DIČ was entered with it. """
        partner = self.env['res.partner'].create({
            'name': "SK partner",
            'country_id': self.env.ref('base.sk').id,
            'vat': 'SK2022749619',
            'l10n_sk_dic': 'SK2022749619',
        })
        self.assertRecordValues(partner, [{'peppol_eas': '0245', 'peppol_endpoint': '2022749619'}])
