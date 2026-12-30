# Part of Odoo. See LICENSE file for full copyright and licensing details.

from unittest.mock import patch

from odoo.exceptions import ValidationError
from odoo.fields import Command
from odoo.tests import freeze_time, tagged
from odoo.tools import mute_logger

from odoo.addons.l10n_id.tests.test_qris import TestQrisCommon
from odoo.addons.payment.tests.http_common import PaymentHttpCommon
from odoo.addons.payment_custom.tests.common import PaymentCustomCommon

QRIS_REQUEST = 'odoo.addons.l10n_id.models.res_bank._l10n_id_make_qris_request'
TX_LOGGER = 'odoo.addons.l10n_id_payment_custom.models.payment_transaction'


@freeze_time("2024-02-27 04:15:00")
@tagged('post_install_l10n', 'post_install', '-at_install')
class TestQrisWireTransfer(PaymentCustomCommon, TestQrisCommon, PaymentHttpCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.enable_process_patcher = cls.enable_post_process_patcher = False
        cls.currency = cls._enable_currency('IDR')
        cls.amount = 100
        cls.provider.write({
            'is_published': True,
            'qr_code': True,
            'partner_bank_id': cls.acc_qris_id.id,
            'journal_id': cls.company_data['default_journal_bank'].id,
        })
        cls.wire_transfer = cls.provider.payment_method_ids.filtered(lambda pm: pm.code == 'wire_transfer')
        cls.qris = cls.provider.payment_method_ids - cls.wire_transfer
        cls.payment_method_id = cls.qris.id

    def _create_qris_tx(self, **values):
        return self._create_transaction(
            'redirect', **{'state': 'pending', 'invoice_ids': self.qris_qr_invoice.ids, **values},
        )

    def _create_order(self, **values):
        return self.env['sale.order'].sudo().create({  # noqa: OLS03001
            'partner_id': self.partner.id,
            'order_line': [Command.create({'product_id': self.product_a.id})],
            **values,
        })

    def _pay_invoice(self, invoice, **values):
        self.env['account.payment.register'].with_context(
            active_model='account.move', active_ids=invoice.ids,
        ).create(values)._create_payments()

    def _get_qr_code(self, tx, qris_invoice_id='413255111', request_date='2024-02-27 11:13:42'):
        """ Return the QR code of the transaction. The request date is in the timezone of QRIS (UTC+7). """
        data = {**self.success_qris_get['data'], 'qris_invoiceid': qris_invoice_id, 'qris_request_date': request_date}
        with patch(QRIS_REQUEST, return_value={'status': 'success', 'data': data}):
            return tx._get_custom_qr_code()

    def _notify_payment(self, qris_invoice_id='413255111'):
        self.acc_qris_id.sudo()._l10n_id_qris_process_webhook({**self.qris_webhook_success, 'invoice': qris_invoice_id})

    def test_payment_page(self):
        """ The page shows the QR code of a pending transaction, until the webhook notifies its payment """
        def get_page():
            access_token = self._generate_test_access_token(self.partner.id, tx.amount, self.currency.id)
            return self._make_http_get_request(
                self._build_url('/payment/confirmation'), {'tx_id': tx.id, 'access_token': access_token},
            ).text

        def get_status(access_token):
            return self.make_jsonrpc_request(
                f'/l10n_id_payment_custom/qris/status/{tx.id}', {'access_token': access_token},
            )

        tx = self._create_qris_tx()
        access_token = tx._l10n_id_get_qris_access_token()
        errors = [ValidationError("Error"), {'data': {'qris_request_date': 'invalid'}}]
        with patch(QRIS_REQUEST, side_effect=errors), mute_logger(TX_LOGGER):
            for _error in errors:
                self.assertIn("The QR code could not be generated", get_page())

        with patch(QRIS_REQUEST, return_value=self.success_qris_get):
            page = get_page()
        self.assertIn(f'data-l10n-id-qris-tx-id="{tx.id}"', page)
        for hidden_text in ("Bank Account:", "Communication:", "Processed by"):
            self.assertNotIn(hidden_text, page)
        self.assertFalse(get_status(access_token))
        invoice_page = self._make_http_get_request(self._build_url(self.qris_qr_invoice.get_portal_url())).text
        self.assertIn(f'data-l10n-id-qris-tx-id="{tx.id}"', invoice_page)
        with patch(QRIS_REQUEST) as request:
            qr_code = self.qris_qr_invoice.with_context(is_online_qr=True)._generate_qr_code()
            self.assertEqual(qr_code, tx._get_custom_qr_code(), "The PDF should show the QR code of the transaction")
        request.assert_not_called()

        for _notification in range(2):  # QRIS could notify the same payment again
            self._notify_payment()
        self.assertFalse(self._generate_qris_qr_code(), "No other QR code while the payment is being registered")
        page = get_page()
        self.assertIn("is being processed", page)
        self.assertIn(f'data-l10n-id-qris-tx-id="{tx.id}"', page)
        self.assertFalse(get_status(access_token))
        self._run_processing()
        self._run_post_processing()
        self.assertEqual(tx.payment_id.amount, 100)
        self.assertEqual(tx.provider_reference, '413255111')
        self.assertTrue(get_status(access_token))
        self.assertFalse(get_status('wrong_token'))
        self.assertIn(self.provider.done_msg.striptags(), get_page())
        messages = str(self.qris_qr_invoice.message_ids.mapped('body'))
        self.assertEqual(messages.count("was paid by DIKE WIDIA PARAMITA using QRIS through BCA"), 1)
        self.assertNotIn("not registered", messages)
        self._update_transaction(tx, is_post_processed=False)
        self.assertFalse(get_status(access_token), "The page must not be reloaded before the post-processing")
        self.assertTrue(tx._l10n_id_is_registering_qris_payment())

        # The list of invoices does not show the QR code
        landing_tx = self._create_qris_tx(reference='landing', state='draft', landing_route='/my/invoices/')
        landing_tx._get_processing_values()
        page = self._make_http_get_request(self._build_url(landing_tx.landing_route)).text
        self.assertIn("Payment Confirmation", page)
        landing_route = self.qris_qr_invoice.get_portal_url()
        self._update_transaction(landing_tx, landing_route=landing_route)
        landing_tx._get_processing_values()
        self.assertEqual(landing_tx.landing_route, landing_route)

    def test_unexpected_payments(self):
        """ A second payment, or a payment with another amount, is only reported on the invoice """
        tx, other_amount_tx = (self._create_qris_tx(reference=reference) for reference in ('tx', 'other_amount'))
        self._get_qr_code(tx, 'first', '2024-02-27 10:48:00')  # Too old to be reused, but it can still be paid
        self._get_qr_code(tx, 'second')
        self._get_qr_code(other_amount_tx, 'other_amount')
        self._update_transaction(other_amount_tx, amount=1)

        for qris_invoice_id, message in (
            ('first', "was paid by"),
            ('second', "not registered"),
            ('other_amount', "not registered"),
        ):
            with mute_logger(TX_LOGGER):
                self._notify_payment(qris_invoice_id)
            self.assertIn(message, self.qris_qr_invoice.message_ids[0].body)
        self.assertTrue(other_amount_tx._l10n_id_is_awaiting_qris_payment())
        self._run_processing()
        self.assertEqual((tx + other_amount_tx).mapped('state'), ['done', 'pending'])

    def test_partially_paid_invoice(self):
        """ The QR code of the invoice replaces the one of the transaction, whose amount is too high """
        tx = self._create_qris_tx()
        self.assertTrue(self._get_qr_code(tx))
        self.assertFalse(tx._l10n_id_must_refresh_qr_code())
        with freeze_time("2024-02-27 04:40:00"):
            self.assertTrue(tx._l10n_id_must_refresh_qr_code(), "The QR code is about to expire")
        self._pay_invoice(self.qris_qr_invoice, amount=60)
        self.assertTrue(tx._l10n_id_must_refresh_qr_code())
        self.assertFalse(self._get_qr_code(tx))
        self.assertTrue(self._generate_qris_qr_code())

    def test_no_qr_code_once_paid_or_cancelled(self):
        """ The QR code is hidden once all the documents of the transaction are paid or cancelled """
        if 'sale.order' not in self.env:
            self.skipTest("requires sale")
        order = self._create_order()
        tx = self._create_qris_tx(sale_order_ids=order.ids)
        self._pay_invoice(self.qris_qr_invoice)
        self.assertTrue(self._get_qr_code(tx))
        order._action_cancel()
        self.assertFalse(self._get_qr_code(tx))

        invoiced_order = order.copy()
        invoiced_order.action_confirm()
        invoiced_order.order_line.qty_delivered = 1
        invoice = invoiced_order._create_invoices()
        invoice.action_post()
        invoiced_tx = self._create_qris_tx(reference='invoiced', invoice_ids=[], sale_order_ids=invoiced_order.ids)
        self.assertTrue(self._get_qr_code(invoiced_tx, 'invoiced'))
        self._pay_invoice(invoice)
        self.assertFalse(self._get_qr_code(invoiced_tx))

        self._notify_payment()
        self.assertIn("must be refunded", self.qris_qr_invoice.message_ids[0].body)
        self._run_processing()
        self._run_post_processing()
        self.assertEqual(tx.payment_id.amount, 100)

    def test_ecommerce_order(self):
        """ The shop confirmation page shows the QR code, and its payment confirms the order """
        if self.env['ir.module.module']._get('website_sale').state != 'installed':
            self.skipTest("requires website_sale")
        order = self._create_order(website_id=self.env['website'].search([], limit=1).id)
        tx = self._create_qris_tx(invoice_ids=[], sale_order_ids=order.ids, amount=order.amount_total)
        self.authenticate(None, None, session_extra={'sale_last_order_id': order.id})
        with patch(QRIS_REQUEST, return_value=self.success_qris_get):
            page = self._make_http_get_request(self._build_url('/shop/confirmation')).text
        self.assertIn(f'data-l10n-id-qris-tx-id="{tx.id}"', page)

        self._notify_payment()
        self._run_processing()
        self.assertEqual((tx.state, order.state), ('done', 'sale'))

    def test_subscription_renewal(self):
        """ The next period of a subscription can be paid, even if the previous ones are paid """
        if 'sale.subscription.plan' not in self.env:
            self.skipTest("requires sale_subscription")
        plan = self.env['sale.subscription.plan'].sudo().create({  # noqa: OLS03001
            'name': "Monthly", 'billing_period_value': 1, 'billing_period_unit': 'month',
        })
        self.product_a.write({'recurring_invoice': True, 'type': 'service', 'invoice_policy': 'order'})
        order = self._create_order(plan_id=plan.id)
        order.action_confirm()
        invoice = order._create_invoices()
        invoice.action_post()
        self._pay_invoice(invoice)

        tx = self._create_qris_tx(invoice_ids=[], sale_order_ids=order.ids)
        self.assertTrue(self._get_qr_code(tx))
        self._create_qris_tx(reference='paid', state='done', invoice_ids=[], sale_order_ids=order.ids)
        self.assertFalse(self._get_qr_code(tx), "The period was paid with a more recent transaction")

    def test_supported_payment_methods_snippet(self):
        """ The website snippet only lists QRIS once it is set up """
        if self.env['ir.module.module']._get('website_payment').state != 'installed':
            self.skipTest("requires website_payment")
        self.env['website'].search([], limit=1).company_id = self.company_data['company']

        def get_names():
            url = self._build_url('/website_payment/snippet/supported_payment_methods')
            return [pm['name'] for pm in self._make_http_get_request(url).json()]

        self.assertIn("QRIS", get_names())
        self.provider.qr_code = False
        names = get_names()
        self.assertIn(self.wire_transfer.name, names)
        self.assertNotIn("QRIS", names)

    def test_status_cron(self):
        """ The cron registers the missed payments, even if the check of another QR code fails """
        failing_tx, paid_tx, old_tx = (
            self._create_qris_tx(reference=reference) for reference in ('failing', 'paid', 'old')
        )
        self._get_qr_code(failing_tx, 'failing', '2024-02-27 10:30:00')
        self._get_qr_code(paid_tx, 'paid', '2024-02-27 10:30:00')
        self._get_qr_code(old_tx, 'old', '2024-02-27 08:00:00')
        self.env['l10n_id.qris.transaction']._gc_remove_pointless_qris_transactions()
        with (
            patch(QRIS_REQUEST, side_effect=[ValidationError("Error"), self.qris_status_success]) as request,
            mute_logger(TX_LOGGER),
        ):
            for _run in range(2):  # The QR codes already checked are skipped
                self._run_cron_job('l10n_id_payment_custom.ir_cron_update_qris_status')
                self.assertEqual([call.args[1]['invid'] for call in request.call_args_list], ['failing', 'paid'])
        self._run_processing()
        self.assertEqual((failing_tx + paid_tx + old_tx).mapped('state'), ['pending', 'done', 'pending'])

    def test_available_payment_methods(self):
        """ QRIS is listed next to Wire Transfer once it is set up, and only QRIS shows its QR code """
        def get_codes(currency, **kwargs):
            return set(self.provider._find_available_payment_methods(
                self.partner.id, currency_id=currency.id, **kwargs,
            ).mapped('code'))

        self.company_data['company'].display_qr_code = False
        self.acc_qris_id.invalidate_recordset(['company_qr_code'])
        self.assertTrue(self.acc_qris_id.company_qr_code, "The QRIS settings should be visible")
        self.assertEqual(get_codes(self.currency), {'wire_transfer', 'qris'})
        self.assertEqual(get_codes(self.env.ref('base.USD')), {'wire_transfer'})
        self.assertEqual(get_codes(self.currency, pos_order_id=1), {'wire_transfer'})
        self.assertFalse(self._get_qr_code(self._create_qris_tx(payment_method_id=self.wire_transfer.id)))
        self.provider.qr_code = False
        report = {}
        self.assertEqual(get_codes(self.currency, report=report), {'wire_transfer'})
        self.assertFalse(report['payment_methods'][self.qris]['available'])
