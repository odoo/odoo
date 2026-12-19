# Part of Odoo. See LICENSE file for full copyright and licensing details.

from unittest.mock import Mock, patch
from requests.exceptions import HTTPError, ReadTimeout

from odoo.tests import tagged
from odoo.tests.common import TransactionCase

from odoo.tools import mute_logger


@tagged('post_install', '-at_install')
class TestPosDpoPayPaymentMethod(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        common_field = {
            'use_payment_terminal': 'dpopay',
            'dpopay_test_mode': True,
            'dpopay_client_id': 'test_client_id',
            'dpopay_client_secret': 'test_client_secret',
            'dpopay_chain_id': 'DPO-DTM-Testing',
            'dpopay_mid': '123456789012',
            'dpopay_tid': 'TESTTID',
        }
        cls.payment_methods = cls.env['pos.payment.method'].create([
            {
                'name': 'DPO Pay Card',
                'dpopay_payment_mode': 'card',
                **common_field,
            },
            {
                'name': 'DPO Pay Mobile Money',
                'dpopay_payment_mode': 'momo',
                **common_field,
            },
        ])

    def _mock_post(self, url, json=None, **kwargs):
        self.payload = json
        response = Mock(status_code=200)
        response.json.return_value = {'resultCode': '0'}
        return response

    def test_send_dpopay_request_sets_transaction_type(self):
        with patch('odoo.addons.pos_dpopay.models.pos_payment_method.requests.post', self._mock_post):
            for payment_method, transaction_type in zip(self.payment_methods, ('pushPaymentSale', 'pushPaymentDpoMomoSale')):
                payment_method.send_dpopay_request({'amount': 100}, 'start-transaction')
                self.assertEqual(self.payload['transactionType'], transaction_type)

    def test_load_pos_data_fields_exposes_payment_mode_only(self):
        pos_config = self.env['pos.config'].search([], limit=1)
        loaded_fields = self.env['pos.payment.method']._load_pos_data_fields(pos_config)
        self.assertIn('dpopay_payment_mode', loaded_fields)
        self.assertNotIn('dpopay_client_secret', loaded_fields)
        self.assertNotIn('dpopay_bearer_token', loaded_fields)

    def test_401_unauthorized_regenerates_token_and_retries(self):
        momo_method = self.payment_methods[1]
        momo_method.dpopay_bearer_token = 'expired_token'

        resp_401 = Mock(status_code=401)
        resp_401.json.side_effect = ValueError('Empty body')

        resp_token = Mock(status_code=200)
        resp_token.json.return_value = {'access_token': 'refreshed_token_123'}

        resp_200 = Mock(status_code=200)
        resp_200.json.return_value = {'complete': True, 'success': True}

        with patch(
            'odoo.addons.pos_dpopay.models.pos_payment_method.requests.post',
            side_effect=[resp_401, resp_200],
        ) as mock_post, patch(
            'odoo.addons.pos_dpopay.models.pos_payment_method.requests.get',
            return_value=resp_token,
        ) as mock_get:
            res = momo_method.send_dpopay_request({'sourceId': 'Ninj12345678901'}, 'get-status')

        self.assertEqual(mock_get.call_count, 1)
        self.assertEqual(mock_post.call_count, 2)
        self.assertEqual(momo_method.dpopay_bearer_token, 'refreshed_token_123')
        self.assertEqual(mock_post.call_args_list[1].kwargs['headers']['Authorization'], 'Bearer refreshed_token_123')
        self.assertTrue(res.get('success'))

    @mute_logger('odoo.addons.pos_dpopay.models.pos_payment_method')
    def test_transient_and_non_transient_errors(self):
        momo_method = self.payment_methods[1]

        # 1. 403 Terminal not ready -> transient
        resp_403 = Mock(status_code=403)
        resp_403.json.return_value = {'errorCode': '403', 'errorMessage': 'Terminal not ready'}
        err_403 = HTTPError('403 Client Error: Forbidden', response=resp_403)

        with patch('odoo.addons.pos_dpopay.models.pos_payment_method.requests.post', side_effect=err_403):
            res_403 = momo_method.send_dpopay_request({'sourceId': 'Ninj12345678901'}, 'get-status')
        self.assertTrue(res_403.get('isTransient'))
        self.assertEqual(res_403.get('statusCode'), 403)
        self.assertIn('Please ensure the device is online', res_403.get('errorMessage', ''))

        # 2. 502 Bad Gateway with non-JSON HTML body -> safe fallback & transient
        resp_502 = Mock(status_code=502)
        resp_502.json.side_effect = ValueError('No JSON')
        err_502 = HTTPError('502 Server Error: Bad Gateway', response=resp_502)

        with patch('odoo.addons.pos_dpopay.models.pos_payment_method.requests.post', side_effect=err_502):
            res_502 = momo_method.send_dpopay_request({'sourceId': 'Ninj12345678901'}, 'get-status')
        self.assertTrue(res_502.get('isTransient'))
        self.assertEqual(res_502.get('statusCode'), 502)

        # 3. 400 Bad Request -> NOT transient
        resp_400 = Mock(status_code=400)
        resp_400.json.return_value = {'errorCode': '400', 'errorMessage': 'Bad Request'}
        err_400 = HTTPError('400 Client Error: Bad Request', response=resp_400)

        with patch('odoo.addons.pos_dpopay.models.pos_payment_method.requests.post', side_effect=err_400):
            res_400 = momo_method.send_dpopay_request({'sourceId': 'Ninj12345678901'}, 'get-status')
        self.assertFalse(res_400.get('isTransient'))
        self.assertEqual(res_400.get('statusCode'), 400)

        # 4. Network ReadTimeout -> transient
        with patch('odoo.addons.pos_dpopay.models.pos_payment_method.requests.post', side_effect=ReadTimeout('Read timed out')):
            res_timeout = momo_method.send_dpopay_request({'sourceId': 'Ninj12345678901'}, 'get-status')
        self.assertTrue(res_timeout.get('isTransient'))
        self.assertIn('Read timed out', res_timeout.get('errorMessage', ''))

    def test_get_result_handles_dict_and_string_datamap(self):
        momo_method = self.payment_methods[1]
        for data_map in ({'Phone Number': '254700000123'}, '{"Phone Number": "254700000123"}'):
            resp = Mock(status_code=200)
            resp.json.return_value = {'success': True, 'dataMap': data_map}
            with patch('odoo.addons.pos_dpopay.models.pos_payment_method.requests.post', return_value=resp):
                res = momo_method.send_dpopay_request({'sourceId': 'Ninj12345678901'}, 'get-result')
            self.assertTrue(res.get('success'))
