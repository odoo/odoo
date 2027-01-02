# Part of Odoo. See LICENSE file for full copyright and licensing details.

from unittest.mock import Mock, patch

from requests.exceptions import ConnectionError as RequestsConnectionError

from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase, new_test_user

DPOPAY_MODULE = 'odoo.addons.pos_dpopay.models.pos_payment_method'


@tagged('post_install', '-at_install')
class TestPosDpoPayPaymentMethod(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        common_field = {
            'type': 'bank',
            'payment_provider': 'dpopay',
            'dpopay_test_mode': True,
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

    def _patch_post(self, response_json=None, error=None):
        def mock_post(url, json=None, **kwargs):
            self.payload = json
            if error:
                raise error
            response = Mock(status_code=200)
            response.json.return_value = response_json or {'resultCode': '0'}
            return response
        return patch(f'{DPOPAY_MODULE}.requests.post', mock_post)

    def test_send_dpopay_request_sets_transaction_type(self):
        with self._patch_post():
            for payment_method, transaction_type in zip(self.payment_methods, ('pushPaymentSale', 'pushPaymentDpoMomoSale')):
                payment_method.send_dpopay_request({'amount': 100}, 'start-transaction')
                self.assertEqual(self.payload['transactionType'], transaction_type)

    def test_check_dpo_pay_terminal_button(self):
        payment_method = self.payment_methods[0]
        pos_user = new_test_user(self.env, login='dpopay_pos_user', groups='point_of_sale.group_pos_user')
        with self._patch_post({'displayText': 'NO TXN / SYSTEM IDLE'}):
            self.assertTrue(payment_method.get_dpopay_terminal_status()['ready'])
            self.assertEqual(payment_method.action_dpopay_test_terminal()['params']['type'], 'success')
            # PoS users need the status check for payments but must not run the manager-only Test action
            self.assertTrue(payment_method.with_user(pos_user).get_dpopay_terminal_status()['ready'])
            with self.assertRaises(AccessError):
                payment_method.with_user(pos_user).action_dpopay_test_terminal()

        with self._patch_post({'displayText': 'TXN IN PROGRESS'}):
            self.assertFalse(payment_method.get_dpopay_terminal_status()['ready'])
            with self.assertRaises(UserError):
                payment_method.action_dpopay_test_terminal()

        with self._patch_post(error=RequestsConnectionError('Connection refused')), self.assertLogs(DPOPAY_MODULE, 'WARNING'):
            response = payment_method.get_dpopay_terminal_status()
            self.assertEqual(response['errorMessage'], 'Connection refused')
            self.assertFalse(response['ready'])
            with self.assertRaises(UserError):
                payment_method.action_dpopay_test_terminal()
