# -*- coding: utf-8 -*-
from datetime import datetime
from unittest.mock import patch

from odoo.tests import tagged
from odoo.tools import zeep
from odoo import fields
from .common import TestEsEdiCommon


@tagged('external_l10n', 'post_install', '-at_install', '-standard', 'external')
class TestEdiWebServices(TestEsEdiCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        # Invoice name are tracked by the web-services so this constant tries to get a new unique invoice name at each
        # execution.
        cls.today = datetime.now()
        cls.time_name = cls.today.strftime('%H%M%S')

        cls.out_invoice = cls.env['account.move'].create({
            'name': f'INV{cls.time_name}',
            'move_type': 'out_invoice',
            'partner_id': cls.partner_a.id,
            'invoice_line_ids': [(0, 0, {
                'product_id': cls.product_a.id,
                'price_unit': 1000.0,
                'quantity': 5,
                'discount': 20.0,
                'tax_ids': [(6, 0, cls._get_tax_by_xml_id('s_iva21b').ids)],
            })],
        })
        cls.out_invoice.action_post()

        cls.in_invoice = cls.env['account.move'].create({
            'name': f'BILL{cls.time_name}',
            'ref': f'REFBILL{cls.time_name}',
            'move_type': 'in_invoice',
            'partner_id': cls.partner_a.id,
            'invoice_date': fields.Date.to_string(cls.today.date()),
            'invoice_line_ids': [(0, 0, {
                'product_id': cls.product_a.id,
                'price_unit': 1000.0,
                'quantity': 5,
                'discount': 20.0,
                'tax_ids': [(6, 0, cls._get_tax_by_xml_id('p_iva10_bc').ids)],
            })],
        })
        cls.in_invoice.action_post()

        cls.moves = cls.out_invoice + cls.in_invoice

    def test_edi_gipuzkoa(self):
        self.env.company.l10n_es_sii_tax_agency = 'gipuzkoa'

        self.moves.action_process_edi_web_services(with_commit=False)
        generated_files = self._process_documents_web_services(self.moves, {'es_sii'})
        self.assertTrue(generated_files)
        self.assertRecordValues(self.out_invoice, [{'edi_state': 'sent'}])
        self.assertRecordValues(self.in_invoice, [{'edi_state': 'sent'}])

    def test_edi_bizkaia(self):
        self.env.company.l10n_es_sii_tax_agency = 'bizkaia'

        self.moves.action_process_edi_web_services(with_commit=False)
        generated_files = self._process_documents_web_services(self.moves, {'es_sii'})
        self.assertTrue(generated_files)
        self.assertRecordValues(self.out_invoice, [{'edi_state': 'sent'}])
        self.assertRecordValues(self.in_invoice, [{'edi_state': 'sent'}])


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestEdiAeatEndpoints(TestEsEdiCommon):

    def _get_sii_binding(self, invoice):
        """ Send the invoice with a mocked zeep client and return the bound port and its overridden options. """
        with patch.object(zeep, 'Client') as client_mock:
            serv = client_mock.return_value.bind.return_value
            serv._binding_options = {}
            self.edi_format._l10n_es_edi_call_web_service_sign(invoice, [])
        return client_mock.return_value.bind.call_args.args[1], serv._binding_options

    def test_sello_certificate_endpoints(self):
        invoice = self._create_invoice_es()
        self.env.company.l10n_es_sii_tax_agency = 'aeat'
        self.assertEqual(
            self._get_sii_binding(invoice),
            ('SuministroFactEmitidas', {'address': 'https://prewww1.aeat.es/wlpl/SSII-FACT/ws/fe/SiiFactFEV1SOAP'}),
            "A personal certificate should keep the standard endpoints",
        )

        with patch.object(self.registry['certificate.certificate'], '_l10n_es_edi_sii_is_sello_certificate', return_value=True):
            self.assertEqual(
                self._get_sii_binding(invoice),
                ('SuministroFactEmitidasSello', {'address': 'https://prewww10.aeat.es/wlpl/SSII-FACT/ws/fe/SiiFactFEV1SOAP'}),
            )

            self.env.company.l10n_es_sii_test_env = False
            self.assertEqual(self._get_sii_binding(invoice), ('SuministroFactEmitidasSello', {}))

            self.env.company.l10n_es_sii_tax_agency = 'navarra'
            self.assertEqual(
                self._get_sii_binding(invoice),
                ('SuministroFactEmitidas', {'address': 'https://siihacienda.navarra.es/SII_PRODUCCION.proxy/SiiMensajesXsdHandlet.ashx'}),
                "Seal certificates only change the AEAT endpoints",
            )
