import json
from unittest.mock import patch

from freezegun import freeze_time

from odoo import Command
from odoo.addons.l10n_eg_edi_eta.tools.eta_serialize import serialize_eta_document
from odoo.fields import Datetime
from odoo.exceptions import UserError
from odoo.tests import tagged

from .common import TestEGEdiCommon

ETA_TEST_SIGNATURES = [{'i': 'i'}]
COMMON_REQUEST_DICT = {
    'issuer': {
        'address': {
            'country': 'EG',
            'governate': 'Cairo',
            'regionCity': 'Iswan',
            'street': '12th dec. street',
            'buildingNumber': '10',
            'postalCode': '12345',
            'branchID': '0',
        },
        'name': 'branch partner',
        'type': 'B',
        'id': '456789123',
    },
    'documentType': 'i',
    'documentTypeVersion': '1.0',
    'dateTimeIssued': '2022-03-15T00:00:00Z',
    'taxpayerActivityCode': '8121',
    'internalID': 'INV/2022/00001',
    'totalDiscountAmount': 0.0,
    'extraDiscountAmount': 0.0,
    'totalItemsDiscountAmount': 0.0,
    'signatures': ETA_TEST_SIGNATURES,
}


def mocked_action_sign_invoices(self):
    for invoice in self:
        eta_invoice = invoice._generate_l10n_eg_edi_json(is_demo=True)
        self.env['ir.attachment'].create(
            {
                'name': ('ETA_INVOICE_DOC_%s', invoice.name),
                'res_id': invoice.id,
                'res_model': invoice._name,
                'res_field': 'l10n_eg_eta_json_doc_file',
                'type': 'binary',
                'raw': json.dumps(dict(request=eta_invoice)).encode(),
                'mimetype': 'application/json',
                'description': ('Egyptian Tax authority JSON invoice generated for %s.', invoice.name),
            },
        )
        invoice.l10n_eg_signing_time = Datetime.now()
        invoice.l10n_eg_is_signed = True
        invoice.invalidate_recordset(fnames=['l10n_eg_eta_json_doc_file'])
    return True


def _get_eta_response_json(is_inv=True):
    return {
        'submissionUUID': 'TZRKK8MFZCPSTW9XCYWBMKME10',
        'acceptedDocuments': [
            {
                'uuid': 'TZRKK8MFZCPSTW9XCYWBMKME11',
                'longId': 'TZRKK8MFZ CPSTW9XC YWBMKME10A BC123160 2681697',
                'internalId': is_inv and 'INV/2022/00001' or 'RINV/2022/00001',
            },
        ],
    }


def mocked_submit_invoices(self, body, headers, timeout=20):
    is_inv = json.loads(body)['documents'][0]['documentType'] in ('i', 'ei')
    return json.dumps(_get_eta_response_json(is_inv=is_inv)).encode()


def mocked_get_access_token(self, body, headers, timeout=20):
    return json.dumps({
        'access_token': 'test_access_token',
        'expires_in': 3600,
    }).encode()


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestEdiJson(TestEGEdiCommon):

    _test_user_groups = None  # FIXME list needed groups

    def test_1_simple_test_local_parter_with_tax(self):
        invoice = self._create_invoice_eg(
            partner_id=self.partner_a.id,
            invoice_line_ids=[
                {
                    'product_id': self.product_a.id,
                    'price_unit': 100.0,
                    'product_uom_id': self.env.ref('uom.product_uom_unit').id,
                    'tax_ids': [(6, 0, self.env.ref(f'account.{self.env.company.id}_eg_standard_sale_14').ids)],
                },
                {
                    'product_id': self.product_a.id,
                    'price_unit': 200.0,
                    'product_uom_id': self.env.ref('uom.product_uom_unit').id,
                    'tax_ids': [(6, 0, self.env.ref(f'account.{self.env.company.id}_eg_standard_sale_14').ids)],
                },
            ],
        )
        invoice.action_post()
        with freeze_time(self.frozen_today), patch(
            'odoo.addons.l10n_eg_edi_eta.models.account_move.AccountMove.action_post_sign_invoices',
            new=mocked_action_sign_invoices,
        ), patch(
            'odoo.addons.l10n_eg_edi_eta.lib.eta_client.ETAClient.get_access_token',
            new=mocked_get_access_token,
        ), patch(
            'odoo.addons.l10n_eg_edi_eta.lib.eta_client.ETAClient.submit_invoices',
            new=mocked_submit_invoices,
        ):
            invoice.action_post_sign_invoices()
            wizard = self.create_send_and_print(invoice, default=True)
            self.assertTrue(wizard.extra_edi_checkboxes and wizard.extra_edi_checkboxes.get('eg_eta_edi', {}).get('checked'))
            wizard.action_send_and_print()
            json_file = json.loads(invoice.l10n_eg_eta_json_doc_file.content)
            self.assertEqual(
                json_file,
                {
                    'request': {**COMMON_REQUEST_DICT,
                        'receiver': {
                            'address': {
                                'country': 'EG',
                                'governate': 'Cairo',
                                'regionCity': 'Iswan',
                                'street': '12th dec. street',
                                'buildingNumber': '12',
                                'postalCode': '33445',
                            },
                            'name': 'partner_a',
                            'type': 'B',
                            'id': '123456789',
                        },
                        'invoiceLines': [
                            {
                                'description': 'product_a',
                                'itemType': 'GS1',
                                'itemCode': '1KGS1TEST',
                                'unitType': 'C62',
                                'quantity': 1.0,
                                'internalCode': '',
                                'valueDifference': 0.0,
                                'totalTaxableFees': 0.0,
                                'itemsDiscount': 0.0,
                                'unitValue': {'currencySold': 'EGP', 'amountEGP': 100.0},
                                'discount': {'rate': 0.0, 'amount': 0.0},
                                'taxableItems': [{
                                    'amount': 14.0,
                                    'rate': 14.0,
                                    'subType': 'V009',
                                    'taxType': 'T1',
                                }],
                                'salesTotal': 100.0,
                                'netTotal': 100.0,
                                'total': 114.0,
                            },
                            {
                                'description': 'product_a',
                                'itemType': 'GS1',
                                'itemCode': '1KGS1TEST',
                                'unitType': 'C62',
                                'quantity': 1.0,
                                'internalCode': '',
                                'valueDifference': 0.0,
                                'totalTaxableFees': 0.0,
                                'itemsDiscount': 0.0,
                                'unitValue': {'currencySold': 'EGP', 'amountEGP': 200.0},
                                'discount': {'rate': 0.0, 'amount': 0.0},
                                'taxableItems': [{
                                    'amount': 28.0,
                                    'rate': 14.0,
                                    'subType': 'V009',
                                    'taxType': 'T1',
                                }],
                                'salesTotal': 200.0,
                                'netTotal': 200.0,
                                'total': 228.0,
                            },
                        ],
                        'taxTotals': [{'amount': 42.0, 'taxType': 'T1'}],
                        'totalSalesAmount': 300.0,
                        'netAmount': 300.0,
                        'totalAmount': 342.0,
                        'serviceDeliveryDate': '2022-03-15',
                    },
                    'response': _get_eta_response_json()['acceptedDocuments'][0],
                },
            )

    def test_2_simple_test_local_parter_vat_14_discount_credit_note(self):
        with freeze_time(self.frozen_today), patch(
            'odoo.addons.l10n_eg_edi_eta.models.account_move.AccountMove.action_post_sign_invoices',
            new=mocked_action_sign_invoices,
        ), patch(
            'odoo.addons.l10n_eg_edi_eta.lib.eta_client.ETAClient.get_access_token',
            new=mocked_get_access_token,
        ), patch(
            'odoo.addons.l10n_eg_edi_eta.lib.eta_client.ETAClient.submit_invoices',
            new=mocked_submit_invoices,
        ):
            invoice = self._create_invoice_eg(
                move_type='out_refund',
                partner_id=self.partner_a.id,
                invoice_line_ids=[
                    {
                        'product_id': self.product_a.id,
                        'price_unit': 12.0,
                        'quantity': 1.0,
                        'product_uom_id': self.env.ref('uom.product_uom_unit').id,
                        'discount': 9.64953224,
                        'tax_ids': [(6, 0, self.env.ref(f'account.{self.env.company.id}_eg_standard_sale_14').ids)],
                    },
                    {
                        'product_id': self.product_a.id,
                        'price_unit': 99.96,
                        'quantity': 1.0,
                        'discount': 10.0,
                        'product_uom_id': self.env.ref('uom.product_uom_unit').id,
                        'tax_ids': [(6, 0, self.env.ref(f'account.{self.env.company.id}_eg_standard_sale_14').ids)],
                    },
                ],
            )
            invoice.action_post()
            invoice.action_post_sign_invoices()
            wizard = self.create_send_and_print(invoice, default=True)
            wizard.action_send_and_print()
            json_file = json.loads(invoice.l10n_eg_eta_json_doc_file.content)
            self.assertEqual(
                json_file,
                {
                    'request': {**COMMON_REQUEST_DICT,
                        'receiver': {
                            'address': {
                                'country': 'EG',
                                'governate': 'Cairo',
                                'regionCity': 'Iswan',
                                'street': '12th dec. street',
                                'buildingNumber': '12',
                                'postalCode': '33445',
                            },
                            'name': 'partner_a',
                            'type': 'B',
                            'id': '123456789',
                        },
                        'internalID': 'RINV/2022/00001',
                        'documentType': 'c',
                        'invoiceLines': [
                            {
                                'description': 'product_a',
                                'itemType': 'GS1',
                                'itemCode': '1KGS1TEST',
                                'unitType': 'C62',
                                'quantity': 1.0,
                                'internalCode': '',
                                'valueDifference': 0.0,
                                'totalTaxableFees': 0.0,
                                'itemsDiscount': 0.0,
                                'unitValue': {'currencySold': 'EGP', 'amountEGP': 11.99772},
                                'discount': {'rate': 9.64953, 'amount': 1.15772},
                                'taxableItems': [{'taxType': 'T1', 'amount': 1.52, 'subType': 'V009', 'rate': 14.0}],
                                'salesTotal': 11.99772,
                                'netTotal': 10.84,
                                'total': 12.36,
                            },
                            {
                                'description': 'product_a',
                                'itemType': 'GS1',
                                'itemCode': '1KGS1TEST',
                                'unitType': 'C62',
                                'quantity': 1.0,
                                'internalCode': '',
                                'valueDifference': 0.0,
                                'totalTaxableFees': 0.0,
                                'itemsDiscount': 0.0,
                                'unitValue': {'currencySold': 'EGP', 'amountEGP': 99.95556},
                                'discount': {'rate': 10.0, 'amount': 9.99556},
                                'taxableItems': [{'taxType': 'T1', 'amount': 12.59, 'subType': 'V009', 'rate': 14.0}],
                                'salesTotal': 99.95556,
                                'netTotal': 89.96,
                                'total': 102.55,
                            },
                        ],
                        'taxTotals': [{'taxType': 'T1', 'amount': 14.11}],
                        'totalDiscountAmount': 11.15328,
                        'totalSalesAmount': 111.95328,
                        'netAmount': 100.8,
                        'totalAmount': 114.91,
                    },
                    'response': _get_eta_response_json(is_inv=False)['acceptedDocuments'][0],
                },
            )

    def test_3_simple_test_local_parter_vat_14_discount_multiple_tax(self):
        with freeze_time(self.frozen_today), patch(
            'odoo.addons.l10n_eg_edi_eta.models.account_move.AccountMove.action_post_sign_invoices',
            new=mocked_action_sign_invoices,
        ), patch(
            'odoo.addons.l10n_eg_edi_eta.lib.eta_client.ETAClient.get_access_token',
            new=mocked_get_access_token,
        ), patch(
            'odoo.addons.l10n_eg_edi_eta.lib.eta_client.ETAClient.submit_invoices',
            new=mocked_submit_invoices,
        ):
            ref_eg_standard_sale_14 = self.env.ref(f'account.{self.env.company.id}_eg_standard_sale_14').ids
            invoice = self._create_invoice_eg(
                partner_id=self.partner_a.id,
                invoice_line_ids=[
                    {
                        'product_id': self.product_a.id,
                        'price_unit': 120.99,
                        'quantity': 1.0,
                        'product_uom_id': self.env.ref('uom.product_uom_unit').id,
                        'discount': 10.0,
                        'tax_ids': [Command.set(ref_eg_standard_sale_14)],
                    },
                    {
                        'product_id': self.product_a.id,
                        'price_unit': 999.55,
                        'quantity': 1.0,
                        'discount': 10.0,
                        'product_uom_id': self.env.ref('uom.product_uom_unit').id,
                        'tax_ids': [Command.set(ref_eg_standard_sale_14)],
                    },
                    {
                        'product_id': self.product_a.id,
                        'price_unit': 100,
                        'quantity': 1.0,
                        'product_uom_id': self.env.ref('uom.product_uom_unit').id,
                        'discount': 10.0,
                        'tax_ids': [
                            Command.set(ref_eg_standard_sale_14),
                            Command.create({
                                "amount_type": "fixed",
                                "amount": 10.0,
                                "name": "Fixed Tax",
                                "l10n_eg_eta_code": "t3_tbl02",
                            }),
                        ],
                    },
                ],
            )
            invoice.action_post()
            invoice.action_post_sign_invoices()
            wizard = self.create_send_and_print(invoice, default=True)
            self.assertTrue(wizard.extra_edi_checkboxes and wizard.extra_edi_checkboxes.get('eg_eta_edi', {}).get('checked'))
            wizard.action_send_and_print()
            json_file = json.loads(invoice.l10n_eg_eta_json_doc_file.content)
            self.assertEqual(
                json_file,
                {
                    'request': {**COMMON_REQUEST_DICT,
                        'receiver': {
                            'address': {
                                'country': 'EG',
                                'governate': 'Cairo',
                                'regionCity': 'Iswan',
                                'street': '12th dec. street',
                                'buildingNumber': '12',
                                'postalCode': '33445',
                            },
                            'name': 'partner_a',
                            'type': 'B',
                            'id': '123456789',
                        },
                        'documentType': 'i',
                        'invoiceLines': [
                            {
                                'description': 'product_a',
                                'itemType': 'GS1',
                                'itemCode': '1KGS1TEST',
                                'unitType': 'C62',
                                'quantity': 1.0,
                                'internalCode': '',
                                'valueDifference': 0.0,
                                'totalTaxableFees': 0.0,
                                'itemsDiscount': 0.0,
                                'unitValue': {'currencySold': 'EGP', 'amountEGP': 120.98889},
                                'discount': {'rate': 10.0, 'amount': 12.09889},
                                'taxableItems': [{'taxType': 'T1', 'amount': 15.24, 'subType': 'V009', 'rate': 14.0}],
                                'salesTotal': 120.98889,
                                'netTotal': 108.89,
                                'total': 124.13,
                            },
                            {
                                'description': 'product_a',
                                'itemType': 'GS1',
                                'itemCode': '1KGS1TEST',
                                'unitType': 'C62',
                                'quantity': 1.0,
                                'internalCode': '',
                                'valueDifference': 0.0,
                                'totalTaxableFees': 0.0,
                                'itemsDiscount': 0.0,
                                'unitValue': {'currencySold': 'EGP', 'amountEGP': 999.55556},
                                'discount': {'rate': 10.0, 'amount': 99.95556},
                                'taxableItems': [{'taxType': 'T1', 'amount': 125.94, 'subType': 'V009', 'rate': 14.0}],
                                'salesTotal': 999.55556,
                                'netTotal': 899.6,
                                'total': 1025.54,
                            },
                            {
                                'description': 'product_a',
                                'itemType': 'GS1',
                                'itemCode': '1KGS1TEST',
                                'unitType': 'C62',
                                'quantity': 1.0,
                                'internalCode': '',
                                'valueDifference': 0.0,
                                'totalTaxableFees': 0.0,
                                'itemsDiscount': 0.0,
                                'unitValue': {'currencySold': 'EGP', 'amountEGP': 100.0},
                                'discount': {'rate': 10.0, 'amount': 10.0},
                                'taxableItems': [{'taxType': 'T1', 'amount': 12.6, 'subType': 'V009', 'rate': 14.0}, {'taxType': 'T3', 'amount': 10.0, 'subType': 'TBL02', 'rate': 0}],
                                'salesTotal': 100.0,
                                'netTotal': 90.0,
                                'total': 112.6,
                            },
                        ],
                        'taxTotals': [{'taxType': 'T1', 'amount': 153.78}, {'taxType': 'T3', 'amount': 10.0}],
                        'totalDiscountAmount': 122.05445,
                        'totalSalesAmount': 1220.54445,
                        'netAmount': 1098.49,
                        'totalAmount': 1262.27,
                        'serviceDeliveryDate': '2022-03-15',
                    },
                    'response': _get_eta_response_json()['acceptedDocuments'][0],
                },
            )

    def test_4_simple_test_foreign_partner_exempt_discount(self):
        with freeze_time(self.frozen_today), patch(
            'odoo.addons.l10n_eg_edi_eta.models.account_move.AccountMove.action_post_sign_invoices',
            new=mocked_action_sign_invoices,
        ), patch(
            'odoo.addons.l10n_eg_edi_eta.lib.eta_client.ETAClient.get_access_token',
            new=mocked_get_access_token,
        ), patch(
            'odoo.addons.l10n_eg_edi_eta.lib.eta_client.ETAClient.submit_invoices',
            new=mocked_submit_invoices,
        ):
            invoice = self._create_invoice_eg(
                partner_id=self.partner_b.id,
                invoice_line_ids=[
                    {
                        'product_id': self.product_a.id,
                        'price_unit': 120.99,
                        'quantity': 1.0,
                        'product_uom_id': self.env.ref('uom.product_uom_unit').id,
                        'discount': 10.0,
                        'tax_ids': [(6, 0, self.env.ref(f'account.{self.env.company.id}_eg_exempt_sale').ids)],
                    },
                    {
                        'product_id': self.product_b.id,
                        'price_unit': 999.55,
                        'quantity': 5.0,
                        'discount': 13.0,
                        'product_uom_id': self.env.ref('uom.product_uom_cm').id,
                        'tax_ids': [(6, 0, self.env.ref(f'account.{self.env.company.id}_eg_exempt_sale').ids)],
                    },
                ],
            )
            invoice.action_post()
            invoice.action_post_sign_invoices()

            wizard = self.create_send_and_print(invoice, default=True)
            self.assertTrue(wizard.extra_edi_checkboxes and wizard.extra_edi_checkboxes.get('eg_eta_edi', {}).get('checked'))
            wizard.action_send_and_print()
            json_file = json.loads(invoice.l10n_eg_eta_json_doc_file.content)
            self.assertEqual(
                json_file,
                {
                    'request': {**COMMON_REQUEST_DICT,
                        'receiver': {
                            'address': {
                                'country': 'US',
                                'governate': 'New York',
                                'regionCity': 'New York City',
                                'street': '5th avenue street',
                                'buildingNumber': '12',
                                'postalCode': '54321',
                            },
                            'name': 'partner_b',
                            'type': 'F',
                            'id': 'ESF35999705',
                        },
                        'documentType': 'ei',
                        'invoiceLines': [
                            {
                                'description': 'product_a',
                                'itemType': 'GS1',
                                'itemCode': '1KGS1TEST',
                                'unitType': 'C62',
                                'quantity': 1.0,
                                'internalCode': '',
                                'valueDifference': 0.0,
                                'totalTaxableFees': 0.0,
                                'itemsDiscount': 0.0,
                                'unitValue': {'currencySold': 'EGP', 'amountEGP': 120.98889},
                                'discount': {'rate': 10.0, 'amount': 12.09889},
                                'taxableItems': [{'taxType': 'T1', 'amount': 0.0, 'subType': 'V003', 'rate': 0.0}],
                                'salesTotal': 120.98889,
                                'netTotal': 108.89,
                                'total': 108.89,
                                'weightUnitType': 'KGM',
                                'weightQuantity': 0.1,
                            },
                            {
                                'description': 'product_b',
                                'itemType': 'EGS',
                                'itemCode': 'EG-EGS-TEST',
                                'unitType': 'CMT',
                                'quantity': 5.0,
                                'internalCode': '',
                                'valueDifference': 0.0,
                                'totalTaxableFees': 0.0,
                                'itemsDiscount': 0.0,
                                'unitValue': {'currencySold': 'EGP', 'amountEGP': 999.54943},
                                'discount': {'rate': 13.0, 'amount': 649.70713},
                                'taxableItems': [{'taxType': 'T1', 'amount': 0.0, 'subType': 'V003', 'rate': 0.0}],
                                'salesTotal': 4997.74713,
                                'netTotal': 4348.04,
                                'total': 4348.04,
                                'weightUnitType': 'KGM',
                                'weightQuantity': 0.5,
                            },
                        ],
                        'taxTotals': [{'taxType': 'T1', 'amount': 0.0}],
                        'totalDiscountAmount': 661.80602,
                        'totalSalesAmount': 5118.73602,
                        'netAmount': 4456.93,
                        'totalAmount': 4456.93,
                        'serviceDeliveryDate': '2022-03-15',
                    },
                    'response': _get_eta_response_json()['acceptedDocuments'][0],
                },
            )

    def test_5_simple_test_foreign_parter_exempt_discount_foreign_currency(self):
        with freeze_time(self.frozen_today), patch(
            'odoo.addons.l10n_eg_edi_eta.models.account_move.AccountMove.action_post_sign_invoices',
            new=mocked_action_sign_invoices,
        ), patch(
            'odoo.addons.l10n_eg_edi_eta.lib.eta_client.ETAClient.get_access_token',
            new=mocked_get_access_token,
        ), patch(
            'odoo.addons.l10n_eg_edi_eta.lib.eta_client.ETAClient.submit_invoices',
            new=mocked_submit_invoices,
        ):
            invoice = self._create_invoice_eg(
                currency_id=self.currency_aed_id.id,
                partner_id=self.partner_b.id,
                invoice_line_ids=[
                    # Non-product lines (e.g., sections) must be removed when sending to ETA.
                    # This also verifies that currency rates are calculated based on the first product line.
                    {
                        'name': 'Section line',
                        'display_type': 'line_section',
                    },
                    {
                        'product_id': self.product_a.id,
                        'price_unit': 120.99,
                        'quantity': 1.0,
                        'product_uom_id': self.env.ref('uom.product_uom_unit').id,
                        'discount': 10.0,
                        'tax_ids': [(6, 0, self.env.ref(f'account.{self.env.company.id}_eg_exempt_sale').ids)],
                    },
                    {
                        'product_id': self.product_b.id,
                        'price_unit': 999.55,
                        'quantity': 5.0,
                        'discount': 13.0,
                        'product_uom_id': self.env.ref('uom.product_uom_cm').id,
                        'tax_ids': [(6, 0, self.env.ref(f'account.{self.env.company.id}_eg_exempt_sale').ids)],
                    },
                ],
            )
            invoice.action_post()
            invoice.action_post_sign_invoices()

            wizard = self.create_send_and_print(invoice, default=True)
            self.assertTrue(wizard.extra_edi_checkboxes and wizard.extra_edi_checkboxes.get('eg_eta_edi', {}).get('checked'))
            wizard.action_send_and_print()
            json_file = json.loads(invoice.l10n_eg_eta_json_doc_file.content)
            self.assertEqual(
                json_file,
                {
                    'request': {**COMMON_REQUEST_DICT,
                        'receiver': {
                            'address': {
                                'country': 'US',
                                'governate': 'New York',
                                'regionCity': 'New York City',
                                'street': '5th avenue street',
                                'buildingNumber': '12',
                                'postalCode': '54321',
                            },
                            'name': 'partner_b',
                            'type': 'F',
                            'id': 'ESF35999705',
                        },
                        'documentType': 'ei',
                        'invoiceLines': [
                            {
                                'description': 'product_a',
                                'itemType': 'GS1',
                                'itemCode': '1KGS1TEST',
                                'unitType': 'C62',
                                'quantity': 1.0,
                                'internalCode': '',
                                'valueDifference': 0.0,
                                'totalTaxableFees': 0.0,
                                'itemsDiscount': 0.0,
                                'unitValue': {
                                    'currencySold': 'AED',
                                    'amountEGP': 610.68889,
                                    'currencyExchangeRate': 5.04748,
                                    'amountSold': 120.99,
                                },
                                'discount': {'rate': 10.0, 'amount': 61.06889},
                                'taxableItems': [{'taxType': 'T1', 'amount': 0.0, 'subType': 'V003', 'rate': 0.0}],
                                'salesTotal': 610.68889,
                                'netTotal': 549.62,
                                'total': 549.62,
                                'weightUnitType': 'KGM',
                                'weightQuantity': 0.1,
                            },
                            {
                                'description': 'product_b',
                                'itemType': 'EGS',
                                'itemCode': 'EG-EGS-TEST',
                                'unitType': 'CMT',
                                'quantity': 5.0,
                                'internalCode': '',
                                'valueDifference': 0.0,
                                'totalTaxableFees': 0.0,
                                'itemsDiscount': 0.0,
                                'unitValue': {
                                    'currencySold': 'AED',
                                    'amountEGP': 5045.24598,
                                    'currencyExchangeRate': 5.04748,
                                    'amountSold': 999.55,
                                },
                                'discount': {'rate': 13.0, 'amount': 3279.40989},
                                'taxableItems': [{'taxType': 'T1', 'amount': 0.0, 'subType': 'V003', 'rate': 0.0}],
                                'salesTotal': 25226.22989,
                                'netTotal': 21946.82,
                                'total': 21946.82,
                                'weightUnitType': 'KGM',
                                'weightQuantity': 0.5,
                            },
                        ],
                        'taxTotals': [{'taxType': 'T1', 'amount': 0.0}],
                        'totalDiscountAmount': 3340.47878,
                        'totalSalesAmount': 25836.91878,
                        'netAmount': 22496.44,
                        'totalAmount': 22496.44,
                        'serviceDeliveryDate': '2022-03-15',
                    },
                    'response': _get_eta_response_json()['acceptedDocuments'][0],
                },
            )

    def test_6_simple_test_foreign_parter_exempt_discount_foreign_currency_credit_note(self):
        with freeze_time(self.frozen_today), patch(
            'odoo.addons.l10n_eg_edi_eta.models.account_move.AccountMove.action_post_sign_invoices',
            new=mocked_action_sign_invoices,
        ), patch(
            'odoo.addons.l10n_eg_edi_eta.lib.eta_client.ETAClient.get_access_token',
            new=mocked_get_access_token,
        ), patch(
            'odoo.addons.l10n_eg_edi_eta.lib.eta_client.ETAClient.submit_invoices',
            new=mocked_submit_invoices,
        ):
            invoice = self._create_invoice_eg(
                move_type='out_invoice',
                currency_id=self.currency_aed_id.id,
                partner_id=self.partner_b.id,
                invoice_line_ids=[
                    {
                        'product_id': self.product_a.id,
                        'price_unit': 100.0,
                        'quantity': 1.0,
                        'product_uom_id': self.env.ref('uom.product_uom_unit').id,
                        'discount': 10.0,
                        'tax_ids': [(6, 0, self.env.ref(f'account.{self.env.company.id}_eg_exempt_sale').ids)],
                    },
                    {
                        'product_id': self.product_b.id,
                        'price_unit': 100.35,
                        'quantity': 5.0,
                        'discount': 13.0,
                        'product_uom_id': self.env.ref('uom.product_uom_cm').id,
                        'tax_ids': [(6, 0, self.env.ref(f'account.{self.env.company.id}_eg_exempt_sale').ids)],
                    },
                ],
            )
            invoice.action_post()
            invoice.action_post_sign_invoices()

            wizard = self.create_send_and_print(invoice, default=True)
            self.assertTrue(wizard.extra_edi_checkboxes and wizard.extra_edi_checkboxes.get('eg_eta_edi', {}).get('checked'))
            wizard.action_send_and_print()
            json_file = json.loads(invoice.l10n_eg_eta_json_doc_file.content)
            self.assertEqual(
                json_file,
                {
                    'request': {**COMMON_REQUEST_DICT,
                        'receiver': {
                            'address': {
                                'country': 'US',
                                'governate': 'New York',
                                'regionCity': 'New York City',
                                'street': '5th avenue street',
                                'buildingNumber': '12',
                                'postalCode': '54321',
                            },
                            'name': 'partner_b',
                            'type': 'F',
                            'id': 'ESF35999705',
                        },
                        'documentType': 'ei',
                        'invoiceLines': [
                            {
                                'description': 'product_a',
                                'itemType': 'GS1',
                                'itemCode': '1KGS1TEST',
                                'unitType': 'C62',
                                'quantity': 1.0,
                                'internalCode': '',
                                'valueDifference': 0.0,
                                'totalTaxableFees': 0.0,
                                'itemsDiscount': 0.0,
                                'unitValue': {
                                    'currencySold': 'AED',
                                    'amountEGP': 504.75556,
                                    'currencyExchangeRate': 5.04756,
                                    'amountSold': 100.0,
                                },
                                'discount': {'rate': 10.0, 'amount': 50.47556},
                                'taxableItems': [{'taxType': 'T1', 'amount': 0.0, 'subType': 'V003', 'rate': 0.0}],
                                'salesTotal': 504.75556,
                                'netTotal': 454.28,
                                'total': 454.28,
                                'weightUnitType': 'KGM',
                                'weightQuantity': 0.1,
                            },
                            {
                                'description': 'product_b',
                                'itemType': 'EGS',
                                'itemCode': 'EG-EGS-TEST',
                                'unitType': 'CMT',
                                'quantity': 5.0,
                                'internalCode': '',
                                'valueDifference': 0.0,
                                'totalTaxableFees': 0.0,
                                'itemsDiscount': 0.0,
                                'unitValue': {
                                    'currencySold': 'AED',
                                    'amountEGP': 506.51494,
                                    'currencyExchangeRate': 5.04756,
                                    'amountSold': 100.35,
                                },
                                'discount': {'rate': 13.0, 'amount': 329.23471},
                                'taxableItems': [{'taxType': 'T1', 'amount': 0.0, 'subType': 'V003', 'rate': 0.0}],
                                'salesTotal': 2532.57471,
                                'netTotal': 2203.34,
                                'total': 2203.34,
                                'weightUnitType': 'KGM',
                                'weightQuantity': 0.5,
                            },
                        ],
                        'taxTotals': [{'taxType': 'T1', 'amount': 0.0}],
                        'totalDiscountAmount': 379.71027,
                        'totalSalesAmount': 3037.33027,
                        'netAmount': 2657.62,
                        'totalAmount': 2657.62,
                        'serviceDeliveryDate': '2022-03-15',
                    },
                    'response': _get_eta_response_json()['acceptedDocuments'][0],
                },
            )

    def test_7_test_serialization_function(self):
        with freeze_time(self.frozen_today), patch(
            'odoo.addons.l10n_eg_edi_eta.models.account_move.AccountMove.action_post_sign_invoices',
            new=mocked_action_sign_invoices,
        ):
            invoice = self._create_invoice_eg(
                move_type='out_invoice',
                currency_id=self.currency_aed_id.id,
                partner_id=self.partner_c.id,
                invoice_line_ids=[
                    {
                        'product_id': self.product_a.id,
                        'price_unit': 100.0,
                        'quantity': 1.0,
                        'product_uom_id': self.env.ref('uom.product_uom_unit').id,
                        'discount': 10.0,
                        'tax_ids': [(6, 0, self.env.ref(f'account.{self.env.company.id}_eg_exempt_sale').ids)],
                    },
                    {
                        'product_id': self.product_b.id,
                        'price_unit': 100.35,
                        'quantity': 5.0,
                        'discount': 13.0,
                        'product_uom_id': self.env.ref('uom.product_uom_cm').id,
                        'tax_ids': [(6, 0, self.env.ref(f'account.{self.env.company.id}_eg_exempt_sale').ids)],
                    },
                ],
            )
            invoice.action_post()
            invoice.action_post_sign_invoices()

            json_file = json.loads(invoice.l10n_eg_eta_json_doc_file.content)
            serialized_string = serialize_eta_document(json_file['request'])
            self.assertEqual(serialized_string, '"ISSUER""ADDRESS""COUNTRY""EG""GOVERNATE""Cairo""REGIONCITY""Iswan""STREET""12th dec. street""BUILDINGNUMBER""10""POSTALCODE""12345""BRANCHID""0""NAME""branch partner""TYPE""B""ID""456789123""RECEIVER""ADDRESS""COUNTRY""EG""GOVERNATE""Cairo""REGIONCITY""Iswan""STREET""12th dec. street""BUILDINGNUMBER""12""POSTALCODE""98765""NAME""عميل 1""TYPE""B""ID""123456789""DOCUMENTTYPE""i""DOCUMENTTYPEVERSION""1.0""DATETIMEISSUED""2022-03-15T00:00:00Z""TAXPAYERACTIVITYCODE""8121""INTERNALID""INV/2022/00001""INVOICELINES""INVOICELINES""DESCRIPTION""product_a""ITEMTYPE""GS1""ITEMCODE""1KGS1TEST""UNITTYPE""C62""QUANTITY""1.0""INTERNALCODE""""VALUEDIFFERENCE""0.0""TOTALTAXABLEFEES""0.0""ITEMSDISCOUNT""0.0""UNITVALUE""CURRENCYSOLD""AED""AMOUNTEGP""504.75556""CURRENCYEXCHANGERATE""5.04756""AMOUNTSOLD""100.0""DISCOUNT""RATE""10.0""AMOUNT""50.47556""TAXABLEITEMS""TAXABLEITEMS""TAXTYPE""T1""AMOUNT""0.0""SUBTYPE""V003""RATE""0.0""SALESTOTAL""504.75556""NETTOTAL""454.28""TOTAL""454.28""INVOICELINES""DESCRIPTION""product_b""ITEMTYPE""EGS""ITEMCODE""EG-EGS-TEST""UNITTYPE""CMT""QUANTITY""5.0""INTERNALCODE""""VALUEDIFFERENCE""0.0""TOTALTAXABLEFEES""0.0""ITEMSDISCOUNT""0.0""UNITVALUE""CURRENCYSOLD""AED""AMOUNTEGP""506.51494""CURRENCYEXCHANGERATE""5.04756""AMOUNTSOLD""100.35""DISCOUNT""RATE""13.0""AMOUNT""329.23471""TAXABLEITEMS""TAXABLEITEMS""TAXTYPE""T1""AMOUNT""0.0""SUBTYPE""V003""RATE""0.0""SALESTOTAL""2532.57471""NETTOTAL""2203.34""TOTAL""2203.34""TAXTOTALS""TAXTOTALS""TAXTYPE""T1""AMOUNT""0.0""TOTALDISCOUNTAMOUNT""379.71027""TOTALSALESAMOUNT""3037.33027""NETAMOUNT""2657.62""TOTALAMOUNT""2657.62""EXTRADISCOUNTAMOUNT""0.0""TOTALITEMSDISCOUNTAMOUNT""0.0""SERVICEDELIVERYDATE""2022-03-15""SIGNATURES""SIGNATURES""I""i"')

    def test_8_street2_is_concatenated_with_space(self):
        """Ensure that street and street2 are concatenated with a single space."""
        with freeze_time(self.frozen_today), patch(
            'odoo.addons.l10n_eg_edi_eta.models.account_move.AccountMove.action_post_sign_invoices',
            new=mocked_action_sign_invoices,
        ):
            partner = self.env['res.partner'].create({
                'name': 'Partner Street2',
                'vat': '999999999',
                'country_id': self.env.ref('base.eg').id,
                'city': 'Iswan',
                'state_id': self.env.ref('base.state_eg_c').id,
                'l10n_eg_building_no': '99',
                'street': '12th dec. street',
                'street2': 'apt 5',
            })
            invoice = self._create_invoice_eg(partner_id=partner.id, invoice_line_ids=[
                {
                    'product_id': self.product_a.id,
                    'price_unit': 100.0,
                    'product_uom_id': self.env.ref('uom.product_uom_unit').id,
                    'tax_ids': [],
                },
            ])
            invoice.action_post()
            invoice.action_post_sign_invoices()

            json_file = json.loads(invoice.l10n_eg_eta_json_doc_file.content)
            self.assertEqual(
                json_file['request']['receiver']['address']['street'],
                '12th dec. street apt 5',
            )

    def test_9_description_over_eta_character_limit(self):
        invoice = self._create_invoice_eg(
            partner_id=self.partner_a.id,
            invoice_line_ids=[
                {
                    "product_id": self.product_a.id,
                    "name": "x" * 501,
                    "price_unit": 100.0,
                    "product_uom_id": self.env.ref("uom.product_uom_unit").id,
                    "tax_ids": [],
                },
            ],
        )
        with self.assertRaisesRegex(UserError, "exceeds the ETA limit of 500 characters"):
            invoice.action_post()
            wizard = self.create_send_and_print(invoice, default=True)
            wizard.action_send_and_print()

    def test_10_description_at_eta_character_limit(self):
        invoice = self._create_invoice_eg(
            partner_id=self.partner_a.id,
            invoice_line_ids=[
                {
                    "product_id": self.product_a.id,
                    "name": "x" * 500,
                    "price_unit": 100.0,
                    "product_uom_id": self.env.ref("uom.product_uom_unit").id,
                    "tax_ids": [],
                },
            ],
        )
        invoice.action_post()
        self.assertEqual(invoice.state, "posted")

    def test_11_eta_codes_portal_url(self):
        for mode, expected_url in (
            ('production', 'https://invoicing.eta.gov.eg/codeusages'),
            ('preproduction', 'https://preprod.invoicing.eta.gov.eg/codeusages'),
        ):
            with self.subTest(mode=mode):
                self.env.company.l10n_eg_edi_api_mode = mode
                expected_action = {
                    'type': 'ir.actions.act_url',
                    'url': expected_url,
                    'target': 'new',
                }
                self.assertEqual(self.product_a.action_open_eta_codes_portal(), expected_action)
                self.assertEqual(self.product_a.product_tmpl_id.action_open_eta_codes_portal(), expected_action)

    def test_12_debit_note_document_type(self):
        invoice = self._create_invoice_eg(
            partner_id=self.partner_a.id,
            invoice_line_ids=[
                {
                    'product_id': self.product_a.id,
                    'price_unit': 100.0,
                    'quantity': 1.0,
                    'product_uom_id': self.env.ref('uom.product_uom_unit').id,
                    'tax_ids': [Command.set(self.env.ref(f'account.{self.env.company.id}_eg_standard_sale_14').ids)],
                },
            ],
        )
        invoice.action_post()
        debit_note = self._create_debit_note(invoice, post=True, reason='Price correction')

        self.assertEqual(invoice._generate_l10n_eg_edi_json(is_demo=True)['documentType'], 'i')
        self.assertEqual(debit_note._generate_l10n_eg_edi_json(is_demo=True)['documentType'], 'd')

    def test_13_negative_lines_as_discounts(self):
        tax_14 = self.env.ref(f'account.{self.env.company.id}_eg_standard_sale_14')
        tax_exempt = self.env.ref(f'account.{self.env.company.id}_eg_exempt_sale')
        # No ETA code: negative lines are not sent as invoice lines.
        discount_product = self.env['product.product'].create({'name': 'Discount'})
        invoice = self._create_invoice_eg(
            partner_id=self.partner_a.id,
            invoice_line_ids=[
                {
                    'product_id': self.product_a.id,
                    'price_unit': 100.0,
                    'quantity': 2.0,
                    'product_uom_id': self.env.ref('uom.product_uom_unit').id,
                    'tax_ids': [Command.set(tax_14.ids)],
                },
                {
                    'product_id': self.product_b.id,
                    'price_unit': 200.0,
                    'quantity': 1.0,
                    'product_uom_id': self.env.ref('uom.product_uom_cm').id,
                    'tax_ids': [Command.set(tax_14.ids)],
                },
                {
                    'product_id': self.product_a.id,
                    'price_unit': -50.0,
                    'quantity': 1.0,
                    'product_uom_id': self.env.ref('uom.product_uom_unit').id,
                    'tax_ids': [Command.set(tax_14.ids)],
                },
                {
                    'product_id': discount_product.id,
                    'price_unit': -100.0,
                    'quantity': 1.0,
                    'tax_ids': [Command.set(tax_14.ids)],
                },
                {
                    'product_id': discount_product.id,
                    'price_unit': -30.0,
                    'quantity': 1.0,
                    'tax_ids': [Command.set(tax_exempt.ids)],
                },
            ],
        )
        invoice.action_post()

        alerts = self.create_send_and_print(invoice, default=True).alerts
        self.assertNotIn('eg_eta_edi_lines_without_product', alerts)
        # The -30 left over has no VAT, so extraDiscountAmount does not change the VAT sent.
        self.assertNotIn('eg_eta_edi_negative_lines_with_taxes', alerts)
        eta_json = invoice._generate_l10n_eg_edi_json(is_demo=True)
        # -50 goes on product_a, -100 is split over both 14% lines, and -30 exempt has no line with its taxes.
        self.assertEqual(
            [
                (line['itemCode'], line['salesTotal'], line['discount'], line['netTotal'], line['total'])
                for line in eta_json['invoiceLines']
            ],
            [
                ('1KGS1TEST', 200.0, {'rate': 0.0, 'amount': 92.86}, 107.14, 122.14),
                ('EG-EGS-TEST', 200.0, {'rate': 0.0, 'amount': 57.14}, 142.86, 162.86),
            ],
        )
        self.assertEqual(
            {
                key: eta_json[key]
                for key in (
                    'totalSalesAmount',
                    'totalDiscountAmount',
                    'netAmount',
                    'taxTotals',
                    'extraDiscountAmount',
                    'totalAmount',
                )
            },
            {
                'totalSalesAmount': 400.0,
                'totalDiscountAmount': 150.0,
                'netAmount': 250.0,
                'taxTotals': [{'taxType': 'T1', 'amount': 35.0}],
                'extraDiscountAmount': 30.0,
                'totalAmount': 255.0,
            },
        )

    def test_14_down_payment_deducted_before_taxes(self):
        self.ensure_installed('sale')
        self.env.user.group_ids += self.env.ref('sales_team.group_sale_salesman')

        sale_order = self.env['sale.order'].create({  # noqa: OLS03001
            'partner_id': self.partner_a.id,
            'order_line': [
                Command.create({
                    'product_id': self.product_a.id,
                    'price_unit': 1000.0,
                    'product_uom_qty': 1.0,
                    'tax_ids': [Command.set(self.env.ref(f'account.{self.env.company.id}_eg_standard_sale_14').ids)],
                }),
            ],
        })
        sale_order.action_confirm()
        context = {
            'active_model': 'sale.order',
            'active_ids': sale_order.ids,
            'active_id': sale_order.id,
            'default_journal_id': self.company_data['default_journal_sale'].id,
        }
        downpayment = self.env['sale.advance.payment.inv'].with_context(context).create({  # noqa: OLS03001
            'advance_payment_method': 'fixed',
            'fixed_amount': 114.0,
        })._create_invoices(sale_order)
        downpayment.invoice_date = '2022-03-15'
        downpayment.action_post()
        final_wizard = self.env['sale.advance.payment.inv'].with_context(context).create({})  # noqa: OLS03001
        final = final_wizard._create_invoices(sale_order)
        final.invoice_date = '2022-03-15'
        final.action_post()

        self.assertNotIn('eg_eta_edi_lines_without_product', self.create_send_and_print(final, default=True).alerts)
        eta_json = final._generate_l10n_eg_edi_json(is_demo=True)
        # The 100 down payment is deducted before taxes: the VAT is 14% of 900, not of 1000.
        self.assertEqual(
            [
                (line['itemCode'], line['salesTotal'], line['discount'], line['netTotal'], line['total'])
                for line in eta_json['invoiceLines']
            ],
            [('1KGS1TEST', 1000.0, {'rate': 0.0, 'amount': 100.0}, 900.0, 1026.0)],
        )
        self.assertEqual(
            {key: eta_json[key] for key in ('netAmount', 'taxTotals', 'extraDiscountAmount', 'totalAmount')},
            {
                'netAmount': 900.0,
                'taxTotals': [{'taxType': 'T1', 'amount': 126.0}],
                'extraDiscountAmount': 0.0,
                'totalAmount': 1026.0,
            },
        )

    def test_15_negative_quantity_and_price_sent_positive(self):
        tax_14 = self.env.ref(f'account.{self.env.company.id}_eg_standard_sale_14')
        invoice = self._create_invoice_eg(
            partner_id=self.partner_a.id,
            invoice_line_ids=[
                {
                    'product_id': self.product_a.id,
                    'price_unit': -100.0,
                    'quantity': -1.0,
                    'product_uom_id': self.env.ref('uom.product_uom_unit').id,
                    'tax_ids': [Command.set(tax_14.ids)],
                },
                {
                    'product_id': self.product_b.id,
                    'price_unit': -50.0,
                    'quantity': -1.0,
                    'discount': 100.0,
                    'product_uom_id': self.env.ref('uom.product_uom_cm').id,
                    'tax_ids': [Command.set(tax_14.ids)],
                },
            ],
        )
        invoice.action_post()

        eta_json = invoice._generate_l10n_eg_edi_json(is_demo=True)
        self.assertEqual(
            [
                (
                    line['quantity'],
                    line['unitValue']['amountEGP'],
                    line['salesTotal'],
                    line['discount'],
                    line['netTotal'],
                    line['total'],
                )
                for line in eta_json['invoiceLines']
            ],
            [
                (1.0, 100.0, 100.0, {'rate': 0.0, 'amount': 0.0}, 100.0, 114.0),
                (1.0, 50.0, 50.0, {'rate': 100.0, 'amount': 50.0}, 0.0, 0.0),
            ],
        )

    def test_16_returned_quantity_reduces_or_removes_line(self):
        tax_14 = self.env.ref(f'account.{self.env.company.id}_eg_standard_sale_14')
        invoice = self._create_invoice_eg(
            partner_id=self.partner_a.id,
            invoice_line_ids=[
                {
                    'product_id': self.product_a.id,
                    'price_unit': 100.0,
                    'quantity': 3.0,
                    'discount': 10.0,
                    'product_uom_id': self.env.ref('uom.product_uom_unit').id,
                    'tax_ids': [Command.set(tax_14.ids)],
                },
                {
                    'product_id': self.product_a.id,
                    'price_unit': 100.0,
                    'quantity': -1.0,
                    'discount': 10.0,
                    'product_uom_id': self.env.ref('uom.product_uom_unit').id,
                    'tax_ids': [Command.set(tax_14.ids)],
                },
                {
                    'product_id': self.product_b.id,
                    'price_unit': 200.0,
                    'quantity': 1.0,
                    'product_uom_id': self.env.ref('uom.product_uom_cm').id,
                    'tax_ids': [Command.set(tax_14.ids)],
                },
                {
                    'product_id': self.product_b.id,
                    'price_unit': 200.0,
                    'quantity': -1.0,
                    'product_uom_id': self.env.ref('uom.product_uom_cm').id,
                    'tax_ids': [Command.set(tax_14.ids)],
                },
            ],
        )
        invoice.action_post()

        eta_json = invoice._generate_l10n_eg_edi_json(is_demo=True)
        self.assertEqual(
            [
                (
                    line['itemCode'],
                    line['quantity'],
                    line['unitValue']['amountEGP'],
                    line['salesTotal'],
                    line['discount'],
                    line['netTotal'],
                    line['total'],
                )
                for line in eta_json['invoiceLines']
            ],
            [('1KGS1TEST', 2.0, 100.0, 200.0, {'rate': 10.0, 'amount': 20.0}, 180.0, 205.2)],
        )
        self.assertEqual(
            {
                key: eta_json[key]
                for key in (
                    'totalSalesAmount',
                    'totalDiscountAmount',
                    'netAmount',
                    'taxTotals',
                    'extraDiscountAmount',
                    'totalAmount',
                )
            },
            {
                'totalSalesAmount': 200.0,
                'totalDiscountAmount': 20.0,
                'netAmount': 180.0,
                'taxTotals': [{'taxType': 'T1', 'amount': 25.2}],
                'extraDiscountAmount': 0.0,
                'totalAmount': 205.2,
            },
        )

    def test_17_final_invoice_switched_to_credit_note(self):
        self.ensure_installed('sale')
        self.env.user.group_ids += self.env.ref('sales_team.group_sale_salesman')

        sale_order = self.env['sale.order'].create({  # noqa: OLS03001
            'partner_id': self.partner_a.id,
            'order_line': [
                Command.create({
                    'product_id': self.product_a.id,
                    'price_unit': 1000.0,
                    'product_uom_qty': 10.0,
                    'tax_ids': [Command.set(self.env.ref(f'account.{self.env.company.id}_eg_standard_sale_14').ids)],
                }),
            ],
        })
        self.env['sale.order.discount'].create({  # noqa: OLS03001
            'sale_order_id': sale_order.id,
            'discount_type': 'so_discount',
            'discount_percentage': 0.5,
        }).action_apply_discount()
        sale_order.action_confirm()
        context = {
            'active_model': 'sale.order',
            'active_ids': sale_order.ids,
            'active_id': sale_order.id,
            'default_journal_id': self.company_data['default_journal_sale'].id,
        }
        downpayment = self.env['sale.advance.payment.inv'].with_context(context).create({  # noqa: OLS03001
            'advance_payment_method': 'percentage',
            'amount': 50.0,
        })._create_invoices(sale_order)
        downpayment.invoice_date = '2022-03-15'
        downpayment.action_post()
        # Invoice 3 of the 10 units: the down payment is then larger, so the final invoice becomes a credit note.
        sale_order.order_line.filtered(lambda line: line.product_id == self.product_a).product_uom_qty = 3.0
        final_wizard = self.env['sale.advance.payment.inv'].with_context(context).create({})  # noqa: OLS03001
        credit_note = final_wizard._create_invoices(sale_order)
        credit_note.invoice_date = '2022-03-15'
        credit_note.action_post()
        self.assertEqual(credit_note.move_type, 'out_refund')

        # The sale discount line is positive on a credit note: it stays a line instead of being split as a discount.
        eta_json = credit_note._generate_l10n_eg_edi_json(is_demo=True)
        self.assertEqual(
            [
                (line['salesTotal'], line['discount'], line['netTotal'], line['total'])
                for line in eta_json['invoiceLines']
            ],
            [
                (5000.0, {'rate': 0.0, 'amount': 2000.0}, 3000.0, 3420.0),
                (2500.0, {'rate': 0.0, 'amount': 1000.0}, 1500.0, 1710.0),
            ],
        )
        self.assertEqual(
            {key: eta_json[key] for key in ('netAmount', 'taxTotals', 'extraDiscountAmount', 'totalAmount')},
            {
                'netAmount': 4500.0,
                'taxTotals': [{'taxType': 'T1', 'amount': 630.0}],
                'extraDiscountAmount': 0.0,
                'totalAmount': 5130.0,
            },
        )
        # The down payment line has no product, so Odoo blocks the sending instead of ETA rejecting it.
        self.assertIn('eg_eta_edi_lines_without_product', self.create_send_and_print(credit_note, default=True).alerts)

    def test_18_negative_line_exceeding_its_product(self):
        tax_14 = self.env.ref(f'account.{self.env.company.id}_eg_standard_sale_14')
        invoice = self._create_invoice_eg(
            partner_id=self.partner_a.id,
            invoice_line_ids=[
                {
                    'product_id': self.product_a.id,
                    'price_unit': 100.0,
                    'quantity': 1.0,
                    'product_uom_id': self.env.ref('uom.product_uom_unit').id,
                    'tax_ids': [Command.set(tax_14.ids)],
                },
                {
                    'product_id': self.product_a.id,
                    'price_unit': -150.0,
                    'quantity': 1.0,
                    'product_uom_id': self.env.ref('uom.product_uom_unit').id,
                    'tax_ids': [Command.set(tax_14.ids)],
                },
                {
                    'product_id': self.product_b.id,
                    'price_unit': 200.0,
                    'quantity': 1.0,
                    'discount': 50.0,
                    'product_uom_id': self.env.ref('uom.product_uom_cm').id,
                    'tax_ids': [Command.set(tax_14.ids)],
                },
            ],
        )
        invoice.action_post()

        # The -150 is more than its product_a line: it is split over every 14% line, rate 0 despite the 50% discount.
        eta_json = invoice._generate_l10n_eg_edi_json(is_demo=True)
        self.assertEqual(
            [
                (line['itemCode'], line['salesTotal'], line['discount'], line['netTotal'], line['total'])
                for line in eta_json['invoiceLines']
            ],
            [
                ('1KGS1TEST', 100.0, {'rate': 0.0, 'amount': 75.0}, 25.0, 28.5),
                ('EG-EGS-TEST', 200.0, {'rate': 0.0, 'amount': 175.0}, 25.0, 28.5),
            ],
        )
        self.assertEqual(
            {key: eta_json[key] for key in ('netAmount', 'taxTotals', 'extraDiscountAmount', 'totalAmount')},
            {
                'netAmount': 50.0,
                'taxTotals': [{'taxType': 'T1', 'amount': 7.0}],
                'extraDiscountAmount': 0.0,
                'totalAmount': 57.0,
            },
        )

    def test_19_return_larger_than_its_line(self):
        tax_14 = self.env.ref(f'account.{self.env.company.id}_eg_standard_sale_14')
        invoice = self._create_invoice_eg(
            partner_id=self.partner_a.id,
            invoice_line_ids=[
                {
                    'product_id': self.product_a.id,
                    'price_unit': 100.0,
                    'quantity': 3.0,
                    'product_uom_id': self.env.ref('uom.product_uom_unit').id,
                    'tax_ids': [Command.set(tax_14.ids)],
                },
                {
                    'product_id': self.product_a.id,
                    'price_unit': 100.0,
                    'quantity': -5.0,
                    'product_uom_id': self.env.ref('uom.product_uom_unit').id,
                    'tax_ids': [Command.set(tax_14.ids)],
                },
                {
                    'product_id': self.product_b.id,
                    'price_unit': 1000.0,
                    'quantity': 1.0,
                    'product_uom_id': self.env.ref('uom.product_uom_cm').id,
                    'tax_ids': [Command.set(tax_14.ids)],
                },
            ],
        )
        invoice.action_post()

        # The 2 units returned beyond the 3 sold are split as a discount on product_b.
        eta_json = invoice._generate_l10n_eg_edi_json(is_demo=True)
        self.assertEqual(
            [
                (line['itemCode'], line['salesTotal'], line['discount'], line['netTotal'], line['total'])
                for line in eta_json['invoiceLines']
            ],
            [('EG-EGS-TEST', 1000.0, {'rate': 0.0, 'amount': 200.0}, 800.0, 912.0)],
        )
        self.assertEqual(
            {key: eta_json[key] for key in ('netAmount', 'taxTotals', 'extraDiscountAmount', 'totalAmount')},
            {
                'netAmount': 800.0,
                'taxTotals': [{'taxType': 'T1', 'amount': 112.0}],
                'extraDiscountAmount': 0.0,
                'totalAmount': 912.0,
            },
        )

    def test_20_negative_line_left_over_with_taxes_blocked(self):
        tax_14 = self.env.ref(f'account.{self.env.company.id}_eg_standard_sale_14')
        tax_exempt = self.env.ref(f'account.{self.env.company.id}_eg_exempt_sale')
        invoice = self._create_invoice_eg(
            partner_id=self.partner_a.id,
            invoice_line_ids=[
                {
                    'product_id': self.product_a.id,
                    'price_unit': 200.0,
                    'quantity': 1.0,
                    'product_uom_id': self.env.ref('uom.product_uom_unit').id,
                    'tax_ids': [Command.set(tax_exempt.ids)],
                },
                {
                    'product_id': self.product_b.id,
                    'price_unit': -50.0,
                    'quantity': 1.0,
                    'product_uom_id': self.env.ref('uom.product_uom_cm').id,
                    'tax_ids': [Command.set(tax_14.ids)],
                },
            ],
        )
        invoice.action_post()

        # No line carries the 14% of the -50: in extraDiscountAmount, its -7 of VAT would not reach ETA.
        self.assertIn('eg_eta_edi_negative_lines_with_taxes', self.create_send_and_print(invoice, default=True).alerts)

    def test_21_export_weight_follows_sent_quantity(self):
        tax_exempt = self.env.ref(f'account.{self.env.company.id}_eg_exempt_sale')
        product_without_weight = self.env['product.product'].create({
            'name': 'product_without_weight',
            'type': 'consu',
            'weight': 0.0,
        })
        invoice = self._create_invoice_eg(
            partner_id=self.partner_b.id,
            invoice_line_ids=[
                {
                    'product_id': self.product_a.id,
                    'price_unit': 100.0,
                    'quantity': 3.0,
                    'product_uom_id': self.env.ref('uom.product_uom_unit').id,
                    'tax_ids': [Command.set(tax_exempt.ids)],
                },
                {
                    'product_id': self.product_a.id,
                    'price_unit': 100.0,
                    'quantity': -1.0,
                    'product_uom_id': self.env.ref('uom.product_uom_unit').id,
                    'tax_ids': [Command.set(tax_exempt.ids)],
                },
                {
                    'product_id': self.product_b.id,
                    'price_unit': -50.0,
                    'quantity': -1.0,
                    'product_uom_id': self.env.ref('uom.product_uom_cm').id,
                    'tax_ids': [Command.set(tax_exempt.ids)],
                },
                {
                    'product_id': product_without_weight.id,
                    'price_unit': -10.0,
                    'quantity': 1.0,
                    'tax_ids': [Command.set(tax_exempt.ids)],
                },
            ],
        )
        invoice.action_post()

        eta_json = invoice._generate_l10n_eg_edi_json(is_demo=True)
        self.assertEqual(
            [(line['itemCode'], line['quantity'], line['weightQuantity']) for line in eta_json['invoiceLines']],
            [('1KGS1TEST', 2.0, 0.2), ('EG-EGS-TEST', 1.0, 0.1)],
        )
        # The negative line is deducted from the others, not declared: its product needs no weight.
        alerts = self.create_send_and_print(invoice, default=True).alerts
        self.assertNotIn('eg_eta_edi_export_products_with_invalid_weight', alerts)

    def _post_sign_and_send_invoice_eg(self, partner, price_unit, currency=None, **kwargs):
        invoice = self._create_invoice_eg(
            **kwargs,
            currency_id=(currency or self.env.company.currency_id).id,
            partner_id=partner.id,
            invoice_line_ids=[
                {
                    'product_id': self.product_a.id,
                    'price_unit': price_unit,
                    'product_uom_id': self.env.ref('uom.product_uom_unit').id,
                    'tax_ids': [Command.set(self.env.ref(f'account.{self.env.company.id}_eg_standard_sale_14').ids)],
                },
            ],
        )
        invoice.action_post()
        with freeze_time(self.frozen_today), patch(
            'odoo.addons.l10n_eg_edi_eta.models.account_move.AccountMove.action_post_sign_invoices',
            new=mocked_action_sign_invoices,
        ), patch(
            'odoo.addons.l10n_eg_edi_eta.lib.eta_client.ETAClient.get_access_token',
            new=mocked_get_access_token,
        ), patch(
            'odoo.addons.l10n_eg_edi_eta.lib.eta_client.ETAClient.submit_invoices',
            new=mocked_submit_invoices,
        ):
            invoice.action_post_sign_invoices()
            self.create_send_and_print(invoice, default=True).action_send_and_print()
        return invoice

    def _get_receiver(self, invoice):
        return json.loads(invoice.l10n_eg_eta_json_doc_file.content)['request']['receiver']

    def test_22_individual_below_invoicing_threshold(self):
        """An individual buyer below the invoicing threshold is sent with its type only, without any check."""
        individual = self.env['res.partner'].create({
            'name': 'Individual',
            'country_id': self.env.ref('base.eg').id,
        })
        invoice = self._post_sign_and_send_invoice_eg(individual, 100.0)
        self.assertEqual(self._get_receiver(invoice), {'name': 'Individual', 'type': 'P'})

        # A buyer without a country counts as Egyptian, not as an export
        walk_in = self.env['res.partner'].create({'name': 'Walk-in'})
        invoice = self._post_sign_and_send_invoice_eg(walk_in, 100.0)
        eta_request = json.loads(invoice.l10n_eg_eta_json_doc_file.content)['request']
        self.assertEqual(eta_request['documentType'], 'i')
        self.assertEqual(eta_request['receiver'], {'name': 'Walk-in', 'type': 'P'})

        # A complete address is still sent
        individual.write({
            'city': 'Iswan',
            'state_id': self.env.ref('base.state_eg_c').id,
            'l10n_eg_building_no': '12',
            'street': '12th dec. street',
        })
        invoice = self._post_sign_and_send_invoice_eg(individual, 100.0)
        self.assertEqual(
            self._get_receiver(invoice),
            {
                'address': {
                    'country': 'EG',
                    'governate': 'Cairo',
                    'regionCity': 'Iswan',
                    'street': '12th dec. street',
                    'buildingNumber': '12',
                    'postalCode': '',
                },
                'name': 'Individual',
                'type': 'P',
            },
        )

    def test_23_individual_above_invoicing_threshold(self):
        """An individual buyer above the invoicing threshold, converted in EGP, needs a valid National ID and a full address."""
        individual = self.env['res.partner'].create({
            'name': 'Individual',
            'country_id': self.env.ref('base.eg').id,
        })
        # 131,578.95 + 14% tax is exactly the threshold
        with self.assertRaisesRegex(UserError, "equal to or above 150,000.00 LE"):
            self._post_sign_and_send_invoice_eg(individual, 131578.95)

        individual.write({
            'city': 'Iswan',
            'street': '12th dec. street',
        })
        individual._set_additional_identifier('EG_NIN', '29001011234567')
        with self.assertRaisesRegex(UserError, "Please fill in the address details"):
            self._post_sign_and_send_invoice_eg(individual, 150000.0)

        individual.write({
            'state_id': self.env.ref('base.state_eg_c').id,
            'l10n_eg_building_no': '12',
        })
        individual._set_additional_identifier('EG_NIN', '12345')
        with self.assertRaisesRegex(UserError, "National ID of the following partners must be 14 digits"):
            self._post_sign_and_send_invoice_eg(individual, 150000.0)

        individual._set_additional_identifier('EG_NIN', '29001011234567')
        # 30,000 AED + 14% tax is above the threshold once converted in EGP
        invoice = self._post_sign_and_send_invoice_eg(individual, 30000.0, currency=self.currency_aed_id)
        self.assertEqual(
            self._get_receiver(invoice),
            {
                'address': {
                    'country': 'EG',
                    'governate': 'Cairo',
                    'regionCity': 'Iswan',
                    'street': '12th dec. street',
                    'buildingNumber': '12',
                    'postalCode': '',
                },
                'name': 'Individual',
                'type': 'P',
                'id': '29001011234567',
            },
        )

        # A credit note identifies the buyer as its original invoice did, whatever its own amount
        credit_note = self._post_sign_and_send_invoice_eg(
            individual, 100.0, currency=self.currency_aed_id, move_type='out_refund', reversed_entry_id=invoice.id,
        )
        self.assertEqual(self._get_receiver(credit_note), self._get_receiver(invoice))

        # An unnamed invoice address uses the person's name and its own National ID, which is not synced
        invoice_address = self.env['res.partner'].create({
            'type': 'invoice',
            'parent_id': individual.id,
            'country_id': self.env.ref('base.eg').id,
            'city': 'Giza',
            'state_id': self.env.ref('base.state_eg_gz').id,
            'street': 'Pyramids street',
        })
        invoice_address._set_additional_identifier('EG_NIN', '29001011234568')
        invoice = self._post_sign_and_send_invoice_eg(invoice_address, 150000.0)
        self.assertEqual(
            self._get_receiver(invoice),
            {
                'address': {
                    'country': 'EG',
                    'governate': 'Giza',
                    'regionCity': 'Giza',
                    'street': 'Pyramids street',
                    'buildingNumber': '12',
                    'postalCode': '',
                },
                'name': 'Individual',
                'type': 'P',
                'id': '29001011234568',
            },
        )

    def test_24_invoice_title_and_not_legal_banner(self):
        """The title depends on the buyer having a VAT; only an invoice accepted by ETA drops the not legal banner."""
        individual = self.env['res.partner'].create({
            'name': 'Individual',
            'country_id': self.env.ref('base.eg').id,
        })
        accepted_invoice = self._post_sign_and_send_invoice_eg(self.partner_a, 100.0)
        self.assertEqual(accepted_invoice.l10n_eg_edi_submission_state, 'accepted')
        not_sent_invoice = self._create_invoice_eg(
            partner_id=individual.id,
            invoice_line_ids=[{'product_id': self.product_a.id, 'price_unit': 100.0, 'tax_ids': []}],
        )
        not_sent_invoice.action_post()

        for invoice, expected_texts, unexpected_texts in (
            (
                not_sent_invoice,
                ('Simplified Tax Invoice', 'THIS IS NOT A LEGAL DOCUMENT', 'هذا المستند ليس مستندا قانونيا'),
                (),
            ),
            (
                accepted_invoice,
                ('Tax Invoice',),
                ('Simplified Tax Invoice', 'THIS IS NOT A LEGAL DOCUMENT'),
            ),
        ):
            with self.subTest(invoice=invoice.name):
                html = self.env['ir.actions.report']._render_qweb_html('account.account_invoices', invoice.ids)[0].decode()
                for text in expected_texts:
                    self.assertIn(text, html)
                for text in unexpected_texts:
                    self.assertNotIn(text, html)

        # A debit note keeps its own title
        debit_note = self._create_debit_note(accepted_invoice, post=True, reason='Price correction')
        html = self.env['ir.actions.report']._render_qweb_html('account.account_invoices', debit_note.ids)[0].decode()
        self.assertIn('Debit Note', html)
        self.assertNotIn('Tax Invoice', html)
