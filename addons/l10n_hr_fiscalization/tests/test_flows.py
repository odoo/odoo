from datetime import timedelta
from unittest.mock import patch

import requests
from freezegun import freeze_time
from lxml import etree

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import tagged
from odoo.tools import mute_logger

from odoo.addons.account.tests.common import PatchRequestsMixin
from odoo.addons.l10n_hr_fiscalization.tests.test_common import TestL10nHrFiscalizationCommon


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestHrFiscalizationFlowsMocked(TestL10nHrFiscalizationCommon, PatchRequestsMixin):

    def assertRequestsEqual(self, actual_request, expected_request):
        """Override so that the signed XML documents are compared with `assertXmlTreeEqual`,
        to benefit from ___ignore___, and so that `verify` is not compared: it is a
        temporary CA bundle file with a random name.
        """
        super().assertRequestsEqual(
            {**actual_request, 'data': None, 'verify': None},
            {**expected_request, 'data': None, 'verify': None},
        )
        self.assertXmlTreeEqual(
            etree.fromstring(actual_request['data']),
            etree.fromstring(expected_request['data']),
        )

    # -------------------------------------------------------------------------
    # Helpers
    # -------------------------------------------------------------------------

    def _build_request(self, request_file):
        return {
            'method': 'post',
            'url': 'https://cistest.apis-it.hr:8449/FiskalizacijaServiceTest',
            'data': self._read_test_file(f'flows/{request_file}'),
            'json': None,
            'headers': {'Content-Type': 'text/xml; charset=UTF-8', 'SOAPAction': ''},
            'timeout': 60,
            'verify': None,
        }

    def _build_response(self, status_code, response_file):
        response = requests.Response()
        response.status_code = status_code
        response.reason = 'OK' if status_code == 200 else 'Internal Server Error'
        response._content = self._read_test_file(f'flows/{response_file}')
        return response

    def _fiscalize(self, invoice):
        with self.assertRequests([(
            self._build_request('out_invoice.xml'),
            self._build_response(200, 'out_invoice_response.xml'),
        )]):
            invoice.l10n_hr_fiscalize_invoice()

    def _fiscalize_expect_error(self, invoice, response, expected_regex, request_file='out_invoice.xml'):
        """Like ``assertRaisesRegex``, but without its savepoint: the error state that
        ``l10n_hr_fiscalize_invoice`` writes before raising is kept and can be checked.
        """
        with self.assertRequests([(self._build_request(request_file), response)]):
            try:
                invoice.l10n_hr_fiscalize_invoice()
            except UserError as e:
                self.assertRegex(str(e), expected_regex)
            else:
                self.fail("UserError not raised")

    def _get_alerts(self, invoice, extra_edis):
        send = self.env['account.move.send']
        moves_data = {invoice: {
            **send._get_default_sending_settings(invoice),
            'sending_methods': [],
            'extra_edis': extra_edis,
        }}
        return send._get_alerts(invoice, moves_data)

    # -------------------------------------------------------------------------
    # Fiscalization flow
    # -------------------------------------------------------------------------

    def test_fiscalize_invoice(self):
        invoice = self._create_invoice()
        self._fiscalize(invoice)

        self.assertRecordValues(
            invoice,
            [{
                'l10n_hr_fiscalization_status': '0',
                'l10n_hr_fiscalization_jir': '8a3f2c1e-5b4d-4f6a-9e7c-2d1b0a9f8e7d',
                'l10n_hr_fiscalization_zki': '4d6acec35342e869883f88837381b763',
                'l10n_hr_fiscalization_error': False,
                'l10n_hr_invoice_sending_time': fields.Datetime.now(),
                'l10n_hr_old_payment_method_type': 'G',
            }],
        )

        with self.assertRequests([(
            self._build_request('status_check.xml'),
            self._build_response(200, 'status_check_response.xml'),
        )]):
            action = invoice.action_check_fiscalization_status()
        self.assertEqual(action['params']['type'], 'success')

        with self.assertRaisesRegex(UserError, 'already been fiscalized'), self.assertRequests([]):
            invoice.l10n_hr_fiscalize_invoice()

    def test_change_payment_method(self):
        invoice = self._create_invoice()
        self._fiscalize(invoice)

        invoice.l10n_hr_payment_method_type = 'K'
        with self.assertRequests([(
            self._build_request('payment_method_change.xml'),
            self._build_response(200, 'payment_method_change_response.xml'),
        )]):
            invoice.l10n_hr_fiscalize_invoice()

        self.assertRecordValues(
            invoice,
            [{
                'l10n_hr_fiscalization_jir': '8a3f2c1e-5b4d-4f6a-9e7c-2d1b0a9f8e7d',
                'l10n_hr_old_payment_method_type': 'K',
                'l10n_hr_fiscalization_payment_method_change_date': fields.Datetime.now(),
            }],
        )

        # 2. The next day, the module refuses before sending anything
        invoice.l10n_hr_payment_method_type = 'G'
        with (
            freeze_time('2026-06-16 08:00:00'),
            self.assertRaisesRegex(UserError, 'same day'),
            self.assertRequests([]),
        ):
            invoice.l10n_hr_fiscalize_invoice()

    @mute_logger('odoo.addons.l10n_hr_fiscalization.models.account_move')
    def test_change_payment_method_error(self):
        invoice = self._create_invoice()
        self._fiscalize(invoice)

        invoice.l10n_hr_payment_method_type = 'K'
        self._fiscalize_expect_error(
            invoice,
            self._build_response(500, 'payment_method_change_response_s007.xml'),
            's007',
            request_file='payment_method_change.xml',
        )
        # The CIS still holds the original payment method.
        self.assertRecordValues(invoice, [{
            'l10n_hr_fiscalization_status': '0',
            'l10n_hr_fiscalization_jir': '8a3f2c1e-5b4d-4f6a-9e7c-2d1b0a9f8e7d',
            'l10n_hr_old_payment_method_type': 'G',
            'l10n_hr_fiscalization_payment_method_change_date': False,
        }])

    # -------------------------------------------------------------------------
    # Errors
    # -------------------------------------------------------------------------

    @mute_logger('odoo.addons.l10n_hr_fiscalization.models.account_move')
    def test_fiscalize_invoice_error(self):
        for status_code, response_file, message in (
            (500, 'out_invoice_response_s004.xml', r's004 - Neispravan digitalni potpis'),
            # All the errors are reported, not only the first one.
            (500, 'out_invoice_response_s013.xml', r's013 - .*; 176 - Issue date is more than 30 days'),
            # HTTP 200 without a JIR is a failure too.
            (200, 'out_invoice_response_s013.xml', r's013 - .*; 176 - Issue date is more than 30 days'),
        ):
            with self.subTest(status_code=status_code, response_file=response_file):
                invoice = self._create_invoice()
                self._fiscalize_expect_error(invoice, self._build_response(status_code, response_file), message)
                self.assertRecordValues(invoice, [{
                    'l10n_hr_fiscalization_status': '1',
                    'l10n_hr_fiscalization_jir': False,
                }])
                self.assertRegex(invoice.l10n_hr_fiscalization_error, message)

    @mute_logger('odoo.addons.l10n_hr_fiscalization.models.account_move')
    def test_fiscalize_invoice_retry_after_system_error(self):
        invoice = self._create_invoice()
        # Request 1: CIS system error
        self._fiscalize_expect_error(invoice, self._build_response(500, 'out_invoice_response_s006.xml'), 's006')
        self.assertRecordValues(invoice, [{'l10n_hr_fiscalization_status': '1', 'l10n_hr_fiscalization_jir': False}])
        self.assertIn('s006', invoice.l10n_hr_fiscalization_error)

        # Request 2: same invoice, accepted
        self._fiscalize(invoice)
        self.assertRecordValues(invoice, [{
            'l10n_hr_fiscalization_status': '0',
            'l10n_hr_fiscalization_jir': '8a3f2c1e-5b4d-4f6a-9e7c-2d1b0a9f8e7d',
            'l10n_hr_fiscalization_error': False,
        }])

    def test_fiscalize_invoice_certificate_errors(self):
        """A missing or not yet valid certificate is refused before anything is sent."""
        invoice = self._create_invoice()
        certificate = self.env.company.l10n_hr_fiscalization_certificate
        with (
            freeze_time(certificate.date_start - timedelta(days=1)),
            self.assertRaisesRegex(UserError, 'not valid yet'),
            self.assertRequests([]),
        ):
            invoice.l10n_hr_fiscalize_invoice()

        self.env.company.l10n_hr_fiscalization_certificate = False
        with self.assertRaisesRegex(UserError, 'Fiscalization RDC Certificate'), self.assertRequests([]):
            invoice.l10n_hr_fiscalize_invoice()

    @mute_logger('odoo.addons.l10n_hr_fiscalization.models.account_move')
    def test_check_fiscalization_status_error(self):
        invoice = self._create_invoice()
        self._fiscalize(invoice)

        mismatch_response = self._build_response(200, 'status_check_response.xml')
        mismatch_response._content = (
            mismatch_response._content
            .replace(b'v100', b'v101')
            .replace('Podaci su istovjetni.'.encode(), b'Test mismatch')
        )
        for response, message in (
            (mismatch_response, 'v101: Test mismatch'),
            # A response without ProvjeraOdgovor
            (self._build_response(200, 'out_invoice_response.xml'), 'Unknown error'),
            (self._build_response(500, 'out_invoice_response_s004.xml'), 'HTTP Error: 500'),
        ):
            with self.subTest(message=message), self.assertRequests([(self._build_request('status_check.xml'), response)]):
                action = invoice.action_check_fiscalization_status()
                self.assertEqual(action['params']['type'], 'danger')
                self.assertIn(message, action['params']['message'])

    @mute_logger('odoo.addons.l10n_hr_fiscalization.models.account_move')
    def test_fiscalize_invoice_timeout(self):
        invoice = self._create_invoice()
        with (
            self.assertRaisesRegex(UserError, 'timed out'),
            patch.object(
                requests.Session,
                'request',
                side_effect=requests.exceptions.ReadTimeout('Read timed out.'),
            ),
        ):
            invoice.l10n_hr_fiscalize_invoice()

    # -------------------------------------------------------------------------
    # Send wizard
    # -------------------------------------------------------------------------

    def test_alert_fiscalization_missing(self):
        invoice = self._create_invoice()
        self.assertIn('l10n_hr_fiscalization_missing', self._get_alerts(invoice, []))
        self.assertNotIn('l10n_hr_fiscalization_missing', self._get_alerts(invoice, ['fiscalization']))

        # Not applicable: B2B paid to the transaction account
        invoice.l10n_hr_payment_method_type = 'T'
        invoice.partner_id.vat = 'HR01234567896'
        self.assertNotIn('l10n_hr_fiscalization_missing', self._get_alerts(invoice, []))

        # Already fiscalized
        invoice.l10n_hr_payment_method_type = 'G'
        invoice.partner_id.vat = False
        self._fiscalize(invoice)
        self.assertNotIn('l10n_hr_fiscalization_missing', self._get_alerts(invoice, []))

    def test_send_invoice_with_fiscalization(self):
        invoice = self._create_invoice()
        with self.assertRequests([(
            self._build_request('out_invoice.xml'),
            self._build_response(200, 'out_invoice_response.xml'),
        )]):
            self.env['account.move.send']._generate_and_send_invoices(
                invoice, sending_methods=[], extra_edis=['fiscalization'], invoice_edi_format=None,
            )
        self.assertRecordValues(invoice, [{
            'l10n_hr_fiscalization_status': '0',
            'l10n_hr_fiscalization_jir': '8a3f2c1e-5b4d-4f6a-9e7c-2d1b0a9f8e7d',
        }])
        self.assertTrue(invoice.invoice_pdf_report_file)

    def test_send_invoices_fiscalization_unexpected_error(self):
        """An unexpected error on one invoice is reported on it, and the batch goes on."""
        invoice_1 = self._create_invoice()
        invoice_2 = self._create_invoice()
        AccountMove = self.env.registry['account.move']
        prepare_request = AccountMove._l10n_hr_prepare_fiscalization_request

        def mock_prepare_request(move):
            if move == invoice_1:
                raise ValueError("Unexpected failure")
            return prepare_request(move)

        with (
            patch.object(AccountMove, '_l10n_hr_prepare_fiscalization_request', mock_prepare_request),
            self.assertRequests([(
                self._build_request('out_invoice.xml'),
                self._build_response(200, 'out_invoice_response.xml'),
            )]),
        ):
            self.env['account.move.send']._generate_and_send_invoices(
                invoice_1 | invoice_2, sending_methods=[], extra_edis=['fiscalization'], invoice_edi_format=None,
                allow_raising=False,
            )

        self.assertFalse(invoice_1.l10n_hr_fiscalization_jir)
        self.assertIn("Unexpected failure", invoice_1.message_ids[0].body)
        self.assertEqual(invoice_2.l10n_hr_fiscalization_jir, '8a3f2c1e-5b4d-4f6a-9e7c-2d1b0a9f8e7d')
