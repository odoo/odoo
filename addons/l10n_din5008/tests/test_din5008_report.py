from odoo.tests import TransactionCase, tagged


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestDin5008Report(TransactionCase):

    def test_snailmail_layout_of_partner_document(self):
        """ A document of a partner (e.g. a follow-up letter) sent by post is addressed to the partner. """
        partner = self.env['res.partner'].create({
            'name': 'Max Mustermann',
            'street': 'Musterstrasse 1',
            'zip': '12345',
            'city': 'Berlin',
        })
        html = self.env['ir.qweb'].with_context(snailmail_layout=True)._render('l10n_din5008.external_layout_din5008', {
            'o': partner,
            'docs': partner,
            'company': self.env.company,
            'report_type': 'pdf',
        })
        self.assertIn('Musterstrasse 1', html)
