import logging

import requests

from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)

REQUEST_TIMEOUT = 10

PAYMOB_STAGING_URL = 'https://accept-alpha.paymob.com'
PAYMOB_PRODUCTION_URLS = {
    'EG': 'https://accept.paymob.com',
    'AE': 'https://uae.paymob.com',
}


class PaymobPosRequest:
    def __init__(self, payment_method):
        payment_method.ensure_one()
        payment_method_sudo = payment_method.sudo()
        self.api_key = payment_method_sudo.paymob_api_key
        if payment_method_sudo.paymob_test_mode:
            self.base_url = PAYMOB_STAGING_URL
        else:
            country_code = payment_method.company_id.country_id.code or payment_method.env.company.country_id.code
            self.base_url = PAYMOB_PRODUCTION_URLS.get(country_code)
            if not self.base_url:
                raise UserError(payment_method.env._(
                    "Paymob is not available for your company's country (%s). Supported countries: Egypt, United Arab Emirates.",
                    country_code or payment_method.env._("not set")))
        self.auth_token = None
        self.session = requests.Session()

    def _call(self, method, endpoint, payload):
        url = self.base_url + endpoint
        try:
            response = self.session.request(method, url, json=payload, timeout=REQUEST_TIMEOUT)
            return response.json()
        except requests.exceptions.RequestException as error:
            _logger.warning("Cannot connect with Paymob. Error: %s", error)
            return {'errorMessage': str(error)}
        except ValueError as error:
            _logger.warning("Cannot decode Paymob response. Error: %s", error)
            return {'errorMessage': "Cannot decode Paymob response. Error: %s" % error}

    def authenticate(self):
        response = self._call('post', '/api/auth/tokens', {'api_key': self.api_key})
        self.auth_token = response.get('token')
        return response

    def _authenticated_post(self, endpoint, payload):
        if not self.auth_token:
            auth_response = self.authenticate()
            if not self.auth_token:
                return auth_response
        payload = dict(payload, auth_token=self.auth_token)
        return self._call('post', endpoint, payload)

    def create_order(self, payload):
        return self._authenticated_post('/api/ecommerce/orders', payload)

    def send_refund(self, payload):
        return self._authenticated_post('/api/ecommerce/orders/send_refund_notification', payload)

    def send_void(self, payload):
        return self._authenticated_post('/api/ecommerce/orders/send_void_notification', payload)

    def resend_order(self, payload):
        return self._authenticated_post('/api/ecommerce/orders/send_terminal_notification', payload)

    def get_transaction(self, transaction_id):
        try:
            # Untrusted id: only an int may go into the URL path.
            transaction_id = int(transaction_id)
        except (TypeError, ValueError):
            return {'errorMessage': "Invalid Paymob transaction id: %s" % transaction_id}
        if not self.auth_token:
            auth_response = self.authenticate()
            if not self.auth_token:
                return auth_response
        url = '%s/api/acceptance/transactions/%s' % (self.base_url, transaction_id)
        try:
            response = self.session.get(
                url, headers={'Authorization': 'Bearer ' + self.auth_token}, timeout=REQUEST_TIMEOUT)
            return response.json()
        except requests.exceptions.RequestException as error:
            _logger.warning("Cannot connect with Paymob. Error: %s", error)
            return {'errorMessage': str(error)}
        except ValueError as error:
            _logger.warning("Cannot decode Paymob response. Error: %s", error)
            return {'errorMessage': "Cannot decode Paymob response. Error: %s" % error}
