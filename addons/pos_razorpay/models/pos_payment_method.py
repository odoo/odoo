# Part of Odoo. See LICENSE file for full copyright and licensing details.

import time
import uuid

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError

from .razorpay_pos_request import RazorpayPosRequest


class PosPaymentMethod(models.Model):
    _inherit = 'pos.payment.method'

    razorpay_tid = fields.Char(string='Razorpay Device Serial No', help='Device Serial No \n ex: 7000012300')
    razorpay_allowed_payment_modes = fields.Selection(selection=[('all', 'All'), ('card', 'Card'), ('upi', 'UPI'), ('bharatqr', 'BHARATQR')], default='all', help='Choose allow payment mode: \n All/Card/UPI or QR')
    razorpay_username = fields.Char(string='Razorpay Username', help='Username(Device Login) \n ex: 1234500121')
    razorpay_api_key = fields.Char(string='Razorpay API Key', help='Used when connecting to Razorpay: https://razorpay.com/docs/payments/dashboard/account-settings/api-keys/', groups='point_of_sale.group_pos_manager')
    razorpay_test_mode = fields.Boolean(string='Razorpay Test Mode', default=False, help='Turn it on when in Test Mode')

    def _get_terminal_provider_selection(self):
        return super()._get_terminal_provider_selection() + [('razorpay', 'Razorpay')]

    def action_razorpay_test_credentials(self):
        """Test the username, API key and device serial number.

        No read-only endpoint validates the device (status and cancel answer the
        same for any serial number, and pay checks the amount before the device),
        so push a 1 INR payment request to the device and cancel it.
        """
        self.ensure_one()
        if not self.env.user.has_group('point_of_sale.group_pos_manager'):
            raise AccessError(self.env._('Only Point of Sale administrators can test the Razorpay credentials.'))
        razorpay = RazorpayPosRequest(self)
        body = razorpay._razorpay_get_payment_request_body(payment_mode=True)
        body.update({'amount': 1, 'externalRefNumber': f'odoo-test-{uuid.uuid4().hex[:16]}'})
        response = razorpay._call_razorpay(endpoint='pay', payload=body)
        error_msg = response.get('errorMessage') or self.env._('unknown error')
        if 'success' not in response:
            raise UserError(self.env._('Could not reach Razorpay! \n%(error)s', error=error_msg))
        if not response.get('success') or response.get('errorCode'):
            if response.get('realCode') == 'AUTH_FAILED':
                raise UserError(self.env._('It seems the Razorpay API key is incorrect! \n%(error)s', error=error_msg))
            raise UserError(self.env._(
                'It seems the Razorpay Device Serial Number is incorrect! \n%(error)s',
                error=error_msg,
            ))

        # Let the device receive the request first, an earlier cancel is lost
        time.sleep(5)
        cancel_result = self.razorpay_cancel_payment_request({'p2pRequestId': str(response.get('p2pRequestId'))})
        has_cancel_error = 'errorMessage' in cancel_result
        message = (
            self.env._('Credentials are valid, but the test request of ₹1.00 could not be cancelled automatically. Please cancel it from the device')
            if has_cancel_error
            else self.env._('Credentials are valid! A test request was sent to the device and cancelled.')
        )
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'type': 'warning' if has_cancel_error else 'success',
                'message': message,
            },
        }

    def razorpay_make_refund_request(self, data):
        razorpay = RazorpayPosRequest(self)
        request_body = razorpay._razorpay_get_request_parameters()
        if data.get('refund_type') == 'refund':
            request_body.update({
                'amount': data.get('amount'),
                'originalTransactionId': data.get('transaction_id'),
                'externalRefNumber': data.get('externalRefNumber')
            })
        else:
            request_body.update({
                'txnId': data.get('transaction_id'),
            })
        endpoint = 'unified/refund' if data.get('refund_type') == 'refund' else 'void'
        response = razorpay._call_razorpay(endpoint=endpoint, payload=request_body)
        if response.get('success') and not response.get('errorCode'):
            return {
                'status': response.get('status'),
                'authCode': response.get('authCode'),
                'cardLastFourDigit': response.get('cardLastFourDigit'),
                'externalRefNumber': response.get('externalRefNumber'),
                'reverseReferenceNumber': response.get('reverseReferenceNumber'),
                'txnId': response.get('txnId'),
                'paymentMode': response.get('paymentMode'),
                'paymentCardType': response.get('paymentCardType'),
                'paymentCardBrand': response.get('paymentCardBrand'),
                'nameOnCard': response.get('nameOnCard'),
                'acquirerCode': response.get('acquirerCode'),
                'postingDate': response.get('postingDate'),
            }
        default_error_msg = _('The Razorpay POS refund request has encountered an unexpected error code.')
        error = response.get('errorMessage') or default_error_msg
        return {'error': str(error)}

    def razorpay_make_payment_request(self, data):
        razorpay = RazorpayPosRequest(self)
        body = razorpay._razorpay_get_payment_request_body(payment_mode=True)
        body.update({
            'amount': data.get('amount'),
            'externalRefNumber': data.get('referenceId')
        })
        response = razorpay._call_razorpay(endpoint='pay', payload=body)
        if response.get('success') and not response.get('errorCode'):
            return {
                'success': True,
                'p2pRequestId': str(response.get('p2pRequestId'))
            }
        default_error_msg = _('Razorpay POS payment request expected errorCode not found in the response')
        error = response.get('errorMessage') or default_error_msg
        return {'error': str(error)}

    def razorpay_fetch_payment_status(self, data):
        razorpay = RazorpayPosRequest(self)
        body = razorpay._razorpay_get_request_parameters()
        body.update({'origP2pRequestId': data.get('p2pRequestId')})
        response = razorpay._call_razorpay(endpoint='status', payload=body)
        if response.get('success') and not response.get('errorCode'):
            payment_status = response.get('status')
            payment_messageCode = response.get('messageCode')
            if payment_status == 'AUTHORIZED' and payment_messageCode == 'P2P_DEVICE_TXN_DONE':
                return {
                    'status': response.get('status'),
                    'authCode': response.get('authCode'),
                    'cardLastFourDigit': response.get('cardLastFourDigit'),
                    'externalRefNumber': response.get('externalRefNumber'),
                    'reverseReferenceNumber': response.get('reverseReferenceNumber'),
                    'txnId': response.get('txnId'),
                    'paymentMode': response.get('paymentMode'),
                    'paymentCardType': response.get('paymentCardType'),
                    'paymentCardBrand': response.get('paymentCardBrand'),
                    'nameOnCard': response.get('nameOnCard'),
                    'acquirerCode': response.get('acquirerCode'),
                    'createdTime': response.get('createdTime'),
                    'p2pRequestId': response.get('p2pRequestId'),
                    'settlementStatus': response.get('settlementStatus'),
                }
            elif payment_status in ['VOIDED', 'AUTHORIZED_REFUNDED'] and payment_messageCode == 'P2P_DEVICE_TXN_DONE':
                return {
                    'status': payment_status,
                    'settlementStatus': response.get('settlementStatus'),
                }
            elif payment_status == 'FAILED' or payment_messageCode == 'P2P_DEVICE_CANCELED':
                return {'error': str(response.get('message', _('Razorpay POS transaction failed'))),
                        'payment_messageCode': payment_messageCode}
            elif payment_messageCode in ['P2P_DEVICE_RECEIVED', 'P2P_DEVICE_SENT', 'P2P_STATUS_QUEUED']:
                return {'status': payment_messageCode.split('_')[-1]}
        default_error_msg = _('Razorpay POS payment status request expected errorCode not found in the response')
        error = response.get('errorMessage') or default_error_msg
        return {'error': str(error)}

    def razorpay_cancel_payment_request(self, data):
        razorpay = RazorpayPosRequest(self)
        body = razorpay._razorpay_get_payment_request_body(payment_mode=False)
        body.update({'origP2pRequestId': data.get('p2pRequestId')})
        response = razorpay._call_razorpay(endpoint='cancel', payload=body)
        if response.get('success') and not response.get('errorCode'):
            return {'error': _('Razorpay POS transaction canceled successfully')}
        default_error_msg = _('Razorpay POS payment cancel request expected errorCode not found in the response')
        errorMessage = response.get('errorMessage') or default_error_msg
        return {'errorMessage': str(errorMessage)}

    @api.constrains('payment_provider')
    def _check_razorpay_terminal(self):
        if any(record.payment_provider == 'razorpay' and record.company_id.currency_id.name != 'INR' for record in self):
            raise UserError(_('This Payment Terminal is only valid for INR Currency'))
