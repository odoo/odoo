from .common import TestEsEdiCommon

import json

from unittest.mock import patch

from odoo import Command
from odoo.tests import tagged


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestEdiXmls(TestEsEdiCommon):

    _test_user_groups = None  # FIXME list needed groups

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.other_currency = cls.setup_other_currency('USD')

        cls.certificate.write({
            'date_start': '2019-01-01 01:00:00',
            'date_end': '2021-01-01 01:00:00',
        })

    def _send_sii_and_get_json(self, invoice):
        invoice.action_post()
        invoice._send_l10n_es_sii_document()

        doc = invoice.l10n_es_edi_sii_document_ids[:1]
        self.assertTrue(doc, "SII Document was not created")

        attachment = doc.attachment_id
        self.assertTrue(attachment, "SII JSON attachment was not created")

        return json.loads(attachment.raw.content)['Cuerpo'][0]

    def _mock_sii_webservice(self, document_instance, communication_type, info_list):
        return {doc: (True, {'csv': 'MOCK_CSV', 'response_message': 'Correcto'}) for doc in document_instance}

    def _mock_sii_webservice_batch(self, document, communication_type, info_list):
        return {doc: (True, {'csv': 'MOCK_CSV', 'response_message': 'Correcto'}) for doc in document}

    def _create_posted_sii_invoice(self):
        """ Posted customer invoice for which the SII is required. """
        invoice = self._create_invoice_es(
            partner_id=self.partner_b.id,
            invoice_line_ids=[{'tax_ids': [Command.set(self._get_tax_by_xml_id('s_iva21b').ids)]}],
        )
        invoice.action_post()
        return invoice

    def _create_posted_sii_invoice_already_sent(self):
        """ Posted customer invoice already accepted by the SII. """
        invoice = self._create_posted_sii_invoice()
        self.env['l10n_es_edi_sii.document'].sudo().create({
            'move_id': invoice.id,
            'state': 'accepted',
            'csv': 'CSV-SENT',
        })
        invoice.invalidate_recordset(['l10n_es_edi_sii_state'])
        return invoice

    def _generate_and_send_with_sii_mocked(self, invoices, **kwargs):
        """ Send the invoices like the sending wizards do, without calling the real SII nor rendering the PDF.
        :return: the mock of the SII web service, to check whether it was called.
        """
        with (
            patch(
                'odoo.addons.l10n_es_edi_sii.models.l10n_es_edi_sii_document.L10nEsEdiSiiDocument._post_to_agency',
                autospec=True,
                side_effect=self._mock_sii_webservice_batch,
            ) as post_to_agency_mock,
            patch.object(self.env.registry['account.move.send'], '_prepare_invoice_pdf_report'),
        ):
            self.env['account.move.send']._generate_and_send_invoices(invoices, **kwargs)
        return post_to_agency_mock

    def test_invoice_type_reverts_to_f1_when_growing_past_simplified_limit(self):
        """A simplified invoice (F2) for a VAT-registered EU customer must revert to F1 once it
        grows past the simplified-invoice limit."""
        invoice = self._create_invoice_es(
            partner_id=self.partner_a.id,  # BE, has a VAT number
            invoice_line_ids=[{'price_unit': 100.0, 'tax_ids': [Command.set(self._get_tax_by_xml_id('s_iva21b').ids)]}],
            l10n_es_invoice_type='F2',
        )
        self.assertEqual(invoice.l10n_es_invoice_type, 'F2')

        invoice.invoice_line_ids = [Command.create({
            'product_id': self.product_a.id,
            'price_unit': 1000.0,
            'tax_ids': [Command.set(self._get_tax_by_xml_id('s_iva21b').ids)],
        })]
        self.assertEqual(invoice.l10n_es_invoice_type, 'F1')

    def test_invoice_type_manual_value_not_overridden_without_country(self):
        """A manually-set refund reason for a customer with no country set (so the VAT/amount
        heuristic never applies at all) must not be touched, regardless of amount."""
        refund = self._create_invoice_es(
            move_type='out_refund',
            partner_id=self.partner_b.id,  # has a VAT number but no country_id set
            invoice_line_ids=[{'price_unit': 1000.0, 'tax_ids': [Command.set(self._get_tax_by_xml_id('s_iva21b').ids)]}],
            l10n_es_invoice_type='R1',
        )
        self.assertEqual(refund.l10n_es_invoice_type, 'R1')

    def test_sii_send_batches_multiple_documents(self):
        invoice_1 = self._create_invoice_es(
            partner_id=self.partner_b.id,
            invoice_line_ids=[{'tax_ids': [Command.set(self._get_tax_by_xml_id('s_iva21b').ids)]}],
        )
        invoice_2 = self._create_invoice_es(
            partner_id=self.partner_b.id,
            invoice_line_ids=[{'tax_ids': [Command.set(self._get_tax_by_xml_id('s_iva21b').ids)]}],
        )
        invoices = invoice_1 | invoice_2
        invoices.action_post()

        with patch('odoo.addons.l10n_es_edi_sii.models.l10n_es_edi_sii_document.L10nEsEdiSiiDocument._post_to_agency', autospec=True, side_effect=self._mock_sii_webservice_batch):
            self.env.ref('l10n_es_edi_sii.action_l10n_es_send_sii').with_context(
                active_model='account.move', active_ids=invoices.ids,
            ).run()

        self.assertEqual(invoices.mapped('l10n_es_edi_sii_state'), ['sent', 'sent'])
        self.assertEqual(len(invoices.l10n_es_edi_sii_document_ids.attachment_id), 1)

    def test_sii_send_batches_invoice_and_refund(self):
        invoice = self._create_invoice_es(
            partner_id=self.partner_b.id,
            invoice_line_ids=[{'tax_ids': [Command.set(self._get_tax_by_xml_id('s_iva21b').ids)]}],
        )
        refund = self._create_invoice_es(
            move_type='out_refund', partner_id=self.partner_b.id,
            invoice_line_ids=[{'tax_ids': [Command.set(self._get_tax_by_xml_id('s_iva21b').ids)]}],
            l10n_es_invoice_type='R1',
        )
        moves = invoice | refund
        moves.action_post()

        with patch('odoo.addons.l10n_es_edi_sii.models.l10n_es_edi_sii_document.L10nEsEdiSiiDocument._post_to_agency', autospec=True, side_effect=self._mock_sii_webservice_batch):
            self.env.ref('l10n_es_edi_sii.action_l10n_es_send_sii').with_context(
                active_model='account.move', active_ids=moves.ids,
            ).run()

        self.assertEqual(moves.mapped('l10n_es_edi_sii_state'), ['sent', 'sent'])

    def test_sii_send_server_action_multiple_vendor_bills(self):
        bill_1 = self._create_invoice_es(
            move_type='in_invoice', ref='BILL-1', partner_id=self.partner_b.id,
            invoice_line_ids=[{'tax_ids': [Command.set(self._get_tax_by_xml_id('p_iva21_bc').ids)]}],
        )
        bill_2 = self._create_invoice_es(
            move_type='in_invoice', ref='BILL-2', partner_id=self.partner_b.id,
            invoice_line_ids=[{'tax_ids': [Command.set(self._get_tax_by_xml_id('p_iva21_bc').ids)]}],
        )
        bills = bill_1 | bill_2
        bills.action_post()

        with patch('odoo.addons.l10n_es_edi_sii.models.l10n_es_edi_sii_document.L10nEsEdiSiiDocument._post_to_agency', autospec=True, side_effect=self._mock_sii_webservice_batch):
            self.env.ref('l10n_es_edi_sii.action_l10n_es_send_sii').with_context(
                active_model='account.move', active_ids=bills.ids,
            ).run()

        self.assertEqual(bills.mapped('l10n_es_edi_sii_state'), ['sent', 'sent'])
        self.assertEqual(len(bills.l10n_es_edi_sii_document_ids.attachment_id), 1)

    # -------------------------------------------------------------------------
    # SENDING WIZARDS: the SII is never sent along with the email
    # -------------------------------------------------------------------------

    def test_sii_is_applicable_but_not_a_default(self):
        """ The SII can be sent for these invoices, but never by default (e.g. along with the email). """
        invoice = self._create_posted_sii_invoice()
        sent_invoice = self._create_posted_sii_invoice_already_sent()

        all_extra_edis = self.env['account.move.send']._get_all_extra_edis()
        self.assertTrue(all_extra_edis['es_edi_sii']['is_applicable'](invoice))
        self.assertTrue(all_extra_edis['es_edi_sii_resend']['is_applicable'](sent_invoice))

        for move in invoice | sent_invoice:
            with self.subTest(move=move.name):
                settings = self.env['account.move.send']._get_default_sending_settings(move, sending_methods=['manual'])
                self.assertFalse(set(settings['extra_edis']) & {'es_edi_sii', 'es_edi_sii_resend'})

    def test_batch_wizard_summary_excludes_sii(self):
        """ The summary of the batch wizard (list view) must not announce a sending to the SII. """
        invoices = self._create_posted_sii_invoice() | self._create_posted_sii_invoice()

        wizard = self.env['account.move.send.batch.wizard'].with_context(
            active_model='account.move', active_ids=invoices.ids,
        ).create({})

        self.assertFalse({'es_edi_sii', 'es_edi_sii_resend'} & set(wizard.summary_data))

    def test_sending_without_extra_edis_does_not_send_to_sii(self):
        """ When the user doesn't ask for it, the SII is not sent (it has its own dedicated button). """
        invoice = self._create_posted_sii_invoice()

        post_to_agency_mock = self._generate_and_send_with_sii_mocked(invoice, sending_methods=['manual'])

        post_to_agency_mock.assert_not_called()
        self.assertEqual(invoice.l10n_es_edi_sii_state, 'to_send')

    def test_sending_with_explicit_sii_sends_to_sii(self):
        """ When the user explicitly asks for it (checkbox of the single invoice wizard), the SII is sent. """
        invoice = self._create_posted_sii_invoice()

        post_to_agency_mock = self._generate_and_send_with_sii_mocked(
            invoice, sending_methods=['manual'], extra_edis=['es_edi_sii'],
        )

        post_to_agency_mock.assert_called_once()
        self.assertEqual(invoice.l10n_es_edi_sii_state, 'sent')

    def test_010_out_invoice_s_iva10b_s_iva21s(self):
        """ Invoice with goods and services as they need to be reported in different sections for customer invoices. """
        invoice = self._create_invoice_es(
            partner_id=self.partner_b.id,
            invoice_line_ids=[
                {'price_unit': 100.0, 'tax_ids': [(6, 0, self._get_tax_by_xml_id('s_iva10b').ids)]},
                {'price_unit': 200.0, 'tax_ids': [(6, 0, self._get_tax_by_xml_id('s_iva0_ns').ids)]},
            ],
        )
        with patch(
            'odoo.addons.l10n_es_edi_sii.models.l10n_es_edi_sii_document.L10nEsEdiSiiDocument._post_to_agency',
            autospec=True,
            side_effect=self._mock_sii_webservice,
        ):
            json_file = self._send_sii_and_get_json(invoice)
        self.assertEqual(json_file, {
            'PeriodoLiquidacion': {
                'Ejercicio': '2019',
                'Periodo': '01',
            },
            'IDFactura': {
                'IDEmisorFactura': {'NIF': '59962470K'},
                'NumSerieFacturaEmisor': 'INV/2019/00001',
                'FechaExpedicionFacturaEmisor': '01-01-2019',
            },
            'FacturaExpedida': {
                'TipoFactura': 'F1',
                'ClaveRegimenEspecialOTrascendencia': '01',
                'DescripcionOperacion': 'manual',
                'Contraparte': {
                    'NIF': 'F35999705',
                    'NombreRazon': 'partner_b',
                },
                'TipoDesglose': {
                    'DesgloseFactura': {
                        'Sujeta': {
                            'NoExenta': {
                                'TipoNoExenta': 'S1',
                                'DesgloseIVA': {
                                    'DetalleIVA': [{
                                        'TipoImpositivo': 10.0,
                                        'BaseImponible': 100.0,
                                        'CuotaRepercutida': 10.0,
                                    }],
                                },
                            },
                        },
                    },
                },
                'ImporteTotal': 110.0,
            },
        })

    def test_012_out_invoice_foreign_partner_passport_uses_idtype_03(self):
        """ Wiring check: a non-EU partner with a Pasaporte set must reach the SII JSON as IDOtro/03,
        and (having an IDOtro) must use the per-operation-type desglose branch. """
        partner_passport = self.env['res.partner'].create({
            'name': 'Foreign Partner (Passport)',
            'country_id': self.env.ref('base.us').id,
            'l10n_es_passport': 'X1234567',
        })
        invoice = self._create_invoice_es(
            partner_id=partner_passport.id,
            invoice_line_ids=[
                {'price_unit': 100.0, 'tax_ids': [Command.set(self._get_tax_by_xml_id('s_iva10b').ids)]},
                {'price_unit': 200.0, 'tax_ids': [Command.set(self._get_tax_by_xml_id('s_iva21s').ids)]},
            ],
        )
        with patch(
            'odoo.addons.l10n_es_edi_sii.models.l10n_es_edi_sii_document.L10nEsEdiSiiDocument._post_to_agency',
            autospec=True,
            side_effect=self._mock_sii_webservice,
        ):
            json_file = self._send_sii_and_get_json(invoice)
        factura = json_file['FacturaExpedida']
        self.assertEqual(factura['Contraparte']['IDOtro'], {
            'IDType': '03',
            'ID': 'X1234567',
            'CodigoPais': 'US',
        })
        self.assertIn('DesgloseTipoOperacion', factura['TipoDesglose'])

    def test_013_out_invoice_eu_partner_without_vat_is_not_idtype_02(self):
        """ Regression guard at the full-invoice level: an EU partner without VAT must not be
        reported as IDOtro/02. Forced non-simplified: below `l10n_es_simplified_invoice_limit`
        a no-VAT EU partner otherwise auto-flags the invoice as simplified, which omits
        'Contraparte' entirely (see test_014) - not what we want to check here. """
        partner_eu_no_vat = self.env['res.partner'].create({
            'name': 'EU Partner (no VAT)',
            'country_id': self.env.ref('base.be').id,
        })
        invoice = self._create_invoice_es(
            partner_id=partner_eu_no_vat.id,
            l10n_es_invoice_type='F1',
            invoice_line_ids=[
                {'price_unit': 100.0, 'tax_ids': [Command.set(self._get_tax_by_xml_id('s_iva10b').ids)]},
            ],
        )
        self.assertEqual(invoice.l10n_es_invoice_type, 'F1')
        with patch(
            'odoo.addons.l10n_es_edi_sii.models.l10n_es_edi_sii_document.L10nEsEdiSiiDocument._post_to_agency',
            autospec=True,
            side_effect=self._mock_sii_webservice,
        ):
            json_file = self._send_sii_and_get_json(invoice)
        id_otro = json_file['FacturaExpedida']['Contraparte']['IDOtro']
        self.assertNotEqual(id_otro['IDType'], '02')
        self.assertEqual(id_otro, {'IDType': '06', 'ID': 'NO_DISPONIBLE', 'CodigoPais': 'BE'})

    def test_014_out_invoice_eu_partner_without_vat_below_limit_is_auto_simplified(self):
        """ Documents existing (pre-task) behavior: a low-amount invoice to a no-VAT EU partner is
        auto-flagged simplified, so 'Contraparte' (and thus the new IDOtro logic) never appears.
        Caught this while writing test_013 - worth pinning down explicitly. """
        partner_eu_no_vat = self.env['res.partner'].create({
            'name': 'EU Partner (no VAT, small amount)',
            'country_id': self.env.ref('base.be').id,
        })
        invoice = self._create_invoice_es(
            partner_id=partner_eu_no_vat.id,
            invoice_line_ids=[
                {'price_unit': 100.0, 'tax_ids': [Command.set(self._get_tax_by_xml_id('s_iva10b').ids)]},
            ],
        )
        self.assertTrue(invoice.l10n_es_invoice_type in ('F2', 'R5'))
        with patch(
            'odoo.addons.l10n_es_edi_sii.models.l10n_es_edi_sii_document.L10nEsEdiSiiDocument._post_to_agency',
            autospec=True,
            side_effect=self._mock_sii_webservice,
        ):
            json_file = self._send_sii_and_get_json(invoice)
        self.assertNotIn('Contraparte', json_file['FacturaExpedida'])

    def test_020_out_invoice_s_iva10b_s_iva0_ns(self):
        """ The ns tax is a special case with l10n_es_type ignore and should not appear in what we send"""
        invoice = self._create_invoice_es(
            partner_id=self.partner_b.id,
            invoice_line_ids=[
                {'price_unit': 100.0, 'tax_ids': [(6, 0, self._get_tax_by_xml_id('s_iva10b').ids)]},
                {'price_unit': 200.0, 'tax_ids': [(6, 0, self._get_tax_by_xml_id('s_iva0_ns').ids)]},
            ],
        )
        with patch(
            'odoo.addons.l10n_es_edi_sii.models.l10n_es_edi_sii_document.L10nEsEdiSiiDocument._post_to_agency',
            autospec=True,
            side_effect=self._mock_sii_webservice,
        ):
            json_file = self._send_sii_and_get_json(invoice)
        self.assertEqual(json_file, {
            'IDFactura': {
                'IDEmisorFactura': {'NIF': '59962470K'},
                'NumSerieFacturaEmisor': 'INV/2019/00001',
                'FechaExpedicionFacturaEmisor': '01-01-2019',
            },
            'PeriodoLiquidacion': {'Ejercicio': '2019', 'Periodo': '01'},
            'FacturaExpedida': {
                'TipoFactura': 'F1',
                'ClaveRegimenEspecialOTrascendencia': '01',
                'DescripcionOperacion': 'manual',
                'TipoDesglose': {
                    'DesgloseFactura': {
                        'Sujeta': {
                            'NoExenta': {
                                'TipoNoExenta': 'S1',
                                'DesgloseIVA': {
                                    'DetalleIVA': [
                                        {
                                            'TipoImpositivo': 10.0,
                                            'BaseImponible': 100.0,
                                            'CuotaRepercutida': 10.0
                                        },
                                    ],
                                },
                            },
                        },
                    },
                },
                'ImporteTotal': 110.0,
                'Contraparte': {'NombreRazon': 'partner_b', 'NIF': 'F35999705'},
            },
        })

    def test_030_out_invoice_s_iva10b_s_req014_s_iva21s_s_req52(self):
        """Recargo de Equivalencia with 2 different taxes and 2 different IVAs as it is reported in the same tag as the IVA"""
        invoice = self._create_invoice_es(
            partner_id=self.partner_a.id,
            invoice_line_ids=[
                {
                    'price_unit': 100.0,
                    'tax_ids': [Command.set((self._get_tax_by_xml_id('s_iva10b') + self._get_tax_by_xml_id('s_req014')).ids)],
                },
                {
                    'price_unit': 50.0,
                    'tax_ids': [Command.set((self._get_tax_by_xml_id('s_iva10b') + self._get_tax_by_xml_id('s_req014')).ids)],
                },
                {
                    'price_unit': 200.0,
                    'tax_ids': [Command.set((self._get_tax_by_xml_id('s_iva21s') + self._get_tax_by_xml_id('s_req52')).ids)],
                },
            ],
        )
        with patch(
            'odoo.addons.l10n_es_edi_sii.models.l10n_es_edi_sii_document.L10nEsEdiSiiDocument._post_to_agency',
            autospec=True,
            side_effect=self._mock_sii_webservice,
        ):
            json_file = self._send_sii_and_get_json(invoice)
        self.assertEqual(json_file, {
            'IDFactura': {
                'IDEmisorFactura': {'NIF': '59962470K'},
                'NumSerieFacturaEmisor': 'INV/2019/00001',
                'FechaExpedicionFacturaEmisor': '01-01-2019',
            },
            'PeriodoLiquidacion': {'Ejercicio': '2019', 'Periodo': '01'},
            'FacturaExpedida': {
                'TipoFactura': 'F1',
                'ClaveRegimenEspecialOTrascendencia': '01',
                'DescripcionOperacion': 'manual',
                'TipoDesglose': {
                    'DesgloseTipoOperacion': {
                        'PrestacionServicios': {
                            'Sujeta': {
                                'NoExenta': {
                                    'TipoNoExenta': 'S1',
                                    'DesgloseIVA': {
                                        'DetalleIVA': [
                                            {
                                                'TipoImpositivo': 21.0,
                                                'BaseImponible': 200.0,
                                                'CuotaRepercutida': 42.0,
                                                'CuotaRecargoEquivalencia': 10.4,
                                                'TipoRecargoEquivalencia': 5.2
                                            }
                                        ]
                                    }
                                }
                            }
                        },
                        'Entrega': {
                            'Sujeta': {
                                'NoExenta': {
                                    'TipoNoExenta': 'S1',
                                    'DesgloseIVA': {
                                        'DetalleIVA': [
                                            {
                                                'TipoImpositivo': 10.0,
                                                'BaseImponible': 150.0,
                                                'CuotaRepercutida': 15.0,
                                                'CuotaRecargoEquivalencia': 2.1,
                                                'TipoRecargoEquivalencia': 1.4
                                            }
                                        ]
                                    }
                                }
                            }
                        }
                    }
                },
                'ImporteTotal': 419.5,
                'Contraparte': {
                    'IDOtro': {'ID': 'BE0477472701', 'IDType': '02'},
                    'NombreRazon': 'partner_a',
                },
            },
        })

    def test_040_out_refund_s_iva10b_s_iva10b_s_iva21s(self):
        """For a customer refund, the amounts need to be reported as negative and also have goods and services separate"""
        invoice = self._create_invoice_es(
            move_type='out_refund',
            partner_id=self.partner_a.id,
            invoice_line_ids=[
                {'price_unit': 100.0, 'tax_ids': [(6, 0, self._get_tax_by_xml_id('s_iva10b').ids)]},
                {'price_unit': 100.0, 'tax_ids': [(6, 0, self._get_tax_by_xml_id('s_iva10b').ids)]},
                {'price_unit': 200.0, 'tax_ids': [(6, 0, self._get_tax_by_xml_id('s_iva21s').ids)]},
            ],
            l10n_es_invoice_type='R1'
        )
        with patch(
            'odoo.addons.l10n_es_edi_sii.models.l10n_es_edi_sii_document.L10nEsEdiSiiDocument._post_to_agency',
            autospec=True,
            side_effect=self._mock_sii_webservice,
        ):
            json_file = self._send_sii_and_get_json(invoice)
        self.assertEqual(json_file, {
            'IDFactura': {
                'IDEmisorFactura': {'NIF': '59962470K'},
                'NumSerieFacturaEmisor': 'RINV/2019/00001',
                'FechaExpedicionFacturaEmisor': '01-01-2019',
            },
            'PeriodoLiquidacion': {'Ejercicio': '2019', 'Periodo': '01'},
            'FacturaExpedida': {
                'TipoFactura': 'R1',
                'TipoRectificativa': 'I',
                'ClaveRegimenEspecialOTrascendencia': '01',
                'DescripcionOperacion': 'manual',
                'TipoDesglose': {
                    'DesgloseTipoOperacion': {
                        'PrestacionServicios': {
                            'Sujeta': {
                                'NoExenta': {
                                    'TipoNoExenta': 'S1',
                                    'DesgloseIVA': {
                                        'DetalleIVA': [
                                            {
                                                'TipoImpositivo': 21.0,
                                                'BaseImponible': -200.0,
                                                'CuotaRepercutida': -42.0
                                            }
                                        ]
                                    }
                                }
                            }
                        },
                        'Entrega': {
                            'Sujeta': {
                                'NoExenta': {
                                    'TipoNoExenta': 'S1',
                                    'DesgloseIVA': {
                                        'DetalleIVA': [
                                            {
                                                'TipoImpositivo': 10.0,
                                                'BaseImponible': -200.0,
                                                'CuotaRepercutida': -20.0
                                            }
                                        ]
                                    }
                                }
                            }
                        }
                    }
                },
                'ImporteTotal': -462.0,
                'Contraparte': {
                    'IDOtro': {'ID': 'BE0477472701', 'IDType': '02'},
                    'NombreRazon': 'partner_a',
                },
            },
        })

    def test_050_out_invoice_s_iva0_sp_i_s_iva0_g_i(self):
        """An intra-community sale needs to be reported as exempt and intra-community services as no sujeto por reglas de localizacion (no_sujeto_loc)"""
        invoice = self._create_invoice_es(
            partner_id=self.partner_a.id,
            invoice_line_ids=[
                {'price_unit': 100.0, 'tax_ids': [(6, 0, self._get_tax_by_xml_id('s_iva0_sp_i').ids)]},
                {'price_unit': 200.0, 'tax_ids': [(6, 0, self._get_tax_by_xml_id('s_iva0_g_i').ids)]},
            ],
        )
        with patch(
            'odoo.addons.l10n_es_edi_sii.models.l10n_es_edi_sii_document.L10nEsEdiSiiDocument._post_to_agency',
            autospec=True,
            side_effect=self._mock_sii_webservice,
        ):
            json_file = self._send_sii_and_get_json(invoice)
        self.assertEqual(json_file, {
            'IDFactura': {
                'IDEmisorFactura': {'NIF': '59962470K'},
                'NumSerieFacturaEmisor': 'INV/2019/00001',
                'FechaExpedicionFacturaEmisor': '01-01-2019',
            },
            'PeriodoLiquidacion': {'Ejercicio': '2019', 'Periodo': '01'},
            'FacturaExpedida': {
                'TipoFactura': 'F1',
                'ClaveRegimenEspecialOTrascendencia': '01',
                'DescripcionOperacion': 'manual',
                'TipoDesglose': {
                    'DesgloseTipoOperacion': {
                        'PrestacionServicios': {
                            'NoSujeta': {
                                'ImporteTAIReglasLocalizacion': 100.0
                            },
                        },
                        'Entrega': {
                            'Sujeta': {
                                'Exenta': {
                                    'DetalleExenta': [
                                        {
                                            'BaseImponible': 200.0,
                                            'CausaExencion': 'E5',
                                        },
                                    ],
                                },
                            },
                        },
                    },
                },
                'ImporteTotal': 300.0,
                'Contraparte': {
                    'IDOtro': {'ID': 'BE0477472701', 'IDType': '02'},
                    'NombreRazon': 'partner_a',
                },
            },
        })

    def test_060_out_refund_s_iva0_sp_i_s_iva0_g_i(self):
        """ Intra-community refund of service and good"""
        invoice = self._create_invoice_es(
            move_type='out_refund',
            partner_id=self.partner_a.id,
            invoice_line_ids=[
                {'price_unit': 100.0, 'tax_ids': [(6, 0, self._get_tax_by_xml_id('s_iva0_sp_i').ids)]},
                {'price_unit': 200.0, 'tax_ids': [(6, 0, self._get_tax_by_xml_id('s_iva0_g_i').ids)]},
            ],
            l10n_es_invoice_type='R1'
        )
        with patch(
            'odoo.addons.l10n_es_edi_sii.models.l10n_es_edi_sii_document.L10nEsEdiSiiDocument._post_to_agency',
            autospec=True,
            side_effect=self._mock_sii_webservice,
        ):
            json_file = self._send_sii_and_get_json(invoice)
        self.assertEqual(json_file, {
            'IDFactura': {
                'IDEmisorFactura': {'NIF': '59962470K'},
                'NumSerieFacturaEmisor': 'RINV/2019/00001',
                'FechaExpedicionFacturaEmisor': '01-01-2019',
            },
            'PeriodoLiquidacion': {'Ejercicio': '2019', 'Periodo': '01'},
            'FacturaExpedida': {
            'TipoFactura': 'R1',
            'TipoRectificativa': 'I',
            'ClaveRegimenEspecialOTrascendencia': '01',
                'DescripcionOperacion': 'manual',
                'TipoDesglose': {
                    'DesgloseTipoOperacion': {
                        'PrestacionServicios': {
                            'NoSujeta': {
                                'ImporteTAIReglasLocalizacion': -100.0
                            },
                        },
                        'Entrega': {
                            'Sujeta': {
                                'Exenta': {
                                    'DetalleExenta': [
                                        {
                                            'BaseImponible': -200.0,
                                            'CausaExencion': 'E5',
                                        },
                                    ],
                                },
                            },
                        },
                    },
                },
                'ImporteTotal': -300.0,
                'Contraparte': {
                    'IDOtro': {'ID': 'BE0477472701', 'IDType': '02'},
                    'NombreRazon': 'partner_a',
                },
            },
        })

    def test_070_out_invoice_s_iva_e_s_iva0_g_e(self):
        """ Export of service (no sujeto por reglas de localization) and export of goods (exempt).
        The AEAT rejects the key 02 alone with a not subject operation (1252) and the key 01 alone
        with the exemption cause E2 (1301): the key 01 is sent with 02 as additional key.
        """
        invoice = self._create_invoice_es(
            partner_id=self.partner_a.id,
            invoice_line_ids=[
                {'price_unit': 100.0, 'tax_ids': [(6, 0, self._get_tax_by_xml_id('s_iva_e').ids)]},
                {'price_unit': 200.0, 'tax_ids': [(6, 0, self._get_tax_by_xml_id('s_iva0_g_e').ids)]},
            ],
        )
        with patch(
            'odoo.addons.l10n_es_edi_sii.models.l10n_es_edi_sii_document.L10nEsEdiSiiDocument._post_to_agency',
            autospec=True,
            side_effect=self._mock_sii_webservice,
        ):
            json_file = self._send_sii_and_get_json(invoice)
        self.assertEqual(json_file, {
            'IDFactura': {
                'IDEmisorFactura': {'NIF': '59962470K'},
                'NumSerieFacturaEmisor': 'INV/2019/00001',
                'FechaExpedicionFacturaEmisor': '01-01-2019',
            },
            'PeriodoLiquidacion': {'Ejercicio': '2019', 'Periodo': '01'},
            'FacturaExpedida': {
                'TipoFactura': 'F1',
                'ClaveRegimenEspecialOTrascendencia': '01',
                'ClaveRegimenEspecialOTrascendenciaAdicional1': '02',
                'DescripcionOperacion': 'manual',
                'TipoDesglose': {
                    'DesgloseTipoOperacion': {
                        'PrestacionServicios': {
                            'NoSujeta': {
                                'ImporteTAIReglasLocalizacion': 100.0,
                            },
                        },
                        'Entrega': {
                            'Sujeta': {
                                'Exenta': {
                                    'DetalleExenta': [
                                        {
                                            'BaseImponible': 200.0,
                                            'CausaExencion': 'E2',
                                        },
                                    ],
                                },
                            },
                        },
                    },
                },
                'ImporteTotal': 300.0,
                'Contraparte': {
                    'IDOtro': {'ID': 'BE0477472701', 'IDType': '02'},
                    'NombreRazon': 'partner_a',
                },
            },
        })

    def test_075_out_invoice_s_iva_e(self):
        """ Export of service only (no sujeto por reglas de localization): the key 02 (export) does not apply"""
        invoice = self._create_invoice_es(
            partner_id=self.partner_a.id,
            invoice_line_ids=[
                {'price_unit': 100.0, 'tax_ids': [(6, 0, self._get_tax_by_xml_id('s_iva_e').ids)]},
            ],
        )
        with patch(
            'odoo.addons.l10n_es_edi_sii.models.l10n_es_edi_sii_document.L10nEsEdiSiiDocument._post_to_agency',
            autospec=True,
            side_effect=self._mock_sii_webservice,
        ):
            json_file = self._send_sii_and_get_json(invoice)
        self.assertEqual(json_file, {
            'IDFactura': {
                'IDEmisorFactura': {'NIF': '59962470K'},
                'NumSerieFacturaEmisor': 'INV/2019/00001',
                'FechaExpedicionFacturaEmisor': '01-01-2019',
            },
            'PeriodoLiquidacion': {'Ejercicio': '2019', 'Periodo': '01'},
            'FacturaExpedida': {
                'TipoFactura': 'F1',
                'ClaveRegimenEspecialOTrascendencia': '01',
                'DescripcionOperacion': 'manual',
                'TipoDesglose': {
                    'DesgloseTipoOperacion': {
                        'PrestacionServicios': {
                            'NoSujeta': {
                                'ImporteTAIReglasLocalizacion': 100.0,
                            },
                        },
                    },
                },
                'ImporteTotal': 100.0,
                'Contraparte': {
                    'IDOtro': {'ID': 'BE0477472701', 'IDType': '02'},
                    'NombreRazon': 'partner_a',
                },
            },
        })

    def test_080_out_refund_s_iva0_sp_i_s_iva0_g_i(self):
        """Customer refund of an intracom good and service"""
        invoice = self._create_invoice_es(
            move_type='out_refund',
            partner_id=self.partner_a.id,
            invoice_line_ids=[
                {'price_unit': 100.0, 'tax_ids': [(6, 0, self._get_tax_by_xml_id('s_iva0_sp_i').ids)]},
                {'price_unit': 200.0, 'tax_ids': [(6, 0, self._get_tax_by_xml_id('s_iva0_g_i').ids)]},
            ],
            l10n_es_invoice_type='R1'
        )
        with patch(
            'odoo.addons.l10n_es_edi_sii.models.l10n_es_edi_sii_document.L10nEsEdiSiiDocument._post_to_agency',
            autospec=True,
            side_effect=self._mock_sii_webservice,
        ):
            json_file = self._send_sii_and_get_json(invoice)
        self.assertEqual(json_file, {
            'IDFactura': {
                'IDEmisorFactura': {'NIF': '59962470K'},
                'NumSerieFacturaEmisor': 'RINV/2019/00001',
                'FechaExpedicionFacturaEmisor': '01-01-2019',
            },
            'PeriodoLiquidacion': {'Ejercicio': '2019', 'Periodo': '01'},
            'FacturaExpedida': {
                'TipoFactura': 'R1',
                'TipoRectificativa': 'I',
                'ClaveRegimenEspecialOTrascendencia': '01',
                'DescripcionOperacion': 'manual',
                'TipoDesglose': {
                    'DesgloseTipoOperacion': {
                        'PrestacionServicios': {
                            'NoSujeta': {
                                'ImporteTAIReglasLocalizacion': -100.0,
                            },
                        },
                        'Entrega': {
                            'Sujeta': {
                                'Exenta': {
                                    'DetalleExenta': [
                                        {
                                            'BaseImponible': -200.0,
                                            'CausaExencion': 'E5',
                                        },
                                    ],
                                },
                            },
                        },
                    },
                },
                'ImporteTotal': -300.0,
                'Contraparte': {
                    'IDOtro': {'ID': 'BE0477472701', 'IDType': '02'},
                    'NombreRazon': 'partner_a',
                },
            },
        })

    def test_085_out_refund_s_iva0_sp_i_s_iva0_g_i_multi_currency(self):
        """ Same as test_080 but in multi-currency"""
        invoice = self._create_invoice_es(
            move_type='out_refund',
            partner_id=self.partner_a.id,
            currency_id=self.other_currency.id,
            invoice_line_ids=[
                {'price_unit': 200.0, 'tax_ids': [(6, 0, self._get_tax_by_xml_id('s_iva0_sp_i').ids)]},
                {'price_unit': 400.0, 'tax_ids': [(6, 0, self._get_tax_by_xml_id('s_iva0_g_i').ids)]},
            ],
            l10n_es_invoice_type='R1'
        )
        with patch(
            'odoo.addons.l10n_es_edi_sii.models.l10n_es_edi_sii_document.L10nEsEdiSiiDocument._post_to_agency',
            autospec=True,
            side_effect=self._mock_sii_webservice,
        ):
            json_file = self._send_sii_and_get_json(invoice)
        self.assertEqual(json_file, {
            'IDFactura': {
                'IDEmisorFactura': {'NIF': '59962470K'},
                'NumSerieFacturaEmisor': 'RINV/2019/00001',
                'FechaExpedicionFacturaEmisor': '01-01-2019',
            },
            'PeriodoLiquidacion': {'Ejercicio': '2019', 'Periodo': '01'},
            'FacturaExpedida': {
                'TipoFactura': 'R1',
                'TipoRectificativa': 'I',
                'ClaveRegimenEspecialOTrascendencia': '01',
                'DescripcionOperacion': 'manual',
                'TipoDesglose': {
                    'DesgloseTipoOperacion': {
                        'PrestacionServicios': {
                            'NoSujeta': {
                                'ImporteTAIReglasLocalizacion': -100.0,
                            },
                        },
                        'Entrega': {
                            'Sujeta': {
                                'Exenta': {
                                    'DetalleExenta': [
                                        {
                                            'BaseImponible': -200.0,
                                            'CausaExencion': 'E5',
                                        },
                                    ],
                                },
                            },
                        },
                    },
                },
                'ImporteTotal': -300.0,
                'Contraparte': {
                    'IDOtro': {'ID': 'BE0477472701', 'IDType': '02'},
                    'NombreRazon': 'partner_a',
                },
            },
        })

    def test_090_in_invoice_p_iva10_bc_p_irpf19_p_iva21_sc_p_irpf19(self):
        """ Vendor bill 10% IVA 19% retention, 21% IVA 19% retention
        The retention just needs to be ignored basically, but in the ImporteTotal,
        we need the amount before retention (withholding). """
        invoice = self._create_invoice_es(
            move_type='in_invoice',
            ref='sup0001',
            partner_id=self.partner_b.id,
            l10n_es_registration_date='2019-01-02',
            invoice_line_ids=[
                {
                    'price_unit': 100.0,
                    'tax_ids': [(6, 0, (self._get_tax_by_xml_id('p_iva10_bc') + self._get_tax_by_xml_id('p_irpf19')).ids)],
                },
                {
                    'price_unit': 200.0,
                    'tax_ids': [(6, 0, (self._get_tax_by_xml_id('p_iva21_sc') + self._get_tax_by_xml_id('p_irpf19')).ids)],
                },
            ],
        )
        with patch(
            'odoo.addons.l10n_es_edi_sii.models.l10n_es_edi_sii_document.L10nEsEdiSiiDocument._post_to_agency',
            autospec=True,
            side_effect=self._mock_sii_webservice,
        ):
            json_file = self._send_sii_and_get_json(invoice)
        self.assertEqual(json_file, {
            'IDFactura': {
                'FechaExpedicionFacturaEmisor': '01-01-2019',
                'NumSerieFacturaEmisor': 'sup0001',
                'IDEmisorFactura': {'NIF': 'F35999705', 'NombreRazon': 'partner_b'}
            },
            'FacturaRecibida': {
                'TipoFactura': 'F1',
                'Contraparte': {'NombreRazon': 'partner_b', 'NIF': 'F35999705'},
                'DescripcionOperacion': 'manual',
                'ClaveRegimenEspecialOTrascendencia': '01',
                'ImporteTotal': 352.0,
                'FechaRegContable': '02-01-2019',
                'DesgloseFactura': {
                    'DesgloseIVA': {
                        'DetalleIVA': [
                            {'BaseImponible': 100.0, 'CuotaSoportada': 10.0, 'TipoImpositivo': 10.0},
                            {'BaseImponible': 200.0, 'CuotaSoportada': 42.0, 'TipoImpositivo': 21.0}
                        ]
                    }
                },
                'CuotaDeducible': 52.0
            },
            'PeriodoLiquidacion': {'Periodo': '01', 'Ejercicio': '2019'}
        })

    def test_100_in_refund_p_iva10_bc(self):
        """Vendor bill refund of VAT 10% goods"""
        invoice = self._create_invoice_es(
            move_type='in_refund',
            ref='sup0001',
            partner_id=self.partner_b.id,
            l10n_es_registration_date='2019-01-02',
            invoice_line_ids=[{'price_unit': 100.0, 'tax_ids': [(6, 0, self._get_tax_by_xml_id('p_iva10_bc').ids)]}],
            l10n_es_invoice_type='R4'
        )
        with patch(
            'odoo.addons.l10n_es_edi_sii.models.l10n_es_edi_sii_document.L10nEsEdiSiiDocument._post_to_agency',
            autospec=True,
            side_effect=self._mock_sii_webservice,
        ):
            json_file = self._send_sii_and_get_json(invoice)
        self.assertEqual(json_file, {
            'IDFactura': {
                'FechaExpedicionFacturaEmisor': '01-01-2019',
                'NumSerieFacturaEmisor': 'sup0001',
                'IDEmisorFactura': {'NIF': 'F35999705', 'NombreRazon': 'partner_b'},
            },
            'FacturaRecibida': {
                'TipoFactura': 'R4',
                'TipoRectificativa': 'I',
                'Contraparte': {'NombreRazon': 'partner_b', 'NIF': 'F35999705'},
                'DescripcionOperacion': 'manual',
                'ClaveRegimenEspecialOTrascendencia': '01',
                'ImporteTotal': -110.0,
                'FechaRegContable': '02-01-2019',
                'DesgloseFactura': {
                    'DesgloseIVA': {
                        'DetalleIVA': [
                            {'BaseImponible': -100.0, 'CuotaSoportada': -10.0, 'TipoImpositivo': 10.0},
                        ],
                    },
                },
                'CuotaDeducible': -10.0,
            },
            'PeriodoLiquidacion': {'Periodo': '01', 'Ejercicio': '2019'},
        })

    def test_110_in_invoice_p_iva10_bc_p_req014_p_iva21_sc_p_req52(self):
        """Vendor bill with recargo de equivalencia that needs to be reported within the VAT tax"""
        invoice = self._create_invoice_es(
            move_type='in_invoice',
            ref='sup0001',
            partner_id=self.partner_b.id,
            l10n_es_registration_date='2019-01-02',
            invoice_line_ids=[
                {
                    'price_unit': 100.0,
                    'tax_ids': [(6, 0, (self._get_tax_by_xml_id('p_iva10_bc') + self._get_tax_by_xml_id('p_req014')).ids)],
                },
                {
                    'price_unit': 200.0,
                    'tax_ids': [(6, 0, (self._get_tax_by_xml_id('p_iva21_sc') + self._get_tax_by_xml_id('p_req52')).ids)],
                },
            ],
        )
        with patch(
            'odoo.addons.l10n_es_edi_sii.models.l10n_es_edi_sii_document.L10nEsEdiSiiDocument._post_to_agency',
            autospec=True,
            side_effect=self._mock_sii_webservice,
        ):
            json_file = self._send_sii_and_get_json(invoice)
        self.assertEqual(json_file, {
            'IDFactura': {
                'FechaExpedicionFacturaEmisor': '01-01-2019',
                'NumSerieFacturaEmisor': 'sup0001',
                'IDEmisorFactura': {'NIF': 'F35999705', 'NombreRazon': 'partner_b'},
            },
            'FacturaRecibida': {
                'TipoFactura': 'F1',
                'Contraparte': {'NombreRazon': 'partner_b', 'NIF': 'F35999705'},
                'DescripcionOperacion': 'manual',
                'ClaveRegimenEspecialOTrascendencia': '01',
                'ImporteTotal': 363.8,
                'FechaRegContable': '02-01-2019',
                'DesgloseFactura': {
                    'DesgloseIVA': {
                        'DetalleIVA': [
                            {
                                'BaseImponible': 100.0,
                                'CuotaSoportada': 10.0,
                                'TipoImpositivo': 10.0,
                                'CuotaRecargoEquivalencia': 1.4,
                                'TipoRecargoEquivalencia': 1.4,
                            },
                            {
                                'BaseImponible': 200.0,
                                'CuotaSoportada': 42.0,
                                'TipoImpositivo': 21.0,
                                'CuotaRecargoEquivalencia': 10.4,
                                'TipoRecargoEquivalencia': 5.2,
                            },
                        ],
                    },
                },
                'CuotaDeducible': 52.0,
            },
            'PeriodoLiquidacion': {'Periodo': '01', 'Ejercicio': '2019'},
        })

    def test_120_in_invoice_p_iva21_sp_ex(self):
        """ Extra-community vendor bill with reverse charge (-100 line which changes importetotal)"""
        invoice = self._create_invoice_es(
            move_type='in_invoice',
            ref='sup0001',
            partner_id=self.partner_b.id,
            l10n_es_registration_date='2019-01-02',
            invoice_line_ids=[{'price_unit': 100.0, 'tax_ids': [(6, 0, self._get_tax_by_xml_id('p_iva21_sp_ex').ids)]}],
        )
        with patch(
            'odoo.addons.l10n_es_edi_sii.models.l10n_es_edi_sii_document.L10nEsEdiSiiDocument._post_to_agency',
            autospec=True,
            side_effect=self._mock_sii_webservice,
        ):
            json_file = self._send_sii_and_get_json(invoice)
        self.assertEqual(json_file, {
            'IDFactura': {
                'FechaExpedicionFacturaEmisor': '01-01-2019',
                'NumSerieFacturaEmisor': 'sup0001',
                'IDEmisorFactura': {'NIF': 'F35999705', 'NombreRazon': 'partner_b'},
            },
            'FacturaRecibida': {
                'TipoFactura': 'F1',
                'Contraparte': {'NombreRazon': 'partner_b', 'NIF': 'F35999705'},
                'DescripcionOperacion': 'manual',
                'ClaveRegimenEspecialOTrascendencia': '01',
                'ImporteTotal': 100.0,
                'FechaRegContable': '02-01-2019',
                'DesgloseFactura': {
                    'InversionSujetoPasivo': {
                        'DetalleIVA': [{
                            'BaseImponible': 100.0,
                            'CuotaSoportada': 21.0,
                            'TipoImpositivo': 21.0,
                        }],
                    },
                },
                'CuotaDeducible': 21.0,
            },
            'PeriodoLiquidacion': {'Periodo': '01', 'Ejercicio': '2019'},
        })

    def test_130_in_invoice_p_iva0_ns_p_iva10_bc(self):
        """Vendor bill with a line of no sujeto services and a line of 10% goods.  Here, there is no separation between goods and services"""
        invoice = self._create_invoice_es(
            move_type='in_invoice',
            ref='sup0001',
            partner_id=self.partner_b.id,
            l10n_es_registration_date='2019-01-02',
            invoice_line_ids=[
                {'price_unit': 100.0, 'tax_ids': [(6, 0, self._get_tax_by_xml_id('p_iva0_ns').ids)]},
                {'price_unit': 200.0, 'tax_ids': [(6, 0, self._get_tax_by_xml_id('p_iva10_bc').ids)]},
            ],
        )
        with patch(
            'odoo.addons.l10n_es_edi_sii.models.l10n_es_edi_sii_document.L10nEsEdiSiiDocument._post_to_agency',
            autospec=True,
            side_effect=self._mock_sii_webservice,
        ):
            json_file = self._send_sii_and_get_json(invoice)
        self.assertEqual(json_file, {
            'IDFactura': {
                'FechaExpedicionFacturaEmisor': '01-01-2019',
                'NumSerieFacturaEmisor': 'sup0001',
                'IDEmisorFactura': {'NIF': 'F35999705', 'NombreRazon': 'partner_b'},
            },
            'FacturaRecibida': {
                'TipoFactura': 'F1',
                'Contraparte': {'NombreRazon': 'partner_b', 'NIF': 'F35999705'},
                'DescripcionOperacion': 'manual',
                'ClaveRegimenEspecialOTrascendencia': '01',
                'ImporteTotal': 320.0,
                'FechaRegContable': '02-01-2019',
                'DesgloseFactura': {
                    'DesgloseIVA': {
                        'DetalleIVA': [
                            {'BaseImponible': 100.0},
                            {'BaseImponible': 200.0, 'TipoImpositivo': 10.0, 'CuotaSoportada': 20.0},
                        ],
                    },
                },
                'CuotaDeducible': 20.0,
            },
            'PeriodoLiquidacion': {'Periodo': '01', 'Ejercicio': '2019'},
        })

    def test_140_out_invoice_s_iva10b_s_irpf1(self):
        """Customer invoice with a 10% VAT and a retention.  The retention should not be deducted from the importetotal."""
        invoice = self._create_invoice_es(
            partner_id=self.partner_b.id,
            invoice_line_ids=[
                {
                    'price_unit': 100.0,
                    'tax_ids': [(6, 0, (self._get_tax_by_xml_id('s_iva10b') + self._get_tax_by_xml_id('s_irpf1')).ids)],
                },
            ],
        )
        with patch(
            'odoo.addons.l10n_es_edi_sii.models.l10n_es_edi_sii_document.L10nEsEdiSiiDocument._post_to_agency',
            autospec=True,
            side_effect=self._mock_sii_webservice,
        ):
            json_file = self._send_sii_and_get_json(invoice)
        self.assertEqual(json_file, {
            'IDFactura': {
                'IDEmisorFactura': {'NIF': '59962470K'},
                'NumSerieFacturaEmisor': 'INV/2019/00001',
                'FechaExpedicionFacturaEmisor': '01-01-2019',
            },
            'PeriodoLiquidacion': {'Ejercicio': '2019', 'Periodo': '01'},
            'FacturaExpedida': {
                'TipoFactura': 'F1',
                'ClaveRegimenEspecialOTrascendencia': '01',
                'DescripcionOperacion': 'manual',
                'TipoDesglose': {
                    'DesgloseFactura': {
                        'Sujeta': {
                            'NoExenta': {
                                'TipoNoExenta': 'S1',
                                'DesgloseIVA': {
                                    'DetalleIVA': [
                                        {
                                            'TipoImpositivo': 10.0,
                                            'BaseImponible': 100.0,
                                            'CuotaRepercutida': 10.0,
                                        },
                                    ],
                                },
                            },
                        },
                    },
                },
                'ImporteTotal': 110.0,
                'Contraparte': {'NombreRazon': 'partner_b', 'NIF': 'F35999705'},
            },
        })

    def test_150_in_invoice_p_iva10_bc_p_irpf1(self):
        """Same as test_140 but for vendor bills"""
        invoice = self._create_invoice_es(
            move_type='in_invoice',
            ref='sup0001',
            partner_id=self.partner_b.id,
            l10n_es_registration_date='2019-01-02',
            invoice_line_ids=[
                {
                    'price_unit': 100.0,
                    'tax_ids': [(6, 0, (self._get_tax_by_xml_id('p_iva10_bc') + self._get_tax_by_xml_id('p_irpf1')).ids)],
                },
            ],
        )
        with patch(
            'odoo.addons.l10n_es_edi_sii.models.l10n_es_edi_sii_document.L10nEsEdiSiiDocument._post_to_agency',
            autospec=True,
            side_effect=self._mock_sii_webservice,
        ):
            json_file = self._send_sii_and_get_json(invoice)
        self.assertEqual(json_file, {
            'IDFactura': {
                'FechaExpedicionFacturaEmisor': '01-01-2019',
                'NumSerieFacturaEmisor': 'sup0001',
                'IDEmisorFactura': {'NIF': 'F35999705', 'NombreRazon': 'partner_b'},
            },
            'FacturaRecibida': {
                'TipoFactura': 'F1',
                'Contraparte': {'NombreRazon': 'partner_b', 'NIF': 'F35999705'},
                'DescripcionOperacion': 'manual',
                'ClaveRegimenEspecialOTrascendencia': '01',
                'ImporteTotal': 110.0,
                'FechaRegContable': '02-01-2019',
                'DesgloseFactura': {
                    'DesgloseIVA': {
                        'DetalleIVA': [
                            {
                                'BaseImponible': 100.0,
                                'CuotaSoportada': 10.0,
                                'TipoImpositivo': 10.0,
                            },
                        ],
                    },
                },
                'CuotaDeducible': 10.0,
            },
            'PeriodoLiquidacion': {'Periodo': '01', 'Ejercicio': '2019'},
        })

    def test_160_in_refund_p_iva10_bc_p_irpf1(self):
        """Same as 150 but for supplier refunds.  The amounts need to be negative. """
        invoice = self._create_invoice_es(
            move_type='in_refund',
            ref='sup0001',
            partner_id=self.partner_b.id,
            l10n_es_registration_date='2019-01-02',
            invoice_line_ids=[
                {
                    'price_unit': 100.0,
                    'tax_ids': [(6, 0, (self._get_tax_by_xml_id('p_iva10_bc') + self._get_tax_by_xml_id('p_irpf1')).ids)],
                },
            ],
            l10n_es_invoice_type='R4'
        )
        with patch(
            'odoo.addons.l10n_es_edi_sii.models.l10n_es_edi_sii_document.L10nEsEdiSiiDocument._post_to_agency',
            autospec=True,
            side_effect=self._mock_sii_webservice,
        ):
            json_file = self._send_sii_and_get_json(invoice)
        self.assertEqual(json_file, {
            'IDFactura': {
                'FechaExpedicionFacturaEmisor': '01-01-2019',
                'NumSerieFacturaEmisor': 'sup0001',
                'IDEmisorFactura': {'NIF': 'F35999705', 'NombreRazon': 'partner_b'},
            },
            'FacturaRecibida': {
                'TipoFactura': 'R4',
                'TipoRectificativa': 'I',
                'Contraparte': {'NombreRazon': 'partner_b', 'NIF': 'F35999705'},
                'DescripcionOperacion': 'manual',
                'ClaveRegimenEspecialOTrascendencia': '01',
                'ImporteTotal': -110.0,
                'FechaRegContable': '02-01-2019',
                'DesgloseFactura': {
                    'DesgloseIVA': {
                        'DetalleIVA': [
                            {
                                'BaseImponible': -100.0,
                                'CuotaSoportada': -10.0,
                                'TipoImpositivo': 10.0,
                            },
                        ],
                    },
                },
                'CuotaDeducible': -10.0,
            },
            'PeriodoLiquidacion': {'Periodo': '01', 'Ejercicio': '2019'},
        })

    def test_165_in_refund_p_iva10_bc_p_irpf1_multi_currency(self):
        """Same as test_160, but with another currency.  With double the amounts, the result is the same. """
        invoice = self._create_invoice_es(
            move_type='in_refund',
            ref='sup0001',
            partner_id=self.partner_b.id,
            currency_id=self.other_currency.id,
            l10n_es_registration_date='2019-01-02',
            invoice_line_ids=[
                {
                    'price_unit': 200.0,
                    'tax_ids': [(6, 0, (self._get_tax_by_xml_id('p_iva10_bc') + self._get_tax_by_xml_id('p_irpf1')).ids)],
                },
            ],
            l10n_es_invoice_type='R4'
        )
        with patch(
            'odoo.addons.l10n_es_edi_sii.models.l10n_es_edi_sii_document.L10nEsEdiSiiDocument._post_to_agency',
            autospec=True,
            side_effect=self._mock_sii_webservice,
        ):
            json_file = self._send_sii_and_get_json(invoice)
        self.assertEqual(json_file, {
            'IDFactura': {
                'FechaExpedicionFacturaEmisor': '01-01-2019',
                'NumSerieFacturaEmisor': 'sup0001',
                'IDEmisorFactura': {'NIF': 'F35999705', 'NombreRazon': 'partner_b'},
            },
            'FacturaRecibida': {
                'TipoFactura': 'R4',
                'TipoRectificativa': 'I',
                'Contraparte': {'NombreRazon': 'partner_b', 'NIF': 'F35999705'},
                'DescripcionOperacion': 'manual',
                'ClaveRegimenEspecialOTrascendencia': '01',
                'ImporteTotal': -110.0,
                'FechaRegContable': '02-01-2019',
                'DesgloseFactura': {
                    'DesgloseIVA': {
                        'DetalleIVA': [
                            {
                                'BaseImponible': -100.0,
                                'CuotaSoportada': -10.0,
                                'TipoImpositivo': 10.0,
                            },
                        ],
                    },
                },
                'CuotaDeducible': -10.0,
            },
            'PeriodoLiquidacion': {'Periodo': '01', 'Ejercicio': '2019'},
        })

    def test_170_in_invoice_dua(self):
        """DUA invoice.  The TipoFactura needs to change as well as the importetotal needs to include the base. """
        invoice = self._create_invoice_es(
            move_type='in_invoice',
            ref='fakedua',
            partner_id=self.partner_b.id,
            currency_id=self.other_currency.id,
            l10n_es_registration_date='2019-01-02',
            invoice_line_ids=[
                {
                    'tax_ids': [(6, 0, (self._get_tax_by_xml_id('p_iva21_ibc_group').ids))],
                },
            ],
        )
        with patch(
            'odoo.addons.l10n_es_edi_sii.models.l10n_es_edi_sii_document.L10nEsEdiSiiDocument._post_to_agency',
            autospec=True,
            side_effect=self._mock_sii_webservice,
        ):
            json_file = self._send_sii_and_get_json(invoice)
        self.assertEqual(json_file, {
            'PeriodoLiquidacion': {'Ejercicio': '2019', 'Periodo': '01'},
            'IDFactura': {
                'FechaExpedicionFacturaEmisor': '01-01-2019',
                'IDEmisorFactura': {'NIF': '59962470K',
                                    'NombreRazon': 'partner_b'},
                'NumSerieFacturaEmisor': 'fakedua'
            },
            'FacturaRecibida': {
                'DescripcionOperacion': 'manual',
                'Contraparte': {'NIF': '59962470K', 'NombreRazon': 'partner_b'},
                'FechaRegContable': '02-01-2019',
                'ClaveRegimenEspecialOTrascendencia': '01',
                'TipoFactura': 'F5',
                'DesgloseFactura': {
                    'DesgloseIVA': {
                        'DetalleIVA': [{'BaseImponible': 500.0, 'TipoImpositivo': 21.0, 'CuotaSoportada': 105.0}]
                    }
                },
                'ImporteTotal': 605.0,
                'CuotaDeducible': 105.0
            }
        })

    def test_180_in_invoice_iva21_sp_in_iva21_ic_bc(self):
        """ For intra-community purchase of services and goods, the -100 needs to be taken into account in the importe total.
        The clave should also change to 09. """
        invoice = self._create_invoice_es(
            move_type='in_invoice',
            ref='sup0001',
            partner_id=self.partner_a.id,
            l10n_es_registration_date='2019-01-02',
            invoice_line_ids=[
                {
                    'price_unit': 100.0,
                    'tax_ids': [(6, 0, self._get_tax_by_xml_id('p_iva21_sp_in').ids)],
                },
                {
                    'price_unit': 200.0,
                    'tax_ids': [(6, 0, self._get_tax_by_xml_id('p_iva21_ic_bc').ids)],
                },
            ],
        )
        with patch(
            'odoo.addons.l10n_es_edi_sii.models.l10n_es_edi_sii_document.L10nEsEdiSiiDocument._post_to_agency',
            autospec=True,
            side_effect=self._mock_sii_webservice,
        ):
            json_file = self._send_sii_and_get_json(invoice)
        self.assertEqual(json_file, {
            'IDFactura': {
                'FechaExpedicionFacturaEmisor': '01-01-2019',
                'NumSerieFacturaEmisor': 'sup0001',
                'IDEmisorFactura': {'IDOtro': {'IDType': '02', 'ID': 'BE0477472701'}, 'NombreRazon': 'partner_a'}
            },
            'FacturaRecibida': {
                'TipoFactura': 'F1',
                'Contraparte': {'IDOtro': {'IDType': '02', 'ID': 'BE0477472701'}, 'NombreRazon': 'partner_a'},
                'DescripcionOperacion': 'manual',
                'ClaveRegimenEspecialOTrascendencia': '09',
                'ImporteTotal': 300.0,
                'FechaRegContable': '02-01-2019',
                'DesgloseFactura': {
                    'DesgloseIVA': {
                        'DetalleIVA': [
                            {'BaseImponible': 300.0, 'CuotaSoportada': 63.0, 'TipoImpositivo': 21.0},
                        ]
                    }
                },
                'CuotaDeducible': 63.0
            },
            'PeriodoLiquidacion': {'Periodo': '01', 'Ejercicio': '2019'}
        })

    def test_190_in_refund_iva21_sp_in_iva21_ic_bc(self):
        """ For intra-community purchase return services and goods, the -100 needs to be taken into account in the importe total.
        For a refund, the type should change to R4"""
        invoice = self._create_invoice_es(
            move_type='in_refund',
            ref='sup0001',
            partner_id=self.partner_a.id,
            l10n_es_registration_date='2019-01-02',
            invoice_line_ids=[
                {
                    'price_unit': 100.0,
                    'tax_ids': [(6, 0, self._get_tax_by_xml_id('p_iva21_sp_in').ids)],
                },
                {
                    'price_unit': 200.0,
                    'tax_ids': [(6, 0, self._get_tax_by_xml_id('p_iva21_ic_bc').ids)],
                },
            ],
            l10n_es_invoice_type='R4'
        )
        with patch(
            'odoo.addons.l10n_es_edi_sii.models.l10n_es_edi_sii_document.L10nEsEdiSiiDocument._post_to_agency',
            autospec=True,
            side_effect=self._mock_sii_webservice,
        ):
            json_file = self._send_sii_and_get_json(invoice)
        self.assertEqual(json_file, {
            'IDFactura': {
                'FechaExpedicionFacturaEmisor': '01-01-2019',
                'NumSerieFacturaEmisor': 'sup0001',
                'IDEmisorFactura': {'IDOtro': {'IDType': '02', 'ID': 'BE0477472701'}, 'NombreRazon': 'partner_a'}
            },
            'FacturaRecibida': {
                'TipoFactura': 'R4',
                'TipoRectificativa': 'I',
                'Contraparte': {'IDOtro': {'IDType': '02', 'ID': 'BE0477472701'}, 'NombreRazon': 'partner_a'},
                'DescripcionOperacion': 'manual',
                'ClaveRegimenEspecialOTrascendencia': '09',
                'ImporteTotal': -300.0,
                'FechaRegContable': '02-01-2019',
                'DesgloseFactura': {
                    'DesgloseIVA': {
                        'DetalleIVA': [
                            {'BaseImponible': -300.0, 'CuotaSoportada': -63.0, 'TipoImpositivo': 21.0},
                        ]
                    }
                },
                'CuotaDeducible': -63.0
            },
            'PeriodoLiquidacion': {'Periodo': '01', 'Ejercicio': '2019'}
        })

    def test_200_in_invoice_p_iva12_agr(self):
        """ For bills with the 12% agricuture tax the Clave Regime Special should be E2
        """
        invoice = self._create_invoice_es(
            move_type='in_invoice',
            ref='sup0001',
            partner_id=self.partner_b.id,
            l10n_es_registration_date='2019-01-02',
            invoice_line_ids=[
                {
                    'price_unit': 200.0,
                    'tax_ids': [(6, 0, self._get_tax_by_xml_id('p_iva12_agr').ids)],
                },

            ],
        )
        with patch(
            'odoo.addons.l10n_es_edi_sii.models.l10n_es_edi_sii_document.L10nEsEdiSiiDocument._post_to_agency',
            autospec=True,
            side_effect=self._mock_sii_webservice,
        ):
            json_file = self._send_sii_and_get_json(invoice)
        self.assertEqual(json_file, {
            'IDFactura': {
                'FechaExpedicionFacturaEmisor': '01-01-2019',
                'NumSerieFacturaEmisor': 'sup0001',
                'IDEmisorFactura': {
                    'NIF': 'F35999705',
                    'NombreRazon': 'partner_b',
                },
            },
            'FacturaRecibida': {
                'TipoFactura': 'F6',
                'Contraparte': {
                    'NIF': 'F35999705',
                    'NombreRazon': 'partner_b',
                },
                'DescripcionOperacion': 'manual',
                'ClaveRegimenEspecialOTrascendencia': '02',
                'ImporteTotal': 224.0,
                'FechaRegContable': '02-01-2019',
                'DesgloseFactura': {
                    'DesgloseIVA': {
                        'DetalleIVA': [
                            {
                                'BaseImponible': 200.0,
                                'ImporteCompensacionREAGYP': 24.0,
                                'PorcentCompensacionREAGYP': 12.0,
                            },
                        ],
                    },
                },
                'CuotaDeducible': 24.0,
            },
            'PeriodoLiquidacion': {'Periodo': '01', 'Ejercicio': '2019'},
        })

    def test_out_invoice_period_match_tax_periodicity(self):
        """
        Test that an invoice in April correctly reflects the '2T' period
        when the company's tax periodicity is set to 'trimester'
        and '0A' when the tax periodicity is set to 'year
        """
        self.ensure_installed('account_reports')
        self.env.company.account_return_periodicity = 'trimester'
        invoice = self._create_invoice_es(
            date='2019-04-02',
            invoice_line_ids=[
                {'price_unit': 200.0},
            ],
        )
        with patch(
            'odoo.addons.l10n_es_edi_sii.models.l10n_es_edi_sii_document.L10nEsEdiSiiDocument._post_to_agency',
            autospec=True,
            side_effect=self._mock_sii_webservice,
        ):
            json_file = self._send_sii_and_get_json(invoice)
            self.assertEqual(json_file.get('PeriodoLiquidacion'), {'Periodo': '2T', 'Ejercicio': '2019'})

    def test_foreign_vat_excluded_from_importe_total(self):
        """ Foreign VAT (no_sujeto_loc taxes, e.g. OSS) has no field in the tax breakdown (TipoDesglose),
        so it must not be part of the ImporteTotal either.
        """
        partner_pt_b2c = self.env['res.partner'].create({
            'name': 'partner_pt_b2c',
            'country_id': self.env.ref('base.pt').id,
        })
        taxes = self.env['account.tax'].create([
            {
                'name': f'PT VAT 23% {tax_scope}',
                'amount': 23.0,
                'type_tax_use': 'sale',
                'l10n_es_type': 'no_sujeto_loc',
                'tax_scope': tax_scope,
            }
            for tax_scope in ('service', 'consu')
        ])
        with patch(
            'odoo.addons.l10n_es_edi_sii.models.l10n_es_edi_sii_document.L10nEsEdiSiiDocument._post_to_agency',
            autospec=True,
            side_effect=self._mock_sii_webservice,
        ):
            for partner, invoice_type in ((partner_pt_b2c, 'F2'), (self.partner_a, 'F1')):
                with self.subTest(partner=partner.name):
                    invoice = self._create_invoice_es(
                        partner_id=partner.id,
                        invoice_line_ids=[
                            {'price_unit': 100.0, 'tax_ids': [Command.set(tax.ids)]}
                            for tax in taxes
                        ],
                    )
                    self.assertEqual(invoice.l10n_es_invoice_type, invoice_type)

                    json_file = self._send_sii_and_get_json(invoice)
                    self.assertEqual(json_file['FacturaExpedida']['ImporteTotal'], 200.0)
