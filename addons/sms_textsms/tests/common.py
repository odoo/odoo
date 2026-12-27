import json
import re
from contextlib import contextmanager

from requests import Response

from odoo.addons.sms.tests.common import SMSCommon

TEXTSMS_LOGGER = 'odoo.addons.sms_textsms.tools.sms_api'


class MockTextSMS(SMSCommon):
    """ Mock HTTP requests sent to TextSMS. The real API is never called. """

    TEXTSMS_URL_RE = re.compile(r'^https://sms\.textsms\.co\.ke/api/services/(\w+)/$')

    # function (service, params) giving the reply, see 'mock_textsms'
    _textsms_handler = None
    # list of (service, params, PreparedRequest)
    _textsms_requests = []

    @classmethod
    def _request_handler(cls, session, request, **kwargs):
        if 'textsms.co.ke' not in request.url:
            return super()._request_handler(session, request, **kwargs)
        matching = cls.TEXTSMS_URL_RE.match(request.url)
        assert matching, 'Unexpected TextSMS URL'
        assert cls._textsms_handler, 'Request to TextSMS outside of its mock'
        assert request.method == 'POST'
        service, params = matching.group(1), json.loads(request.body)
        cls._textsms_requests.append((service, params, request))

        reply = cls._textsms_handler(service, params)
        if reply is None:
            reply = cls._get_textsms_default_reply(service, params)
        if isinstance(reply, Exception):
            raise reply
        status_code, content = reply if isinstance(reply, tuple) else (200, reply)
        response = Response()
        response.status_code = status_code
        response._content = content if isinstance(content, bytes) else json.dumps(content).encode()
        return response

    @classmethod
    def _get_textsms_default_reply(cls, service, params):
        """ Successful replies, with the format of those of the real API. """
        if service == 'sendbulk':
            return {'responses': [cls._get_textsms_sent(sms) for sms in params['smslist']]}
        if service == 'getdlr':
            return cls._get_textsms_report(params['messageID'], 'DeliveredToTerminal')
        return {'response-code': 200, 'credit': '174.00', 'partner-id': params['partnerID']}

    @staticmethod
    def _get_textsms_sent(sms, **values):
        return {
            'response-code': 200,
            'response-description': 'Success',
            'mobile': sms['mobile'],
            'messageid': f"id_{sms['mobile']}",
            'clientsmsid': sms['clientsmsid'],
            'networkid': 1,
            **values,
        }

    @staticmethod
    def _get_textsms_report(message_id, description, **values):
        return {
            'response-code': 200,
            'message-id': message_id,
            'response-description': 'Success',
            'delivery-status': 32,
            'delivery-description': description,
            'delivery-tat': '0.22 sec',
            'delivery-networkid': 1,
            'delivery-time': None,
            **values,
        }

    @contextmanager
    def mock_textsms(self, handler=None):
        """ :param handler: function receiving the service and its parameters, returning the
            JSON reply, a tuple (HTTP status, JSON or bytes), an exception to raise, or None
            for a successful reply. """
        cls = type(self)
        cls._textsms_requests = []
        cls._textsms_handler = staticmethod(handler or (lambda service, params: None))
        try:
            yield cls._textsms_requests
        finally:
            cls._textsms_handler = None


class TextSMSCommon(MockTextSMS):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls._setup_textsms(cls.company, 1)
        cls.company_iap, cls.company_textsms_2 = cls.env['res.company'].create([
            {'name': 'IAP Company', 'sms_provider': 'iap'},
            {'name': 'TextSMS Company 2'},
        ])
        cls._setup_textsms(cls.company_textsms_2, 2)
        # fake numbers
        cls.numbers = [f'+2547000000{i:02}' for i in range(45)]
        cls.partner = cls.env['res.partner'].create({'name': 'Customer', 'phone': cls.numbers[0]})

    def setUp(self):
        super().setUp()
        self._clear_outgoing_sms()
        self.commit_calls = []

        def _commit_progress(cron_model, processed=0, *, remaining=None, deactivate=False):
            self.commit_calls.append((processed, remaining))
            return float('inf')

        # committing is forbidden in tests
        self.patch(self.registry['ir.cron'], '_commit_progress', _commit_progress)

    @classmethod
    def _setup_textsms(cls, company, index):
        company.write({
            'sms_provider': 'textsms',
            'sms_textsms_api_key': f'fake-api-key-{index}',
            'sms_textsms_partner_code': f'partner-{index}',
            'sms_textsms_sender_promotional': f'PROMO{index}',
            'sms_textsms_sender_transactional': f'SENDER{index}',
        })

    def _create_sms(self, count=1, company=None, same_body=False, **values):
        return self.env['sms.sms'].create([{
            'body': 'Hello' if same_body else f'Hello {number}',
            'number': number,
            'record_company_id': (company or self.company).id,
            **values,
        } for number in self.numbers[:count]])

    def _send_to_partner(self):
        """ Send an SMS from the chatter, hence with a notification and a tracker.

        :return: the notification """
        message = self.env['sms.composer'].with_context(
            active_id=self.partner.id,
            active_model='res.partner',
        ).create({'body': 'Hello'})._action_send_sms()
        notification = message.notification_ids
        self.assertEqual(len(notification), 1)
        return notification
