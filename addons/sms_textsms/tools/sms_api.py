import logging
import re
from itertools import batched

import requests

from odoo import _
from odoo.addons.sms.tools.sms_api import SmsApiBase

_logger = logging.getLogger(__name__)

TEXTSMS_ENDPOINT = 'https://sms.textsms.co.ke/api/services/'
TEXTSMS_BATCH_SIZE = 20  # maximum number of SMS accepted by 'sendbulk'
TEXTSMS_TIMEOUT = 10

TEXTSMS_CODE_SUCCESS = '200'
TEXTSMS_CODE_TO_STATE = {
    '1001': 'textsms_invalid_sender',
    '1002': 'not_allowed',
    '1003': 'wrong_number_format',
    '1004': 'textsms_credit',
    '1005': 'server_error',
    '1006': 'textsms_wrong_credentials',
    '1007': 'server_error',
    '4090': 'server_error',
    '4091': 'textsms_wrong_credentials',
    '4092': 'textsms_wrong_credentials',
}

# Values of 'delivery-description', the only reliable key of delivery reports:
# 'delivery-status' and 'delivery-time' do not reflect the actual delivery.
TEXTSMS_DELIVERED_DESCRIPTION = 'DeliveredToTerminal'
TEXTSMS_WAITING_DESCRIPTION = 'SentToNetwork'
TEXTSMS_CODE_NO_REPORT = '1008'
# Values meaning that the delivery failed are not documented. Add them here once known.
TEXTSMS_FAILED_DESCRIPTIONS = frozenset()


class SmsApiTextSMS(SmsApiBase):
    # 'not_allowed' is left out on purpose: 'sms_not_allowed' does not exist on sms.sms,
    # it is set on notifications and traces by '_action_update_from_provider_error'.
    # 'textsms_credit' avoids the "no more IAP credits" notification of 'insufficient_credit'.
    PROVIDER_TO_SMS_FAILURE_TYPE = SmsApiBase.PROVIDER_TO_SMS_FAILURE_TYPE | {
        'textsms_credit': 'sms_credit',
        'textsms_invalid_sender': 'textsms_invalid_sender',
        'textsms_wrong_credentials': 'textsms_wrong_credentials',
    }

    # ------------------------------------------------------------
    # REQUESTS
    # ------------------------------------------------------------

    def _get_company_sudo(self):
        return (self.company or self.env.company).sudo()

    def _get_credentials(self):
        company_sudo = self._get_company_sudo()
        return {
            'apikey': company_sudo.sms_textsms_api_key,
            'partnerID': company_sudo.sms_textsms_partner_code,
        }

    def _has_credentials(self):
        return all(self._get_credentials().values())

    def _textsms_request(self, service, params):
        """ Call TextSMS, without ever retrying: it may have handled a request that failed
        on our side. Requests, replies and exceptions are not logged, as they may contain
        the API key or phone numbers.

        :return: the JSON object replied by TextSMS, whatever the HTTP status, or None if
          there is no usable reply (timeout, network error, invalid content)
        """
        try:
            response = requests.post(
                f'{TEXTSMS_ENDPOINT}{service}/',
                json=params,
                timeout=TEXTSMS_TIMEOUT,
                allow_redirects=False,  # never forward the API key
            )
        except requests.exceptions.RequestException as e:
            _logger.warning('TextSMS %s: request failed (%s)', service, type(e).__name__)
            return None
        # errors come with a JSON body too (e.g. HTTP 401 with code 1006)
        try:
            reply = response.json()
        except ValueError:
            reply = None
        if not isinstance(reply, dict):
            _logger.warning('TextSMS %s: invalid reply (HTTP %s)', service, response.status_code)
            return None
        return reply

    @staticmethod
    def _get_reply_code(reply):
        """ Codes may be under a misspelled key, which is the documented one. """
        code = reply.get('response-code') or reply.get('respose-code')
        return str(code) if code else ''

    def _clean_text(self, text):
        """ Make a text coming from TextSMS safe to be stored and logged: no API key, no
        phone number. """
        text = str(text or '')
        if api_key := self._get_company_sudo().sms_textsms_api_key:
            text = text.replace(api_key, '***')
        return re.sub(r'\+?\d(?:[\s-]?\d){6,}', '***', text)[:200]

    # ------------------------------------------------------------
    # SEND
    # ------------------------------------------------------------

    def _send_sms_batch(self, messages, delivery_reports_url=False):
        """ Send SMS using TextSMS, by groups that may combine different contents.
        See params and returns in original method sms/tools/sms_api.py
        In addition to the uuid and state, we add the failure_reason and the
        textsms_message_id to the returns.
        """
        sms_list = [
            {
                'content': message.get('content') or '',
                'number': info['number'],
                'sender': sender,
                'sender_error': sender_error,
                'uuid': info['uuid'],
            }
            for message in messages
            for sender, sender_error in [self._get_sender(message.get('sms_type'))]
            for info in message.get('numbers') or []
        ]
        if not self._has_credentials():
            return [self._get_failure(sms['uuid'], 'textsms_wrong_credentials') for sms in sms_list]

        results, to_send = [], []
        for sms in sms_list:
            if not sms['number']:
                results.append(self._get_failure(sms['uuid'], 'sms_number_missing'))
            elif not sms['sender']:
                results.append(self._get_failure(sms['uuid'], 'textsms_invalid_sender', sms['sender_error']))
            else:
                to_send.append(sms)
        for sms_group in batched(to_send, TEXTSMS_BATCH_SIZE):
            results += self._send_sms_group(sms_group)
        return results

    def _get_sender(self, sms_type):
        """ Sender IDs are approved for a given usage: never use one instead of the other.
        When the type is unknown (e.g. when testing a mailing), use the available one.

        :return: tuple (sender ID, error message), one of them being False """
        company_sudo = self._get_company_sudo()
        transactional = company_sudo.sms_textsms_sender_transactional
        promotional = company_sudo.sms_textsms_sender_promotional
        if sms_type == 'marketing':
            sender, error = promotional, _("No promotional sender ID is set for TextSMS.")
        elif sms_type:
            sender, error = transactional, _("No transactional sender ID is set for TextSMS.")
        else:
            sender, error = transactional or promotional, _("No sender ID is set for TextSMS.")
        return (sender, False) if sender else (False, error)

    def _send_sms_group(self, sms_group):
        """ Send up to TEXTSMS_BATCH_SIZE SMS in one request. """
        common_values = {
            **self._get_credentials(),
            'pass_type': 'plain',
        }
        reply = self._textsms_request('sendbulk', {
            'count': len(sms_group),
            'smslist': [{
                **common_values,
                'clientsmsid': position,
                'message': sms['content'],
                'mobile': sms['number'].removeprefix('+'),
                'shortcode': sms['sender'],
            } for position, sms in enumerate(sms_group, start=1)],
        })
        if reply is None:
            reason = _("TextSMS did not reply correctly. This SMS may have been sent, check TextSMS before resending.")
            return [self._get_failure(sms['uuid'], 'server_error', reason) for sms in sms_group]

        responses = reply.get('responses')
        if not responses or not isinstance(responses, list):
            if self._get_reply_code(reply) not in ('', TEXTSMS_CODE_SUCCESS):
                return [self._get_sms_result(sms['uuid'], reply) for sms in sms_group]
            responses = []
        # clientsmsid may be returned either as a number or as a string
        response_by_position = {
            str(response.get('clientsmsid')): response
            for response in responses if isinstance(response, dict)
        }
        return [
            self._get_sms_result(sms['uuid'], response_by_position.get(str(position), {}))
            for position, sms in enumerate(sms_group, start=1)
        ]

    def _get_sms_result(self, uuid, response):
        code = self._get_reply_code(response)
        if not code:
            return self._get_failure(uuid, 'unknown', _(
                "TextSMS did not confirm this SMS. It may have been sent, check TextSMS before resending."
            ))
        if code == TEXTSMS_CODE_SUCCESS:
            return {
                'failure_reason': False,
                'failure_type': False,
                'state': 'sent',
                'textsms_message_id': str(response.get('messageid') or ''),
                'uuid': uuid,
            }
        state = TEXTSMS_CODE_TO_STATE.get(code, 'unknown')
        if state == 'textsms_invalid_sender':
            reason = _("The sender ID is not approved by TextSMS.")
        else:
            reason = self._clean_text(response.get('response-description')) or _("TextSMS error %s", self._clean_text(code))
        return self._get_failure(uuid, state, reason)

    def _get_failure(self, uuid, state, reason=False):
        return {
            'failure_reason': self._get_sms_api_error_messages().get(state) or reason,
            'failure_type': self.PROVIDER_TO_SMS_FAILURE_TYPE.get(state, 'unknown'),
            'state': state,
            'uuid': uuid,
        }

    def _get_sms_api_error_messages(self):
        # 'server_error', 'textsms_invalid_sender' and 'unknown' are left out, as they come
        # with a specific reason
        error_dict = super()._get_sms_api_error_messages()
        error_dict.update({
            'not_allowed': _("TextSMS is not allowed to send SMS to this network."),
            'sms_number_missing': _("A phone number is required."),
            'textsms_credit': _("You don't have enough credits on your TextSMS account."),
            'textsms_wrong_credentials': _("The TextSMS API key or partner ID is missing or wrong."),
            'wrong_number_format': _("The number you're trying to reach is not correctly formatted."),
        })
        return error_dict

    # ------------------------------------------------------------
    # BALANCE
    # ------------------------------------------------------------

    def _get_balance(self):
        """ :return: tuple (credit, error message), one of them being False """
        general_error = _("The TextSMS balance could not be read. Please try again later.")
        error_messages = self._get_sms_api_error_messages()
        if not self._has_credentials():
            return False, error_messages['textsms_wrong_credentials']
        reply = self._textsms_request('getbalance', self._get_credentials())
        if reply is None:
            return False, general_error
        code = self._get_reply_code(reply)
        if code != TEXTSMS_CODE_SUCCESS:
            return False, error_messages.get(TEXTSMS_CODE_TO_STATE.get(code)) or general_error
        credit = str(reply.get('credit'))
        if not re.fullmatch(r'-?[\d,]+(\.\d+)?', credit):
            return False, general_error
        return credit, False

    # ------------------------------------------------------------
    # DELIVERY REPORTS
    # ------------------------------------------------------------

    def _get_delivery_report(self, message_id):
        """ :return: tuple (status, description) where status is one of
            * 'delivered' / 'failed': final status;
            * 'waiting': no final status yet;
            * 'unavailable': TextSMS cannot be reached or refuses the credentials, so
              requesting other reports of the same company is pointless.
        """
        reply = self._textsms_request('getdlr', {**self._get_credentials(), 'messageID': message_id})
        if reply is None:
            return 'unavailable', ''
        code = self._get_reply_code(reply)
        if TEXTSMS_CODE_TO_STATE.get(code) == 'textsms_wrong_credentials':
            _logger.warning('TextSMS getdlr: wrong credentials for company %s', self._get_company_sudo().id)
            return 'unavailable', ''
        if code == TEXTSMS_CODE_NO_REPORT:
            return 'waiting', ''
        if code != TEXTSMS_CODE_SUCCESS:
            _logger.warning('TextSMS getdlr: unexpected code %r', self._clean_text(code))
            return 'waiting', ''
        description = str(reply.get('delivery-description'))
        if description == TEXTSMS_DELIVERED_DESCRIPTION:
            return 'delivered', ''
        if description in TEXTSMS_FAILED_DESCRIPTIONS:
            return 'failed', self._clean_text(description)
        if description != TEXTSMS_WAITING_DESCRIPTION:
            _logger.warning('TextSMS getdlr: unknown delivery description %r', self._clean_text(description))
        return 'waiting', ''
