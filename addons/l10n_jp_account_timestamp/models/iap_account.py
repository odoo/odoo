# Part of Odoo. See LICENSE file for full copyright and licensing details.

import base64

import requests

from odoo import api, models
from odoo.exceptions import AccessError, UserError

from odoo.addons.iap.tools import iap_tools

# The IAP server of each timestamp mode. The test server uses the provider's staging service.
IAP_ENDPOINTS = {
    'production': 'https://l10n-jp-timestamp.api.odoo.com',
    'test': 'https://l10n-jp-timestamp-demo.api.odoo.com',
}


class IapAccount(models.Model):
    _inherit = 'iap.account'

    @api.model
    def _l10n_jp_request_timestamp(self, digest, nonce, *, account_token=None, mode='test'):
        """Ask IAP to timestamp ``digest``. Resubmitting the same nonce reaches the same request."""
        return self._l10n_jp_timestamp_rpc('request', {'digest': digest, 'nonce': nonce}, account_token=account_token, mode=mode)

    @api.model
    def _l10n_jp_timestamp_status(self, nonce, *, account_token, mode='test'):
        return self._l10n_jp_timestamp_rpc('status', {'nonce': nonce}, account_token=account_token, mode=mode)

    @api.model
    def _l10n_jp_timestamp_rpc(self, route, params, *, account_token=None, mode='test'):
        """Call the timestamp IAP service. IAP validates the digest and nonce.

        :return: ``{'status': 'done', 'token': bytes}``, ``{'status': 'pending' | 'not_found'}``,
            ``{'status': 'error', 'error': code}`` for a refused request, or ``{'error': code}``
            when the outcome is unknown
        """
        if not self.env.user.has_group('account.group_account_invoice'):
            raise AccessError(self.env._('Only Accounting users can request document timestamps.'))
        # sudo: only to read the IAP server URL and the database UUID.
        parameters = self.env['ir.config_parameter'].sudo()
        # The override points the database at another IAP server, e.g. a local one for development.
        endpoint = parameters.get_str('l10n_jp_account_timestamp.iap_endpoint') or IAP_ENDPOINTS[mode]
        db_uuid = parameters.get_str('database.uuid')
        if not db_uuid:
            raise UserError(self.env._('The database identifier is missing.'))

        # The account is chosen among the allowed companies; sudo only reads its token.
        if not account_token:
            account_token = self.get('l10n_jp_timestamp_proxy').sudo().account_token
        try:
            response = iap_tools.iap_jsonrpc(
                endpoint.rstrip('/') + '/api/l10n_jp_timestamp/1/' + route,
                params={
                    'db_uuid': db_uuid,
                    'account_token': account_token,
                    **params,
                },
                # IAP only queues the request; a generous timeout avoids an unknown outcome.
                timeout=90,
            )
        except requests.RequestException:
            # IAP may have queued the request anyway: do not resend; the next run asks for its status.
            return {'error': 'iap_outcome_unknown'}
        except (KeyError, TypeError, ValueError):
            return {'error': 'invalid_iap_response'}

        if not isinstance(response, dict):
            return {'error': 'invalid_iap_response'}
        if response.get('error') and isinstance(response['error'], str) and 'token' not in response:
            # Refused or failed request (subscription, monthly limit, provider): the caller decides on a retry.
            return {'status': 'error', 'error': response['error']}
        if response.get('status') in ('pending', 'not_found') and 'token' not in response:
            return {'status': response['status']}
        token = response.get('token')
        if response.get('error') or not isinstance(token, str):
            return {'error': 'invalid_iap_response'}
        try:
            token = base64.b64decode(token, validate=True)
        except ValueError:  # binascii.Error
            return {'error': 'invalid_iap_response'}
        if not token:
            return {'error': 'invalid_iap_response'}
        return {'status': 'done', 'token': token}
