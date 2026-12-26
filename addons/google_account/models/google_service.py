# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from email import message_from_bytes, policy
from uuid import uuid4
from datetime import datetime
import logging

import json
import requests
from urllib.parse import urlsplit

from werkzeug import urls

from odoo import api, fields, models, _

_logger = logging.getLogger(__name__)

TIMEOUT = 20

GOOGLE_AUTH_ENDPOINT = 'https://accounts.google.com/o/oauth2/auth'
GOOGLE_TOKEN_ENDPOINT = 'https://accounts.google.com/o/oauth2/token'
GOOGLE_API_BASE_URL = 'https://www.googleapis.com'


def _get_client_secret(ICP_sudo, service):
    """ Return the client_secret for a specific service.

    Note: This method serves as a hook for modules that would like share their own keys.
          This method should never be callable from a method that return it in clear, it
          should only be used directly in a request.

    :param ICP_sudo: the model ir.config_parameters in sudo
    :param service: the service that we need the secret key
    :return: The ICP value
    :rtype: str
    """
    return ICP_sudo.get_str('google_%s_client_secret' % service)


class GoogleService(models.AbstractModel):
    _name = 'google.service'
    _description = 'Google Service'

    def _get_client_id(self, service):
        # client id is not a secret, and can be leaked without risk. e.g. in clear in authorize uri.
        ICP = self.env['ir.config_parameter'].sudo()
        return ICP.get_str('google_%s_client_id' % service)

    @api.model
    def _get_authorize_uri(self, service, scope, redirect_uri, state=None, approval_prompt=None, access_type=None):
        """ This method return the url needed to allow this instance of Odoo to access to the scope
            of gmail specified as parameters
        """
        params = {
            'response_type': 'code',
            'client_id': self._get_client_id(service),
            'scope': scope,
            'redirect_uri': redirect_uri,
        }

        if state:
            params['state'] = state

        if approval_prompt:
            params['approval_prompt'] = approval_prompt

        if access_type:
            params['access_type'] = access_type


        encoded_params = urls.url_encode(params)
        return "%s?%s" % (GOOGLE_AUTH_ENDPOINT, encoded_params)

    @api.model
    def _get_google_tokens(self, authorize_code, service, redirect_uri):
        """ Call Google API to exchange authorization code against token, with POST request, to
            not be redirected.
        """
        ICP = self.env['ir.config_parameter'].sudo()

        headers = {"content-type": "application/x-www-form-urlencoded"}
        data = {
            'code': authorize_code,
            'client_id': self._get_client_id(service),
            'client_secret': _get_client_secret(ICP, service),
            'grant_type': 'authorization_code',
            'redirect_uri': redirect_uri
        }
        try:
            dummy, response, dummy = self._do_request(GOOGLE_TOKEN_ENDPOINT, params=data, headers=headers, method='POST', preuri='')
            return response.get('access_token'), response.get('refresh_token'), response.get('expires_in')
        except requests.HTTPError as e:
            _logger.error(e)
            error_msg = _("Something went wrong during your token generation. Maybe your Authorization Code is invalid or already expired")
            raise self.env['res.config.settings'].get_config_warning(error_msg)

    def _refresh_google_token(self, service, rtoken):
        ICP = self.env['ir.config_parameter'].sudo()

        headers = {"content-type": "application/x-www-form-urlencoded"}
        data = {
            'refresh_token': rtoken,
            'client_id': self._get_client_id(service),
            'client_secret': _get_client_secret(ICP, service),
            'grant_type': 'refresh_token',
        }
        dummy, response, dummy = self._do_request(GOOGLE_TOKEN_ENDPOINT, params=data, headers=headers, method='POST', preuri='')
        return response.get('access_token'), response.get('expires_in')

    @api.model
    def _do_request(self, uri, params=None, headers=None, method='POST', preuri=GOOGLE_API_BASE_URL, timeout=TIMEOUT):
        """ Execute the request to Google API. Return a tuple ('HTTP_CODE', 'HTTP_RESPONSE')
            :param uri : the url to contact
            :param params : dict or already encoded parameters for the request to make
            :param headers : headers of request
            :param method : the method to use to make the request
            :param preuri : pre url to prepend to param uri.
        """
        if params is None:
            params = {}
        if headers is None:
            headers = {}

        assert urlsplit(preuri + uri).hostname in [
            urlsplit(url).hostname for url in (GOOGLE_TOKEN_ENDPOINT, GOOGLE_API_BASE_URL)
        ]

        # Remove client_secret key from logs
        if isinstance(params, str):
            _log_params = json.loads(params) or {}
        else:
            _log_params = (params or {}).copy()
        if _log_params.get('client_secret'):
            _log_params['client_secret'] = str(_log_params['client_secret'])[0:4] + 'x' * 12

        _logger.debug("Uri: %s - Type : %s - Headers: %s - Params : %s!", uri, method, headers, _log_params)

        ask_time = fields.Datetime.now()
        try:
            if method.upper() in ('GET', 'DELETE'):
                res = requests.request(method.lower(), preuri + uri, params=params, timeout=timeout)
            elif method.upper() in ('POST', 'PATCH', 'PUT'):
                res = requests.request(method.lower(), preuri + uri, data=params, headers=headers, timeout=timeout)
            else:
                raise Exception(_('Method not supported [%s] not in [GET, POST, PUT, PATCH or DELETE]!', method))
            res.raise_for_status()
            status = res.status_code

            if int(status) == 204:  # Page not found, no response
                response = False
            else:
                response = res.json()

            try:
                ask_time = datetime.strptime(res.headers.get('date', ''), "%a, %d %b %Y %H:%M:%S %Z")
            except ValueError:
                pass
        except requests.HTTPError as error:
            if error.response.status_code in (204, 404):
                status = error.response.status_code
                response = ""
            else:
                _logger.exception("Bad google request : %s!", error.response.content)
                raise error
        return (status, response, ask_time)

    @api.model
    def _do_batch_request(self, batch_uri, calls, headers=None, preuri=GOOGLE_API_BASE_URL, timeout=TIMEOUT):
        """Send several API calls in one multipart/mixed batch request

        :param batch_uri: batch endpoint of the API, e.g. '/batch/calendar/v3'
        :param calls: list of {'method', 'url', 'body'} dicts
        :param headers: headers of the outer request (e.g. Authorization), applied to every call
        :return: list of (status, data), in the same order as calls
        """
        if headers is None:
            headers = {}

        assert urls.url_parse(preuri + batch_uri).host in [
            urls.url_parse(url).host for url in (GOOGLE_TOKEN_ENDPOINT, GOOGLE_API_BASE_URL)
        ]

        boundary = "batch_%s" % uuid4().hex
        headers = {
            **headers,
            'Content-Type': 'multipart/mixed; boundary=%s' % boundary,
        }
        body = self._build_batch_body(calls, boundary)
        try:
            res = requests.post(preuri + batch_uri, data=body, headers=headers, timeout=timeout)
            res.raise_for_status()
            responses = self._parse_batch_response(res.headers.get('Content-Type', ''), res.content)

        except requests.HTTPError as error:
            _logger.exception("Bad google batch request : %s!", error.response.content)
            raise

        return [responses.get(index, (None, None)) for index in range(len(calls))]

    @staticmethod
    def _build_batch_body(calls, boundary):
        parts = []
        for index, call in enumerate(calls):
            lines = [
                '--%s' % boundary,
                'Content-Type: application/http',
                'Content-ID: <item-%d>' % index,
                '',
                '%s %s' % (call['method'].upper(), call['url']),
            ]
            if call.get('body') is not None:
                lines += [
                    'Content-Type: application/json; charset=UTF-8',
                    '',
                    json.dumps(call['body']),
                ]
            else:
                lines.append('')
            parts.append('\r\n'.join(lines))
        return ('\r\n'.join(parts) + '\r\n--%s--\r\n' % boundary).encode()

    @staticmethod
    def _parse_batch_response(content_type, content):
        """Return a dict {call index: (status, data)} from a multipart/mixed batch response."""
        message = message_from_bytes(
            b'Content-Type: ' + content_type.encode() + b'\r\n\r\n' + content,
            policy=policy.HTTP,
        )
        if not message.is_multipart():
            _logger.warning("Google Calendar batch: unexpected response type %s", content_type)
            return {}

        responses = {}
        for part in message.get_payload():
            # Google answers each part with the Content-ID of the call prefixed by 'response-'
            content_id = (part['Content-ID'] or '').strip('<> ')
            try:
                index = int(content_id.removeprefix('response-').removeprefix('item-'))
            except ValueError:
                _logger.warning("Google Calendar batch: unknown Content-ID %r", content_id)
                continue

            # The payload of each part is a raw HTTP response: status line, headers, blank line, body
            http_response = part.get_payload(decode=True) or b''
            http_response = http_response.decode().replace('\r\n', '\n')
            head, _sep, raw_body = http_response.partition('\n\n')
            status_line = head.split('\n', 1)[0]  # e.g. 'HTTP/1.1 200 OK'
            try:
                status = int(status_line.split()[1])
            except (IndexError, ValueError):
                _logger.warning("Google Calendar batch: invalid status line %r", status_line)
                status = None
            raw_body = raw_body.strip()
            try:
                data = json.loads(raw_body) if raw_body else False
            except ValueError:
                data = raw_body
            responses[index] = (status, data)
        return responses
