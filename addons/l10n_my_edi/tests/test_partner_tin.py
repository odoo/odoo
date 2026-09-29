from unittest.mock import patch

from odoo.exceptions import UserError
from odoo.tests import tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon

CONTACT_PROXY_METHOD = 'odoo.addons.l10n_my_edi.models.account_edi_proxy_user.AccountEdiProxyClientUser._l10n_my_edi_contact_proxy'


@tagged('post_install_l10n', 'post_install', '-at_install')
class L10nMyEDITestPartnerTin(AccountTestInvoicingCommon):

    @classmethod
    @AccountTestInvoicingCommon.setup_country('my')
    def setUpClass(cls):
        super().setUpClass()

        cls.company_data['company'].write({
            'vat': 'C2584563200',
            'l10n_my_edi_mode': 'test',
            'l10n_my_identification_type': 'BRN',
            'l10n_my_identification_number': '202001234567',
        })
        cls.partner_my = cls.env['res.partner'].create({
            'name': 'Malaysian Partner',
            'country_id': cls.env.ref('base.my').id,
            'l10n_my_identification_type': 'BRN',
            'l10n_my_identification_number': '202001234568',
        })
        cls.partner_foreign = cls.env['res.partner'].create({
            'name': 'Foreign Partner',
            'country_id': cls.env.ref('base.us').id,
            'l10n_my_identification_type': 'PASSPORT',
            'l10n_my_identification_number': 'A00000001',
        })
        cls.partner_no_country = cls.env['res.partner'].create({
            'name': 'Partner Without Country',
            'l10n_my_identification_type': 'NRIC',
            'l10n_my_identification_number': '830503114923',
        })

        cls.proxy_user = cls.env['account_edi_proxy_client.user']._register_proxy_user(
            cls.company_data['company'], 'l10n_my_edi', 'demo',
        )
        cls.proxy_user.edi_mode = 'test'

    def _search_tin_mock(self, response):
        """ Return a mock of the proxy call answering `response` to the search_tin endpoint, and recording the calls made. """
        calls = []

        def mock(proxy_user, endpoint, params):
            if endpoint != 'api/l10n_my_edi/1/search_tin':
                raise UserError(f'Unexpected endpoint called during a test: {endpoint} with params {params}.')
            calls.append(params)
            return response

        return mock, calls

    def _action_search_tin(self, partner, response):
        mock, calls = self._search_tin_mock(response)
        with patch(CONTACT_PROXY_METHOD, new=mock):
            partner.action_search_tin()
        return calls

    def test_search_tin_malaysian_partner(self):
        """ For a Malaysian partner, the TIN found is set in the Tax ID field. """
        self.assertTrue(self.partner_my.l10n_my_edi_show_search_tin)

        calls = self._action_search_tin(self.partner_my, {'success': True, 'tin': 'C2584563201'})

        self.assertEqual(calls, [{'identification_values': {'id_type': 'BRN', 'id_val': '202001234568'}}])
        self.assertRecordValues(self.partner_my, [{
            'vat': 'C2584563201',
            'l10n_my_edi_malaysian_tin': False,
            'l10n_my_tin_validation_state': 'valid',
            'l10n_my_edi_show_search_tin': False,
        }])
        self.assertIn('TIN C2584563201 found on MyInvois and set as TIN.', self.partner_my.message_ids[0].body)

    def test_search_tin_foreign_partner(self):
        """ For a foreign partner, the TIN found is set in the Malaysian TIN field, and the Tax ID is left untouched. """
        self.partner_foreign.vat = '123456789'
        self.assertTrue(self.partner_foreign.l10n_my_edi_show_search_tin)

        calls = self._action_search_tin(self.partner_foreign, {'success': True, 'tin': 'IG12345678901'})

        self.assertEqual(calls, [{'identification_values': {'id_type': 'PASSPORT', 'id_val': 'A00000001'}}])
        self.assertRecordValues(self.partner_foreign, [{
            'vat': '123456789',
            'l10n_my_edi_malaysian_tin': 'IG12345678901',
            'l10n_my_tin_validation_state': 'valid',
            'l10n_my_edi_show_search_tin': False,
        }])
        self.assertEqual(self.partner_foreign._l10n_my_edi_get_tin_for_myinvois(), 'IG12345678901')
        self.assertIn('TIN IG12345678901 found on MyInvois and set as Malaysian TIN.', self.partner_foreign.message_ids[0].body)

    def test_search_tin_partner_without_country(self):
        """ A partner without country is treated as a Malaysian one: the TIN found is set in the Tax ID field. """
        self._action_search_tin(self.partner_no_country, {'success': True, 'tin': 'IG12345678902'})

        self.assertRecordValues(self.partner_no_country, [{
            'vat': 'IG12345678902',
            'l10n_my_edi_malaysian_tin': False,
            'l10n_my_tin_validation_state': 'valid',
        }])

    def test_search_tin_missing_identification(self):
        """ The search requires both the ID type and number; no request should be sent without them. """
        self.partner_my.l10n_my_identification_number = False
        mock, calls = self._search_tin_mock({'success': True, 'tin': 'C2584563201'})
        error_msg = 'In order to search for the TIN, you must provide the ID Number and Type.'

        with patch(CONTACT_PROXY_METHOD, new=mock), self.assertRaisesRegex(UserError, error_msg):
            self.partner_my.action_search_tin()
        self.assertFalse(calls)

    def test_search_tin_errors(self):
        """ Errors returned by the proxy are raised to the user with a meaningful message, and nothing is written on the partner. """
        for reference, expected_message in (
            ('multiple_tin_found', 'For the given ID Number and ID Type, multiple TINs were found.'),
            ('invalid_search_parameters', 'Either ID Number or ID Type is missing.'),
            ('tin_not_found', 'No TIN found for the ID Number and ID Type.'),
        ):
            with self.subTest(reference=reference), self.assertRaisesRegex(UserError, expected_message):
                self._action_search_tin(self.partner_my, {'error': {'reference': reference, 'data': {}}})

        self.assertRecordValues(self.partner_my, [{
            'vat': False,
            'l10n_my_edi_malaysian_tin': False,
            'l10n_my_tin_validation_state': False,
        }])

    def test_search_tin_unexpected_response(self):
        """ A response without TIN nor error raises an error to the user, and nothing is written on the partner. """
        with self.assertRaisesRegex(UserError, 'TIN search did not return a valid result.'):
            self._action_search_tin(self.partner_my, {'success': True})

        self.assertRecordValues(self.partner_my, [{
            'vat': False,
            'l10n_my_edi_malaysian_tin': False,
            'l10n_my_tin_validation_state': False,
        }])

    def test_show_search_tin(self):
        """ The search button is shown as long as no TIN is available for the partner, otherwise the validation is proposed. """
        # Malaysian partner: either the Tax ID or the Malaysian TIN hides the search.
        self.partner_my.vat = 'C2584563201'
        self.assertFalse(self.partner_my.l10n_my_edi_show_search_tin)
        self.partner_my.write({'vat': False, 'l10n_my_edi_malaysian_tin': 'C2584563201'})
        self.assertFalse(self.partner_my.l10n_my_edi_show_search_tin)

        # Partner without country: either the Tax ID or the Malaysian TIN hides the search.
        self.partner_no_country.vat = 'IG12345678902'
        self.assertFalse(self.partner_no_country.l10n_my_edi_show_search_tin)
        self.partner_no_country.write({'vat': False, 'l10n_my_edi_malaysian_tin': 'IG12345678902'})
        self.assertFalse(self.partner_no_country.l10n_my_edi_show_search_tin)

        # Foreign partner: the Tax ID is not a Malaysian TIN, only the Malaysian TIN hides the search.
        self.partner_foreign.vat = '123456789'
        self.assertTrue(self.partner_foreign.l10n_my_edi_show_search_tin)
        self.partner_foreign.l10n_my_edi_malaysian_tin = 'IG12345678901'
        self.assertFalse(self.partner_foreign.l10n_my_edi_show_search_tin)
