# Part of Odoo. See LICENSE file for full copyright and licensing details.

import logging

import requests
from requests.exceptions import HTTPError, RequestException

from odoo import _, api, fields, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)

DPOPAY_DEFAULT_TIMEOUT = 60


class PosPaymentMethod(models.Model):
    _inherit = 'pos.payment.method'

    dpopay_client_id = fields.Char(string='DPO Pay Client ID', help="The Client ID provided by DPO Pay for authenticating requests.")
    dpopay_client_secret = fields.Char(string='DPO Pay Client Secret', help="The Client Secret provided by DPO Pay for secure access. Keep it confidential.")
    dpopay_mid = fields.Char(string='DPO Pay Merchant ID', help="Enter the Merchant ID assigned by DPO Pay (e.g., 123456789012).")
    dpopay_tid = fields.Char(string='DPO Pay Terminal ID', help="Enter the unique Terminal ID (TID) of your DPO Pay POS terminal (e.g., XXXXXXXX).")
    dpopay_payment_mode = fields.Selection(
        selection=[('card', 'Card'), ('momo', 'Mobile Money')],
        default='card',
        help="Choose allowed payment mode:\nCard - regular card payments\nMobile Money - M-Pesa / Airtel Mobile Money",
    )
    dpopay_chain_id = fields.Char(string='DPO Pay Chain-ID', help="Enter the Chain-ID header value(e.g., DPO-DTM-Testing)")
    dpopay_test_mode = fields.Boolean(string='Enable Test Mode', help="Check this to use DPO Pay's sandbox environment for testing purposes.")
    dpopay_bearer_token = fields.Char(default='Token', help="Bearer token used for authenticating requests. Automatically refreshed when expired.")

    @api.model
    def _load_pos_data_fields(self, config):
        return super()._load_pos_data_fields(config) + ['dpopay_payment_mode']

    def _get_payment_terminal_selection(self):
        return super()._get_payment_terminal_selection() + [('dpopay', 'DPO Pay')]

    def _is_write_forbidden(self, fields):
        # Allow the modification of these fields even if a pos_session is open
        whitelisted_fields = {'dpopay_bearer_token', 'dpopay_payment_mode'}
        return super()._is_write_forbidden(fields - whitelisted_fields)

    def _get_dpopay_transaction_type(self):
        if self.dpopay_payment_mode == 'momo':
            return 'pushPaymentDpoMomoSale'
        return 'pushPaymentSale'

    def send_dpopay_request(self, data, endpoint):
        self.ensure_one()
        if endpoint == 'start-transaction':
            data['transactionType'] = self._get_dpopay_transaction_type()
        return self._execute_dpopay_api_request(data, endpoint)

    def _get_dpopay_base_url(self, is_token=False):
        self.ensure_one()
        host = (self.dpopay_test_mode and 'api-dev.network.global') or 'api.network.global'

        if is_token:
            return f'https://{host}/v1'
        return f'https://{host}/ngenius-webapi/payments/push/v1/tid:{self.dpopay_tid}/mid:{self.dpopay_mid}'

    def _dpopay_headers(self, token_expired=False):
        self.ensure_one()
        token = self._generate_dpopay_token() if token_expired else self.dpopay_bearer_token
        return {
            'Authorization': f'Bearer {token}',
            'Chain-ID': self.dpopay_chain_id,
        }

    def _generate_dpopay_token(self):
        self.ensure_one()
        auth = requests.auth.HTTPBasicAuth(self.dpopay_client_id, self.dpopay_client_secret)
        url = f'{self._get_dpopay_base_url(is_token=True)}/tokenkc/generate'

        _logger.info('Sending request to %s to generate new token', url)
        response = requests.get(url, auth=auth, timeout=DPOPAY_DEFAULT_TIMEOUT)
        response.raise_for_status()
        try:
            response_json = response.json()
        except ValueError:
            response_json = {}
        access_token = response_json.get('access_token')

        if not access_token:
            raise UserError(_('Unable to retrieve DPO Pay bearer token: check Client ID and Client Secret.'))

        # The token is short-lived and refreshed automatically to keep the payment flow working.
        # sudo() is used because POS users only have read access to this model.
        self.sudo().write({'dpopay_bearer_token': access_token})
        return access_token

    def _execute_dpopay_api_request(self, payload, endpoint):
        self.ensure_one()
        if endpoint not in ('start-transaction', 'get-result', 'get-status', 'cancel-transaction'):
            raise UserError(_('Invalid endpoint'))

        mode = 'Test' if self.dpopay_test_mode else 'Production'
        url = f'{self._get_dpopay_base_url()}/{endpoint}'
        try:
            def _send_request(token_expired=False):
                headers = self._dpopay_headers(token_expired)
                _logger.info('Sending request to %s | Mode: %s | Headers: %s | Source ID: %s | Transaction Type: %s', url, mode, list(headers.keys()), payload.get('sourceId'), payload.get('transactionType'))
                response = requests.post(url, json=payload, headers=headers, timeout=DPOPAY_DEFAULT_TIMEOUT)
                try:
                    response_json = response.json()
                except ValueError:
                    response_json = {}
                return response, response_json

            response, response_json = _send_request()
            # Refresh token and retry once on any 401 (production gateway does not always include 999912/999913)
            if response.status_code == 401:
                _logger.info('Token expired or invalid (HTTP 401) - regenerating token...')
                response, response_json = _send_request(token_expired=True)

            response.raise_for_status()
            if endpoint == 'get-result':
                data_map = response_json.get('dataMap')
                data_map_info = (
                    list(data_map.keys())
                    if isinstance(data_map, dict)
                    else ('str' if isinstance(data_map, str) else None)
                )
                _logger.info(
                    'DPO Pay get-result received | Source ID: %s | Keys: %s | dataMap Keys: %s',
                    payload.get('sourceId'),
                    list(response_json.keys()),
                    data_map_info,
                )
            return response_json

        except HTTPError as error:
            _logger.warning('HTTPError: %s | Mode: %s | Source ID: %s | Transaction Type: %s', error, mode, payload.get('sourceId'), payload.get('transactionType'))
            status_code = error.response.status_code if error.response is not None else 0
            try:
                error_json = error.response.json() if error.response is not None else {}
            except ValueError:
                error_json = {}

            error_code = str(
                error_json.get('error_code')
                or error_json.get('errorCode')
                or error_json.get('resultCode')
                or status_code
            )
            error_message = (
                error_json.get('errorMessage')
                or error_json.get('error_description')
                or error_json.get('resultDescription')
                or (str(error_json) if error_json else str(error))
            )

            is_terminal_not_ready = status_code == 403 or (error_code == '403' and 'Terminal not ready' in error_message)
            if error_code == '403' and error_message == 'Terminal not ready':
                error_message = _("%s. Please ensure the device is online and confirm that the merchant Id (MID) and Terminal ID (TID) are correct.", error_message)
            if error_code == '999911':
                error_message = _("Invalid Chain ID. Please verify the configuration. %s", error_message)

            return {
                'errorMessage': error_message,
                'errorCode': error_code,
                'statusCode': status_code,
                'isTransient': is_terminal_not_ready or status_code in (408, 429, 500, 502, 503, 504),
            }

        except RequestException as error:
            _logger.warning('%s: %s | Mode: %s | Source ID: %s', error.__class__.__name__, error, mode, payload.get('sourceId'))
            return {
                'errorMessage': str(error),
                'isTransient': True,
            }
