from odoo import Command
from odoo.tests import tagged
from .common import TestL10nEsEdiVerifactuCommon


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestL10nEsEdiVerifactuJsonIgic(TestL10nEsEdiVerifactuCommon):

    def test_igic_operations(self):
        """Regime code and operation type of the sales of a Canary company without IGIC."""
        self.company.sudo().state_id = self.env.ref('base.state_es_gc')
        ChartTemplate = self.env['account.chart.template'].with_company(self.company)
        for tax_name, regime_code, operation in (
            ('igic_ex_0', '02', 'E2'),
            ('igic_re_ex', '01', 'E1'),
            ('igic_cmino', '17', 'E1'),
            ('s_igic_ns', '01', 'N2'),
            ('igic_s_ISP0', '01', 'S2'),
        ):
            with self.subTest(tax=tax_name):
                invoice = self.env['account.move'].create({
                    'move_type': 'out_invoice',
                    'invoice_date': '2024-12-05',
                    'partner_id': self.partner_b.id,
                    'invoice_line_ids': [Command.create({
                        'name': tax_name,
                        'price_unit': 100.0,
                        'tax_ids': [Command.set(ChartTemplate.ref(f'account_tax_template_{tax_name}').ids)],
                    })],
                })
                invoice.action_post()
                with self._mock_last_document(None):
                    document = invoice._l10n_es_edi_verifactu_create_documents()[invoice]
                self.assertFalse(document.errors)
                detail, = document._get_document_dict()['RegistroAlta']['Desglose']['DetalleDesglose']
                self.assertEqual(
                    (detail['Impuesto'], detail['ClaveRegimen'], detail.get('CalificacionOperacion') or detail.get('OperacionExenta')),
                    ('03', regime_code, operation),
                )
