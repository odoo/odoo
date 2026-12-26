from odoo import Command
from odoo.tests import tagged
from .common import TestL10nEsEdiVerifactuCommon


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestL10nEsEdiVerifactuJsonIgic(TestL10nEsEdiVerifactuCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company.sudo().state_id = cls.env.ref('base.state_es_gc')

    def _get_tax_details(self, *tax_names):
        """Send an invoice with a line of 100.00 per tax, and return the details of the taxes in the record."""
        ChartTemplate = self.env['account.chart.template'].with_company(self.company)
        invoice = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'invoice_date': '2024-12-05',
            'partner_id': self.partner_b.id,
            'invoice_line_ids': [
                Command.create({
                    'name': tax_name,
                    'price_unit': 100.0,
                    'tax_ids': [Command.set(ChartTemplate.ref(f'account_tax_template_{tax_name}').ids)],
                })
                for tax_name in tax_names
            ],
        })
        invoice.action_post()
        with self._mock_last_document(None):
            document = invoice._l10n_es_edi_verifactu_create_documents()[invoice]
        self.assertFalse(document.errors)
        details = document._get_document_dict()['RegistroAlta']['Desglose']['DetalleDesglose']
        self.assertEqual({detail['Impuesto'] for detail in details}, {'03'})
        return [
            (detail['ClaveRegimen'], detail.get('CalificacionOperacion') or detail.get('OperacionExenta'))
            for detail in details
        ]

    def test_taxed(self):
        self.assertEqual(self._get_tax_details('igic_r_7'), [('01', 'S1')])

    def test_export(self):
        self.assertEqual(self._get_tax_details('igic_ex_0'), [('02', 'E2')])

    def test_exempt(self):
        self.assertEqual(self._get_tax_details('igic_re_ex'), [('01', 'E1')])

    def test_retail_trader(self):
        self.assertEqual(self._get_tax_details('igic_cmino'), [('17', 'E1')])

    def test_not_subject(self):
        self.assertEqual(self._get_tax_details('s_igic_ns'), [('01', 'N2')])

    def test_reverse_charge(self):
        self.assertEqual(self._get_tax_details('igic_s_ISP0'), [('01', 'S2')])
