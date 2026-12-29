# Part of Odoo. See LICENSE file for full copyright and licensing details.
import requests

from odoo.tests import tagged
from odoo.tools.zeep.exceptions import Fault

from odoo.addons.l10n_kr_edi_barobill.utils import BAROBILL_URLS, call_barobill_api

from .common import BAROBILL_NOT_FOUND, TestL10nKrEdiCommon


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestL10nKrEdiBarobillApi(TestL10nKrEdiCommon):

    def test_call_barobill_api(self):
        with self._patch_barobill({'GetTaxInvoiceStatesEX': 1}) as calls:
            result, error = call_barobill_api(self.company, 'TI', 'GetTaxInvoiceStatesEX', MgtKeyList={'string': ['MGT1']})

        self.assertEqual((result, error), (1, None))
        self.assertEqual(self.barobill_wsdl_urls, [f"{BAROBILL_URLS['production']}/TI.asmx?WSDL"])
        self.assertEqual(calls, [('GetTaxInvoiceStatesEX', {
            'CERTKEY': 'certificate_key',
            'CorpNum': '2208105670',
            'MgtKeyList': {'string': ['MGT1']},
        })])

        self.company.l10n_kr_edi_staging_mode = True
        with self._patch_barobill({'GetCashBillStates': 1}):
            call_barobill_api(self.company, 'CASHBILL', 'GetCashBillStates')

        self.assertEqual(self.barobill_wsdl_urls, [f"{BAROBILL_URLS['staging']}/CASHBILL.asmx?WSDL"])

    def test_call_barobill_api_results(self):
        known_error = "Barobill error -10002: The certificate key is not valid."
        unknown_error = "Barobill error -10002. Check the Barobill settings."
        for name, result, error_message, expected_error in (
            ("positive code", 1, None, None),
            ("print URL", 'https://ws.baroservice.com/print', None, None),
            ("issued state", [self._tax_invoice_status()], None, None),
            ("not found state", [self._tax_invoice_status(BAROBILL_NOT_FOUND)], None, None),
            ("several states", [self._tax_invoice_status(-10002), self._tax_invoice_status()], None, None),
            ("negative code", -10002, "The certificate key is not valid.", known_error),
            ("negative code as text", '-10002', "The certificate key is not valid.", known_error),
            ("negative state", [self._tax_invoice_status(-10002)], "The certificate key is not valid.", known_error),
            ("error code as message", -10002, '-10002', unknown_error),
            ("empty message", -10002, '', unknown_error),
        ):
            with self.subTest(name=name), self._patch_barobill({'Operation': result, 'GetErrString': error_message}) as calls:
                response, error = call_barobill_api(self.company, 'TI', 'Operation')
                self.assertIs(response, result)
                self.assertEqual(error, expected_error)
                if expected_error:
                    self.assertEqual(calls[1], ('GetErrString', {'CERTKEY': 'certificate_key', 'ErrCode': -10002}))
                else:
                    self.assertEqual(len(calls), 1)

    def test_call_barobill_api_unreachable(self):
        for exception in (requests.exceptions.ConnectTimeout("Connection timed out"), Fault("Server was unable to process request")):
            with self.subTest(exception=exception), self._patch_barobill({'Operation': exception}):
                self.assertEqual(
                    call_barobill_api(self.company, 'TI', 'Operation'),
                    (None, f"Could not reach Barobill: {exception}"),
                )
