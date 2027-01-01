import json
from unittest.mock import patch

from requests import PreparedRequest, Response, Session

from odoo.exceptions import UserError
from odoo.tests.common import tagged
from odoo.tools import mute_logger

from odoo.addons.account_peppol.tests.test_peppol_messages import FAKE_UUID, TestPeppolMessageCommon


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestL10nSkPeppolReportOnly(TestPeppolMessageCommon):

    @classmethod
    def setUpClass(cls):
        cls.proxy_calls = []
        cls.document_status = {}
        cls.lookup_error = {'code': 'NOT_FOUND', 'message': "no naptr record", 'retryable': False}
        super().setUpClass()
        cls.env.company.write({
            'country_id': cls.env.ref('base.sk').id,
            'vat': 'SK2022749619',
            'peppol_eas': '0245',
            'peppol_endpoint': '2022749619',
        })
        cls.unreachable_partner = cls.env['res.partner'].create({
            'name': 'Unreachable Slovak Partner',
            'country_id': cls.env.ref('base.sk').id,
            'email': 'unreachable@example.com',
            'vat': 'SK2120000399',
            'peppol_eas': '0245',
            'peppol_endpoint': '2120000399',
        })

    @classmethod
    def _request_handler(cls, s: Session, r: PreparedRequest, /, **kw):
        response = Response()
        response.status_code = 200
        if r.path_url.startswith('/api/peppol/1/lookup') and '2120000399' in r.path_url:
            response.status_code = 404
            response.json = lambda: {'error': cls.lookup_error}
            return response
        if r.path_url.startswith('/api/peppol/1/') and r.body:
            route = r.path_url.removeprefix('/api/peppol/1/')
            cls.proxy_calls.append(route)
            if route == 'send_document':
                documents = json.loads(r.body)['params']['documents']
                response.json = lambda: {'result': {'messages': [{'message_uuid': uuid} for uuid in FAKE_UUID[:len(documents)]]}}
                return response
            if route == 'get_document' and cls.document_status:
                uuids = json.loads(r.body)['params']['message_uuids']
                response.json = lambda: {'result': dict.fromkeys(uuids, cls.document_status)}
                return response
        return super()._request_handler(s, r, **kw)

    def _send_report_only(self):
        move = self.create_move(self.unreachable_partner)
        move.action_post()
        wizard = self.create_send_and_print(move)
        self.assertEqual(self.unreachable_partner.peppol_verification_state, 'not_valid')
        self.assertEqual(wizard.sending_method_checkboxes['peppol']['label'], "by Peppol (tax reporting only) (Test)")
        self.assertFalse(wizard.sending_method_checkboxes['peppol'].get('readonly'))
        self.assertEqual(set(wizard.sending_methods), {'email', 'peppol'})

        self.proxy_calls.clear()
        wizard.action_send_and_print()
        self.assertIn('send_document', self.proxy_calls)
        self.assertRecordValues(move, [{
            'peppol_move_state': 'processing',
            'peppol_message_uuid': FAKE_UUID[0],
        }])
        self.assertTrue(move.message_ids.filtered(
            lambda m: m.preview == "Sent to the Slovak Financial Administration only. The customer is not registered on Peppol."
        ))
        return move

    def _get_status(self, **document_status):
        self.document_status.clear()
        self.document_status.update(document_status)
        self.env['account_edi_proxy_client.user']._cron_peppol_get_message_status()

    def test_report_only_accepted(self):
        """ A customer with a DIČ but not on Peppol: the invoice is only reported to the Financial Administration. """
        move = self._send_report_only()

        self.assertEqual(self.env['account.move']._get_moves_waiting_for_tdd(self.env.company), move)
        for state in ('processing', 'done'):
            self._get_status(state=state, document_type='Invoice', error=None)
            self.assertEqual(move.peppol_move_state, state)

    @mute_logger('odoo.tools.translate')
    def test_report_only_rejected(self):
        move = self._send_report_only()
        self._get_status(state='error', document_type='Invoice', error={'code': 500, 'data': {'message': "Unknown supplier"}})
        self.assertEqual(move.peppol_move_state, 'error')
        self.assertTrue(move.message_ids.filtered(lambda m: "Unknown supplier" in m.body))

        # it can be sent again once corrected
        self.create_send_and_print(move, sending_methods=['peppol']).action_send_and_print()
        self.assertEqual(move.peppol_move_state, 'processing')

    def test_no_report_without_vat(self):
        """ The Financial Administration only wants the invoices between VAT payers. """
        for vat in (False, '/'):
            with self.subTest(vat=vat):
                self.unreachable_partner.vat = vat
                move = self.create_move(self.unreachable_partner)
                move.action_post()
                wizard = self.create_send_and_print(move)
                self.assertTrue(wizard.sending_method_checkboxes['peppol']['readonly'])
                self.assertNotIn('peppol', wizard.sending_methods)

    @mute_logger('odoo.addons.account_peppol.models.res_partner')
    def test_failed_lookup_is_not_reported(self):
        """ When the lookup fails, we don't know that the customer is unreachable: nothing must be reported. """
        self.startPatcher(patch.dict(self.lookup_error, code='DNS_TIMEOUT'))
        move = self.create_move(self.unreachable_partner)
        move.action_post()
        wizard = self.create_send_and_print(move)
        self.assertEqual(wizard.sending_methods, ['email'])
        self.assertTrue(wizard.sending_method_checkboxes['peppol']['readonly'])

    def test_batch_sending(self):
        """ In batch, the invoices are reported and sent by email. """
        self.unreachable_partner.invoice_sending_method = 'email'
        consumer = self.env['res.partner'].create({
            'name': 'Slovak Consumer',
            'country_id': self.env.ref('base.sk').id,
            'email': 'consumer@example.com',
        })
        moves = self.create_move(self.unreachable_partner) + self.create_move(self.unreachable_partner) + self.create_move(consumer)
        moves.action_post()

        wizard = self.env['account.move.send.batch.wizard'].create({'move_ids': moves.ids})
        self.assertEqual(wizard.summary_data, {
            'email': {'count': 3, 'label': 'by Email'},
            'peppol_report_only': {'count': 2, 'label': 'by Peppol (tax reporting only)'},
        })
        wizard.action_send_and_print()
        self.env.ref('account.ir_cron_account_move_send').method_direct_trigger()
        self.assertRecordValues(moves, [
            {'peppol_move_state': 'processing', 'peppol_message_uuid': FAKE_UUID[0], 'is_move_sent': True, 'sending_data': False},
            {'peppol_move_state': 'processing', 'peppol_message_uuid': FAKE_UUID[1], 'is_move_sent': True, 'sending_data': False},
            {'peppol_move_state': False, 'peppol_message_uuid': False, 'is_move_sent': True, 'sending_data': False},
        ])
        self.assertEqual(self.proxy_calls.count('send_document'), 1)
        for move in moves:
            self.assertTrue(move.invoice_pdf_report_id)
            self.assertIn(move.partner_id, move.message_ids.partner_ids)

    def test_server_down_does_not_block_the_email(self):
        move = self.create_move(self.unreachable_partner)
        move.action_post()
        with patch.object(self.env.registry['account_edi_proxy_client.user'], '_call_peppol_proxy', side_effect=UserError("Server down")):
            self.env['account.move.send']._generate_and_send_invoices(move, allow_raising=False)
        self.assertRecordValues(move, [{'peppol_move_state': 'error', 'is_move_sent': True}])
        self.assertIn(move.partner_id, move.message_ids.partner_ids)

    def test_customer_joined_peppol(self):
        """ The customer was not on Peppol at the last check but is now: the invoice must be delivered. """
        self.valid_partner.write({
            'country_id': self.env.ref('base.sk').id,
            'vat': 'SK2120000399',
            'invoice_sending_method': 'peppol',
        })
        move = self.create_move(self.valid_partner)
        move.action_post()
        self.valid_partner.peppol_eas = '0245'
        self.valid_partner.peppol_endpoint = '2020202020'
        self.valid_partner.peppol_verification_state = 'not_valid'
        self.assertTrue(move._is_peppol_report_only())
        with patch.object(self.env.registry['res.partner'], '_get_peppol_verification_state', return_value='valid'):
            self.env['account.move.send']._generate_and_send_invoices(move)
        self.assertEqual(move.peppol_move_state, 'processing')
        self.assertFalse(move.message_ids.filtered(lambda m: "Slovak Financial Administration" in m.body))

    def test_company_not_registered(self):
        """ A company that is not on Peppol can still send its invoices by email. """
        self.env.company.account_peppol_proxy_state = 'not_registered'
        move = self.create_move(self.unreachable_partner)
        move.action_post()
        wizard = self.create_send_and_print(move)
        self.assertEqual(wizard.sending_methods, ['email'])
        self.assertTrue(wizard.sending_method_checkboxes['peppol']['readonly'])
        wizard.action_send_and_print()
        self.assertTrue(move.is_move_sent)
