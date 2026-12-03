# coding: utf-8
# Part of Odoo. See LICENSE file for full copyright and licensing details.
import logging
import requests

from odoo import Command, api, fields, models, modules, _
from odoo.exceptions import UserError, AccessError

_logger = logging.getLogger(__name__)
TIMEOUT = 10


class PosPaymentMethod(models.Model):
    _inherit = 'pos.payment.method'

    # Viva.com
    viva_com_merchant_id = fields.Char(
        string="Merchant ID", help="Log into Viva.com then navigate to Settings > API Access > Access credentials"
    )
    viva_com_api_key = fields.Char(
        string="API Key", help="Log into Viva.com then navigate to Settings > API Access > Access credentials",
        groups="point_of_sale.group_pos_manager"
    )
    viva_com_client_id = fields.Char(
        string="Client ID", help="Log into Viva.com then navigate to Settings > API Access > POS APIs Credentials"
    )
    viva_com_client_secret = fields.Char(
        string="Client secret", help="Log into Viva.com then navigate to Settings > API Access > POS APIs Credentials",
        groups="point_of_sale.group_pos_manager"
    )
    viva_com_terminal_id = fields.Char(string="Terminal ID", help='[ID of the Viva.com terminal], e.g. 16002169')
    viva_com_bearer_token = fields.Char(default='Bearer Token', groups="point_of_sale.group_pos_manager")
    viva_com_webhook_verification_key = fields.Char(groups="point_of_sale.group_pos_manager")
    viva_com_test_mode = fields.Boolean(string="Test mode", help="Run transactions in the test environment.")
    viva_com_webhook_endpoint = fields.Char(compute='_compute_viva_com_webhook_endpoint', readonly=True)


    def _viva_com_account_get_endpoint(self):
        if self.viva_com_test_mode:
            return 'https://demo-accounts.vivapayments.com'
        return 'https://accounts.vivapayments.com'

    def _viva_com_api_get_endpoint(self):
        if self.viva_com_test_mode:
            return 'https://demo-api.vivapayments.com'
        return 'https://api.vivapayments.com'

    def _viva_com_webhook_get_endpoint(self):
        if self.viva_com_test_mode:
            return 'https://demo.vivapayments.com'
        return 'https://www.vivapayments.com'

    def _compute_viva_com_webhook_endpoint(self):
        for record in self:
            web_base_url = record.get_base_url()
            record.viva_com_webhook_endpoint = (
                f"{web_base_url}/pos_viva_com/notification?company_id={record.company_id.id}"
                f"&token={record.viva_com_webhook_verification_key}"
            )

    def _get_terminal_provider_selection(self):
        return super()._get_terminal_provider_selection() + [('viva_com', 'Viva.com')]

    @api.model
    def _allowed_actions_in_self_order(self):
        return super()._allowed_actions_in_self_order() + ["viva_com_send_payment_request", "viva_com_get_payment_status"]

    def _bearer_token(self, session):
        self.ensure_one()

        data = {'grant_type': 'client_credentials'}
        auth = requests.auth.HTTPBasicAuth(self.viva_com_client_id, self.sudo().viva_com_client_secret)
        try:
            resp = session.post(f"{self._viva_com_account_get_endpoint()}/connect/token", auth=auth, data=data, timeout=TIMEOUT)
        except requests.exceptions.RequestException as e:
            _logger.exception("Failed to call viva_com_bearer_token endpoint")
            raise UserError(_("There are some issues between us and Viva.com, try again later.")) from e

        try:
            access_token = resp.json().get('access_token')
        except ValueError:
            access_token = False

        if not access_token:
            raise UserError(_(
                'Unable to retrieve Viva.com Bearer Token: Please verify that the Client ID '
                'and Client Secret are correct'
            ))
        self.sudo().write({'viva_com_bearer_token': access_token})
        return {'Authorization': f"Bearer {access_token}"}

    def _call_viva_com(self, endpoint, action, data=None, should_retry=True):
        session = get_viva_com_session(should_retry)
        session.headers.update({'Authorization': f"Bearer {self.sudo().viva_com_bearer_token}"})
        endpoint = f"{self._viva_com_api_get_endpoint()}/ecr/v1/{endpoint}"
        try:
            resp = session.request(action, endpoint, json=data, timeout=TIMEOUT)
        except requests.exceptions.RequestException as e:
            return {'error': _("There are some issues between us and Viva.com, try again later.%s)", e)}
        if resp.text and isinstance(resp.json(), dict) and resp.json().get('detail') == 'Could not validate credentials':
            try:
                session.headers.update(self._bearer_token(session))
            except UserError as e:
                return {'error': str(e)}
            try:
                resp = session.request(action, endpoint, json=data, timeout=TIMEOUT)
            except requests.exceptions.RequestException:
                return {'error': _("There are some issues between us and Viva.com, try again later.")}

        if resp.status_code == 200:
            if resp.text:
                return resp.json()
            return {'success': resp.status_code}
        else:
            return {'error': _("There are some issues between us and Viva.com, try again later. %s", resp.json().get('detail'))}

    def _viva_com_get_transactions(self, transaction_id):
        """
        Retrieve all transactions with the given id from Viva.com
        """
        self.ensure_one()
        endpoint = f"{self._viva_com_webhook_get_endpoint()}/api/transactions/{transaction_id}"
        session = get_viva_com_session(should_retry=False)
        try:
            resp = session.get(
                endpoint,
                auth=(self.viva_com_merchant_id, self.viva_com_api_key),
                timeout=TIMEOUT,
            )
            resp.raise_for_status()
            transactions = resp.json().get('Transactions') or []
            return transactions
        except requests.exceptions.RequestException as e:
            _logger.warning("Failed to retrieve Viva.com transactions %s: %s", transaction_id, e)
            return []

    def _viva_com_find_payment(self, session_id):
        """
        Return the payment line of the given Viva.com session.
        """
        self.ensure_one()
        payment = self.env['pos.payment'].search([('viva_com_session_id', '=', session_id)], limit=1)
        if payment:
            return payment
        # The frontend builds the session id as "<order uuid> - <random uuid>".
        order = self.env['pos.order'].search([
            ('uuid', '=', session_id.partition(' - ')[0]),
            ('state', '=', 'draft'),
            ('config_id', 'in', self.config_ids.ids),
        ], limit=1)
        if not order:
            return payment
        return self.env['pos.payment'].new({
            'pos_order_id': order.id,
            'payment_method_id': self.id,
            'amount': order.amount_total - order.amount_paid,
            'viva_com_session_id': session_id,
        })

    def _retrieve_session_id(self, data_webhook):
        # Send a request to confirm the status of the sesions_id
        # Need wait to the status of sesions_id is updated setted in session headers; code 202

        MerchantTrns = data_webhook.get('MerchantTrns')
        if not MerchantTrns:
            return self._send_notification({
                'error': _("Your transaction with Viva.com failed. Please try again later.")
            })
        session_id, pos_session_id = MerchantTrns.split("/")  # Split to retrieve pos_sessions_id
        endpoint = f"sessions/{session_id}"
        data = self._call_viva_com(endpoint, 'get')

        if data.get('success'):
            payment = self._viva_com_find_payment(data.get('sessionId'))
            transactions = payment._viva_com_verify_transactions(data.get('transactionId')) if payment else []
            mismatch = next((t for t in transactions if t['status'] == 'mismatch'), None)
            if any(t['status'] == 'valid' for t in transactions):
                data.update({'pos_session_id': pos_session_id, 'data_webhook': data_webhook})
                self._send_notification(data)
            elif mismatch:
                payment.filtered('id').write({'payment_status': 'error'})
                notification = {}
                if mismatch['currency']:
                    currency = self.env['res.currency'].with_context(active_test=False).search([('iso_numeric', '=', mismatch['currency'])], limit=1)
                    notification = {'currency_ask': payment.currency_id.full_name, 'currency_paid': currency.full_name or mismatch['currency']}
                elif mismatch['amount'] is not None:
                    notification = {'amount_ask': payment.amount, 'amount_paid': mismatch['amount']}
                self._send_notification({
                    'pos_session_id': pos_session_id,
                    'sessionId': session_id,
                    'mismatch': notification,
                })
        else:
            self._send_notification({
                'error': _("There are some issues between us and Viva.com, try again later. %s",data.get('detail'))
            })

    def _send_notification(self, data):
        # Send a notification to the point of sale channel to indicate that the transaction are finish
        pos_session_sudo = self.env["pos.session"].browse(int(data.get('pos_session_id', False)))
        if pos_session_sudo:
            pos_session_sudo.config_id._notify('VIVA_COM_LATEST_RESPONSE', {
                'config_id': pos_session_sudo.config_id.id,
                'session_id': data.get('sessionId'),
                'success': data.get('success', False),
                'transactionId': data.get('transactionId'),
                'cardType': data.get('cardType'),
                'applicationLabel': data.get('applicationLabel'),
                'primaryAccountNumberMasked': data.get('primaryAccountNumberMasked'),
                'mismatch': data.get('mismatch'),
            })

    def _load_pos_data_fields(self, config):
        return [*super()._load_pos_data_fields(config), 'viva_com_terminal_id']

    def _viva_display_notification(self, message, level='warning', reload=False):
        notification = {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "type": level,
                "message": message,
            },
        }
        if reload:
            notification['params']["next"] = {"type": "ir.actions.client", "tag": "soft_reload"}
        return notification

    def _viva_com_find_connected_terminals(self):
        # Only list live devices (statusId 1): Viva.com recommends sending requests to live devices only
        response = self._call_viva_com("devices:search", 'post', {
            'merchantId': self.viva_com_merchant_id,
            'statusId': 1,
        })
        if isinstance(response, dict):
            return response.get('error'), []
        return None, [term['terminalId'] for term in response if isinstance(term, dict) and term.get('terminalId')]

    def action_viva_com_test(self):
        if not self.env.user.has_group('point_of_sale.group_pos_user'):
            raise AccessError(_("Only 'group_pos_user' are allowed to see the list of connected terminals"))
        error, connected_terminals = self._viva_com_find_connected_terminals()
        if error:
            return self._viva_display_notification(error)
        if self.viva_com_terminal_id in connected_terminals:
            return self._viva_display_notification(_("Terminal %s is ready to use.", self.viva_com_terminal_id), level='success')
        return self._viva_display_notification(_("Could not find a connected terminal with the ID %s. Please check the terminal ID and try again.", self.viva_com_terminal_id))

    def action_viva_connect_terminal(self):
        self.ensure_one()
        if not self.env.user.has_group('point_of_sale.group_pos_manager'):
            raise AccessError(_("Only 'group_pos_manager' are allowed to connect a Viva.com terminal"))
        error, connected_terminals = self._viva_com_find_connected_terminals()
        if error:
            return self._viva_display_notification(error)
        if not connected_terminals:
            return self._viva_display_notification(_("No connected terminals found"))
        if connected_terminals == [self.viva_com_terminal_id]:
            return self._viva_display_notification(_("Detected Viva terminal %s is already set as the current terminal.", self.viva_com_terminal_id))
        if len(connected_terminals) == 1 and not self.viva_com_terminal_id:
            self.viva_com_terminal_id = connected_terminals[0]
            return self._viva_display_notification(_("Found Viva terminal %s and set it as the current terminal.", self.viva_com_terminal_id), level="success", reload=True)
        wizard = self.env["pos.viva.terminal.wizard"].create({
            "payment_method_id": self.id,
            "line_ids": [Command.create({"name": terminal_id}) for terminal_id in connected_terminals],
        })
        current_line = wizard.line_ids.filtered(lambda line: line.name == self.viva_com_terminal_id)
        wizard.terminal_line_id = current_line[:1] or wizard.line_ids[:1]
        return {
            "type": "ir.actions.act_window",
            "name": _("Discovered Viva terminals"),
            "res_model": "pos.viva.terminal.wizard",
            "res_id": wizard.id,
            "view_mode": "form",
            "views": [(False, "form")],
            "target": "new",
        }

    def _viva_com_missing_terminal_error(self):
        return {'error': _("No Viva.com terminal is set on this payment method. Use 'Connect Terminal' to select one.")}

    def _viva_com_get_session_id(self, params):
        """
        Return the payment attempt reference of a Viva.com app result. The app leaves
        clientTransactionId out of cancel results, Viva.com keeps it as merchant reference.
        """
        session_id = params.get('clientTransactionId')
        transaction_id = params.get('transactionId')
        if session_id or not isinstance(transaction_id, str) or not transaction_id:
            return session_id
        for payment_method in self.sudo().filtered(lambda pm: pm.payment_provider == 'viva_com'):
            for transaction in payment_method._viva_com_get_transactions(transaction_id):
                if transaction.get('MerchantTrns'):
                    return transaction['MerchantTrns'].split('/')[0]
        return session_id

    @api.model
    def _viva_com_process_app_payment(self, pos_order, params):
        """
        Apply the result the Viva.com app sent back for pos_order.
        Returns {'paid': True} when the order got paid, {'mismatch': {...}} when Viva.com
        charged something else than the payment line, {} otherwise.
        """
        if pos_order.state != 'draft':
            return {}

        result = params.get('status')
        transaction_id = params.get('transactionId')
        # The Android app reports a failure as 'fail', the iOS app as 'failure'
        if result not in ('success', 'fail', 'failure'):
            return {}

        session_id = pos_order.payment_ids.payment_method_id._viva_com_get_session_id(params)
        if not isinstance(session_id, str) or not session_id:
            return {}
        payment_line = pos_order.payment_ids.filtered(
            lambda payment: payment.viva_com_session_id == session_id
            and payment.payment_method_id.payment_provider == 'viva_com'
        )
        if len(payment_line) != 1 or payment_line.payment_status in ('done', 'reversed', 'error'):
            return {}

        pos_order.check_access('write')
        payment_line.check_access('write')
        transactions = (
            payment_line._viva_com_verify_transactions(transaction_id)
            if result == 'success' and isinstance(transaction_id, str)
            else []
        )
        mismatch = next((t for t in transactions if t['status'] == 'mismatch'), None)
        if any(t['status'] == 'valid' for t in transactions):
            payment_line.write({
                'transaction_id': transaction_id,
                'payment_status': 'done',
            })
            pos_order.amount_paid = pos_order._compute_amount_paid()
            if pos_order._is_pos_order_paid() and all(
                not payment.payment_status or payment.payment_status == 'done' for payment in pos_order.payment_ids
            ):
                pos_order.with_company(pos_order.company_id)._process_saved_order(False)
                return {'paid': True}
        elif mismatch:
            payment_line.write({'payment_status': 'error', 'transaction_id': transaction_id})
            if mismatch['currency']:
                currency = self.env['res.currency'].with_context(active_test=False).search([('iso_numeric', '=', mismatch['currency'])], limit=1)
                return {'mismatch': {'currency_ask': payment_line.currency_id.full_name, 'currency_paid': currency.full_name or mismatch['currency']}}
            if mismatch['amount']:
                return {'mismatch': {'amount_ask': payment_line.amount, 'amount_paid': mismatch['amount']}}
            return {'mismatch': {}}
        elif result == 'success':
            _logger.warning('Viva.com payment callback for order %s could not be verified and was ignored', pos_order.uuid)
        else:
            _logger.warning("Viva.com payment callback for order %s is not successful. Status: %s; Message: %s; TransactionEventId: %s",
                pos_order.uuid,
                result,
                params.get('message'),
                params.get('transactionEventId'))
            payment_line.payment_status = 'error'
            return {'error': params.get('message') or ''}
        return {}

    def viva_com_send_payment_request(self, data):
        if not self.env.user.has_group('point_of_sale.group_pos_user'):
            raise AccessError(_("Only 'group_pos_user' are allowed to send a Viva.com payment request"))
        if not self.viva_com_terminal_id:
            return self._viva_com_missing_terminal_error()

        endpoint = "transactions:sale"
        return self._call_viva_com(endpoint, 'post', data)

    def viva_com_send_refund_request(self, data):
        if not self.env.user.has_group('point_of_sale.group_pos_user'):
            raise AccessError(_("Only 'group_pos_user' are allowed to send a Viva.com refund request"))
        if not self.viva_com_terminal_id:
            return self._viva_com_missing_terminal_error()

        endpoint = "transactions:refund" if data.get("parentSessionId") else "transactions:unreferenced-refund"
        return self._call_viva_com(endpoint, 'post', data)

    def viva_com_send_payment_cancel(self, data):
        if not self.env.user.has_group('point_of_sale.group_pos_user'):
            raise AccessError(_("Only 'group_pos_user' are allowed to cancel a Viva.com payment"))

        session_id = data.get('sessionId')
        cash_register_id = data.get('cashRegisterId')
        endpoint = f"sessions/{session_id}?cashRegisterId={cash_register_id}"
        return self._call_viva_com(endpoint, 'delete')

    def viva_com_get_payment_status(self, session_id):
        if not self.env.user.has_group('point_of_sale.group_pos_user'):
            raise AccessError(_("Only 'group_pos_user' are allowed to get the payment status from Viva.com"))

        endpoint = f"sessions/{session_id}"
        data = self._call_viva_com(endpoint, 'get', should_retry=False)
        if not data.get('success'):
            return data
        payment = self._viva_com_find_payment(session_id)
        transactions = payment._viva_com_verify_transactions(data.get('transactionId')) if payment else []
        mismatch = next((t for t in transactions if t['status'] == 'mismatch'), None)
        if any(t['status'] == 'valid' for t in transactions):
            return data
        if mismatch:
            if mismatch['currency']:
                currency = self.env['res.currency'].with_context(active_test=False).search([('iso_numeric', '=', mismatch['currency'])], limit=1)
                return {'success': False, 'mismatch': {'currency_ask': payment.currency_id.full_name, 'currency_paid': currency.full_name or mismatch['currency']}}
            if mismatch['amount']:
                return {'success': False, 'mismatch': {'amount_ask': payment.amount, 'amount_paid': mismatch['amount']}}
            return {'success': False}
        return {}

    def write(self, vals):
        record = super().write(vals)

        if vals.get('viva_com_merchant_id') and vals.get('viva_com_api_key'):
            self.viva_com_webhook_verification_key = get_verification_key(
                self._viva_com_webhook_get_endpoint(),
                self.viva_com_merchant_id,
                self.viva_com_api_key,
            )
            if not self.viva_com_webhook_verification_key:
                raise UserError(_("Can't update payment method. Please check the data and update it."))

        if "viva_com_client_id" in vals or "viva_com_client_secret" in vals or "viva_com_test_mode" in vals:
            self.viva_com_bearer_token = False

        return record

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)

        for record in records:
            if record.viva_com_merchant_id and record.viva_com_api_key:
                record.viva_com_webhook_verification_key = get_verification_key(
                    record._viva_com_webhook_get_endpoint(),
                    record.viva_com_merchant_id,
                    record.viva_com_api_key,
                )
                if not record.viva_com_webhook_verification_key:
                    raise UserError(_("Can't create payment method. Please check the data and update it."))

        return records

    @api.constrains('payment_provider')
    def _check_viva_com_credentials(self):
        for record in self:
            if (
                record.payment_provider == 'viva_com'
                and not all(record[f] for f in [
                    'viva_com_merchant_id',
                    'viva_com_api_key',
                    'viva_com_client_id',
                    'viva_com_client_secret',
                ])
            ):
                raise UserError(_('It is essential to provide API key for the use of Viva.com'))


def get_viva_com_session(should_retry=True):
    session = requests.Session()
    if should_retry:
        session.mount('https://', requests.adapters.HTTPAdapter(max_retries=requests.adapters.Retry(
            total=5,
            backoff_factor=2,
            status_forcelist=[202, 500, 502, 503, 504],
        )))
    return session

def get_verification_key(endpoint, viva_com_merchant_id, viva_com_api_key):
    """Get a key to configure the webhook.
    This key need to be the response when we receive a notification.
    Do not execute this query in test mode.

    :param endpoint: The endpoint to get the verification key from
    :param viva_com_merchant_id: The merchant ID
    :param viva_com_api_key: The API
    :return: The verification key
    """
    if modules.module.current_test:
        return 'viva_com_test'

    try:
        response = requests.get(
            f"{endpoint}/api/messages/config/token",
            auth=(viva_com_merchant_id, viva_com_api_key),
            timeout=TIMEOUT
        )
        response.raise_for_status()
        return response.json().get('Key')
    except requests.exceptions.RequestException:
        _logger.exception('Failed to call https://%s/api/messages/config/token endpoint', endpoint)
