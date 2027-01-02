# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import datetime, timedelta
from unittest.mock import patch

from odoo import Command, fields
from odoo.exceptions import AccessError
from odoo.tests import tagged, JsonRpcException
from odoo.tools import mute_logger

from odoo.addons.account_payment.controllers.payment import PaymentPortal
from odoo.addons.account_payment.controllers.portal import PortalAccount
from odoo.addons.account_payment.tests.common import AccountPaymentCommon
from odoo.addons.payment.tests.http_common import PaymentHttpCommon
from odoo.addons.portal.controllers.portal import CustomerPortal


@tagged('post_install', '-at_install')
class TestFlows(AccountPaymentCommon, PaymentHttpCommon):

    def test_invoice_payment_flow(self):
        """Test the payment of an invoice through the payment/pay route"""

        # Pay for this invoice (no impact even if amounts do not match)
        route_values = self._prepare_pay_values()
        route_values['invoice_id'] = self.invoice.id
        tx_context = self._get_portal_pay_context(**route_values)

        # /invoice/transaction/<id>
        tx_route_values = {
            'provider_id': self.provider.id,
            'payment_method_id': self.payment_method_id,
            'token_id': None,
            'amount': tx_context['amount'],
            'flow': 'direct',
            'tokenization_requested': False,
            'landing_route': tx_context['landing_route'],
            'access_token': tx_context['access_token'],
        }
        with mute_logger('odoo.addons.payment.models.payment_transaction'):
            processing_values = self._get_processing_values(
                tx_route=tx_context['transaction_route'], **tx_route_values
            )
        tx_sudo = self._get_tx(processing_values['reference'])
        # Note: strangely, the check
        # self.assertEqual(tx_sudo.invoice_ids, invoice)
        # doesn't work, and cache invalidation doesn't work either.
        self.invoice.invalidate_recordset(['transaction_ids'])
        self.assertEqual(self.invoice.transaction_ids, tx_sudo)

    def test_check_portal_access_token_before_rerouting_flow(self):
        """ Test that access to the provided invoice is checked against the portal access token
        before rerouting the payment flow. """
        payment_portal_controller = PaymentPortal()

        with patch.object(CustomerPortal, '_document_check_access') as mock:
            payment_portal_controller._get_extra_payment_form_values()
            self.assertEqual(
                mock.call_count, 0, msg="No check should be made when invoice_id is not provided."
            )

            mock.reset_mock()

            payment_portal_controller._get_extra_payment_form_values(
                invoice_id=self.invoice.id, access_token='whatever'
            )
            self.assertEqual(
                mock.call_count, 1, msg="The check should be made as invoice_id is provided."
            )

    def test_check_payment_access_token_before_rerouting_flow(self):
        """ Test that access to the provided invoice is checked against the payment access token
        before rerouting the payment flow. """
        payment_portal_controller = PaymentPortal()

        def _document_check_access_mock(*_args, **_kwargs):
            raise AccessError('')

        with patch.object(
            CustomerPortal, '_document_check_access', _document_check_access_mock
        ), patch('odoo.addons.payment.utils.check_access_token') as check_payment_access_token_mock:
            try:
                payment_portal_controller._get_extra_payment_form_values(
                    invoice_id=self.invoice.id, access_token='whatever'
                )
            except Exception:
                pass  # We don't care if it runs or not; we only count the calls.
            self.assertEqual(
                check_payment_access_token_mock.call_count,
                1,
                msg="The access token should be checked again as a payment access token if the"
                    " check as a portal access token failed.",
            )

    @mute_logger('odoo.http')
    def test_transaction_route_rejects_unexpected_kwarg(self):
        url = self._build_url(f'/invoice/transaction/{self.invoice.id}/')
        route_kwargs = {
            'access_token': self.invoice._portal_ensure_token(),
            'partner_id': self.partner.id,  # This should be rejected.
        }
        with self.assertRaises(JsonRpcException, msg='odoo.exceptions.ValidationError'):
            self.make_jsonrpc_request(url, route_kwargs)

    def test_public_user_new_company(self):
        """ Test that the payment of an invoice is correctly processed when
        using public user with a new company. """
        self.amount = 1000.0

        invoice = self.init_invoice(
            "out_invoice", self.partner, amounts=[self.amount], currency=self.currency,
        )
        invoice.action_post()
        self.assertEqual(invoice.payment_state, 'not_paid')

        route_values = self._prepare_pay_values()
        route_values['invoice_id'] = invoice.id
        tx_context = self._get_portal_pay_context(**route_values)

        tx_route_values = {
            'provider_id': self.provider.id,
            'payment_method_id': self.payment_method_id,
            'token_id': None,
            'amount': tx_context['amount'],
            'flow': 'direct',
            'tokenization_requested': False,
            'landing_route': tx_context['landing_route'],
            'access_token': tx_context['access_token'],
        }
        with mute_logger('odoo.addons.payment.models.payment_transaction'):
            processing_values = self._get_processing_values(
                tx_route=tx_context['transaction_route'], **tx_route_values
            )
        tx_sudo = self._get_tx(processing_values['reference'])
        tx_sudo._set_done()

        url = self._build_url('/payment/status/poll')
        resp = self.make_jsonrpc_request(url, {})
        self.assertTrue(tx_sudo.is_post_processed)

        self.assertEqual(resp['state'], 'done')
        self.assertTrue(invoice.payment_state in ('in_payment', 'paid'))

    def test_invoice_overdue_payment_flow(self):
        """
        Test the overdue payment of an invoice is correctly processed
        with the invoice amount
        """
        # Create an user and partner to create invoice and to authenticate while making an http request
        partner = self.env['res.partner'].create({'name': 'Alsh'})
        account_user = self.env['res.users'].create({
            'login': 'TestUser',
            'password': 'Odoo@123',
            'group_ids': [Command.set(self.env.ref('account.group_account_manager').ids)],
            'partner_id': partner.id
        })
        # Create an invoice with invoice due date must be in past with payment status to be not paid
        invoice = self.init_invoice(
            "out_invoice", partner, amounts=[1000.0], currency=self.currency,
        )
        invoice.write({
            'invoice_date_due':invoice.invoice_date - timedelta(days=10)
        })
        invoice.action_post()
        self.assertEqual(invoice.payment_state, 'not_paid')

        # Must be authenticated before making an http resqest
        self.authenticate('TestUser', 'Odoo@123')
        overdue_url = self._build_url('/my/invoices/overdue')
        resp = self._make_http_get_request(overdue_url, {})

        # Validate the response status code
        self.assertEqual(resp.status_code, 200)

        tx_context = self._get_payment_context(resp)

        # Validate the transaction context amount and payment_reference
        self.assertEqual(tx_context.get('amount'), invoice.amount_total)
        self.assertEqual(tx_context['payment_reference'], invoice.payment_reference)

        # Prepare the transaction route values
        tx_route_values = {
            'provider_id': self.provider.id,
            'payment_method_id': self.payment_method_id,
            'token_id': None,
            'amount': tx_context.get('amount'),
            'flow': 'direct',
            'tokenization_requested': False,
            'landing_route': tx_context['landing_route'],
            'payment_reference': tx_context['payment_reference'],
        }
        with mute_logger('odoo.addons.payment.models.payment_transaction'):
            processing_values = self._get_processing_values(
                tx_route=tx_context['transaction_route'], **tx_route_values
            )
        tx_sudo = self._get_tx(processing_values['reference'])
        tx_sudo._set_done()

        # Validate the transaction amount is equal to the invoice amount
        self.assertEqual(tx_sudo.amount, invoice.amount_total)

        url = self._build_url('/payment/status/poll')
        resp = self.make_jsonrpc_request(url, {})
        self.assertTrue(tx_sudo.is_post_processed)

        self.assertEqual(resp['state'], 'done')
        self.assertTrue(invoice.payment_state == invoice._get_invoice_in_payment_state())

    def test_out_invoice_get_page_view_values(self):
        """Test the invoice-specific portal page view values of an out invoice"""
        invoice = self.init_invoice(
            'out_invoice', partner=self.partner, amounts=[50.0], currency=self.currency,
        )

        def mock_get_page_view_values(self, document, access_token, values, *args, **kwargs):
            return values

        with patch.object(PortalAccount, '_get_page_view_values', mock_get_page_view_values):
            values = PortalAccount()._invoice_get_page_view_values(
                invoice, invoice.access_token, amount=26.0, payment=True,
            )

        self.assertEqual(values['page_name'], 'invoice')
        self.assertEqual(values['invoice'], invoice)
        self.assertEqual(values['amount_paid'], 0.0)
        self.assertEqual(values['amount_due'], 50.0)
        self.assertEqual(values['next_amount_to_pay'], 26.0)
        self.assertEqual(values['payment_state'], 'not_paid')
        self.assertTrue(values['payment'])

    def test_payment_link_wizard_defaults_from_invoice(self):
        """
        Test that the payment link wizard opened from the QR code
        correctly uses default values from the invoice.
        """
        payment_term = self.env['account.payment.term'].create({
            'name': '30% now, rest in 60 days',
            'line_ids': [
                Command.create({
                    'value': 'percent',
                    'value_amount': 30.00,
                    'delay_type': 'days_after',
                    'nb_days': 0,
                }),
                Command.create({
                    'value': 'percent',
                    'value_amount': 70.00,
                    'delay_type': 'days_after',
                    'nb_days': 60,
                }),
            ],
        })
        invoice_date = fields.Date.today() - timedelta(days=1)
        invoice = self.init_invoice(
            'out_invoice', partner=self.partner, invoice_date=invoice_date, amounts=[1000.0]
        )
        invoice.invoice_payment_term_id = payment_term
        invoice.action_post()

        # Simulate the opening of the payment link wizard from the invoice QR code.
        link = invoice._get_portal_payment_link()
        self.assertIsNotNone(link, "A payment link should be generated for the invoice.")
        self.assertIn('amount=300.0', link)  # 30% of 1000 first installment
<<<<<<< 6f7922e535aa8a66ae2b6fb3bf0a147ce06932c8
||||||| 8cbf39884b28b9f362c815fbfba4ff26229cde2f

    def _get_invoice_with_pending_transaction(self):
        self.provider.pending_msg = '<p>Transfer the amount to our bank account</p>'
        invoice = self._create_invoice_one_line(
            price_unit=100.0, partner_id=self.partner, currency_id=self.currency, post=True,
        )
        self._create_transaction(
            flow='redirect',
            state='pending',
            amount=invoice.amount_total,
            invoice_ids=[Command.set(invoice.ids)],
        )
        return invoice

    def _get_portal_payment_status_blocks(self, invoice):
        """ Return the payment status blocks of the portal page of the invoice. """
        invoice._portal_ensure_token()
        url = self._build_url(f'/my/invoices/{invoice.id}')
        response = self._make_http_get_request(url, {'access_token': invoice.access_token})
        self.assertEqual(response.status_code, 200)
        return html.fromstring(response.content).xpath(
            "//div[contains(concat(' ', normalize-space(@class), ' '), ' o_account_payment_tx_status ')]"
        )

    def test_portal_invoice_shows_pending_transaction_message(self):
        """ While a transaction of an unpaid invoice is pending, the customer sees the instructions
        of the provider to finalize the payment. """
        invoice = self._get_invoice_with_pending_transaction()
        self.assertEqual(invoice.payment_state, 'not_paid')

        blocks = self._get_portal_payment_status_blocks(invoice)

        self.assertEqual(len(blocks), 1)
        self.assertIn('Transfer the amount to our bank account', blocks[0].text_content())

    def test_portal_invoice_hides_pending_transaction_message_once_paid(self):
        """ An invoice paid by another payment no longer invites the customer to finalize a pending
        transaction. """
        invoice = self._get_invoice_with_pending_transaction()
        self.env['account.payment.register'].with_context(
            active_model='account.move', active_ids=invoice.ids,
        ).create({})._create_payments()
        self.assertTrue(invoice.currency_id.is_zero(invoice.amount_residual))

        self.assertFalse(self._get_portal_payment_status_blocks(invoice))

    def test_portal_invoice_hides_pending_transaction_message_when_not_posted(self):
        """ An invoice that is no longer posted does not invite the customer to finalize a payment. """
        invoice = self._get_invoice_with_pending_transaction()
        invoice.button_draft()
        invoice.button_cancel()
        self.assertEqual(invoice.state, 'cancel')

        self.assertFalse(self._get_portal_payment_status_blocks(invoice))
=======

    def _get_invoice_with_pending_transaction(self):
        self.provider.pending_msg = '<p>Transfer the amount to our bank account</p>'
        invoice = self._create_invoice_one_line(
            price_unit=100.0, partner_id=self.partner, currency_id=self.currency, post=True,
        )
        self._create_transaction(
            flow='redirect',
            state='pending',
            amount=invoice.amount_total,
            invoice_ids=[Command.set(invoice.ids)],
        )
        return invoice

    def _get_portal_payment_status_blocks(self, invoice):
        """ Return the payment status blocks of the portal page of the invoice. """
        invoice._portal_ensure_token()
        url = self._build_url(f'/my/invoices/{invoice.id}')
        response = self._make_http_get_request(url, {'access_token': invoice.access_token})
        self.assertEqual(response.status_code, 200)
        return html.fromstring(response.content).xpath(
            "//div[contains(concat(' ', normalize-space(@class), ' '), ' o_account_payment_tx_status ')]"
        )

    def test_portal_invoice_shows_pending_transaction_message(self):
        """ While a transaction of an unpaid invoice is pending, the customer sees the instructions
        of the provider to finalize the payment. """
        invoice = self._get_invoice_with_pending_transaction()
        self.assertEqual(invoice.payment_state, 'not_paid')

        blocks = self._get_portal_payment_status_blocks(invoice)

        self.assertEqual(len(blocks), 1)
        self.assertIn('Transfer the amount to our bank account', blocks[0].text_content())

    def test_portal_invoice_hides_pending_transaction_message_once_paid(self):
        """ An invoice paid by another payment no longer invites the customer to finalize a pending
        transaction. """
        invoice = self._get_invoice_with_pending_transaction()
        self.env['account.payment.register'].with_context(
            active_model='account.move', active_ids=invoice.ids,
        ).create({})._create_payments()
        self.assertTrue(invoice.currency_id.is_zero(invoice.amount_residual))

        self.assertFalse(self._get_portal_payment_status_blocks(invoice))

    def test_portal_invoice_hides_pending_transaction_message_when_not_posted(self):
        """ An invoice that is no longer posted does not invite the customer to finalize a payment. """
        invoice = self._get_invoice_with_pending_transaction()
        invoice.button_draft()
        invoice.button_cancel()
        self.assertEqual(invoice.state, 'cancel')

        self.assertFalse(self._get_portal_payment_status_blocks(invoice))

    def test_partially_paid_invoice_overdue_payment_flow(self):
        """
        Test partially paid overdue payment of an invoice is correctly processed
        with invoice residual amount.
        """
        partner = self.portal_partner
        # Create an invoice with invoice due date must be in past with payment status to be not paid
        invoice = self.init_invoice(
            "out_invoice", partner, amounts=[1000.0], currency=self.currency,
        )
        invoice.invoice_date_due = invoice.invoice_date - timedelta(days=10)

        invoice.action_post()
        self.assertEqual(invoice.payment_state, 'not_paid')

        # Create a payment to partially pay the overdue invoice
        payment = self.env['account.payment'].create({
            'amount': invoice.amount_residual / 2,
            'payment_type': 'inbound',
            'partner_id': partner.id,
            'partner_type': 'customer',
            'invoice_ids': [invoice.id],
        })
        payment.action_post()
        (payment.move_id.line_ids + invoice.line_ids).filtered(
                lambda line: line.account_id == payment.destination_account_id
                and not line.reconciled
            ).reconcile()

        self.assertEqual(invoice.payment_state, 'partial')

        # Must be authenticated before making an http resqest
        self.authenticate(self.portal_user.login, self.portal_user.login)
        overdue_url = self._build_url('/my/invoices/overdue')
        resp = self._make_http_get_request(overdue_url, {})

        # Validate the response status code
        self.assertEqual(resp.status_code, 200)

        tx_context = self._get_payment_context(resp)

        # Validate the transaction context amount and payment_reference
        self.assertEqual(tx_context.get('amount'), invoice.amount_residual)
        self.assertEqual(tx_context['payment_reference'], invoice.payment_reference)

        # Prepare the transaction route values
        tx_route_values = {
            'provider_id': self.provider.id,
            'payment_method_id': self.payment_method_id,
            'token_id': None,
            'amount': tx_context.get('amount'),
            'flow': 'direct',
            'tokenization_requested': False,
            'landing_route': tx_context['landing_route'],
            'payment_reference': tx_context['payment_reference'],
        }
        with mute_logger('odoo.addons.payment.models.payment_transaction'):
            processing_values = self._get_processing_values(
                tx_route=tx_context['transaction_route'], **tx_route_values
            )
        tx_sudo = self._get_tx(processing_values['reference'])
        tx_sudo._set_done()

        # Validate the transaction amount is equal to the invoice amount
        self.assertEqual(tx_sudo.amount, invoice.amount_residual)

        url = self._build_url('/payment/status/poll')
        resp = self.make_jsonrpc_request(url, {})
        self.assertTrue(tx_sudo.is_post_processed)

        self.assertEqual(resp['state'], 'done')
        self.assertTrue(invoice.payment_state == invoice._get_invoice_in_payment_state())
>>>>>>> f1ecb6c5daaf5d4702d8a0f6f109d8a5e688884b
