# Part of Odoo. See LICENSE file for full copyright and licensing details.
import uuid
from unittest.mock import patch

from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged
from odoo.tools import mute_logger

from odoo.addons.l10n_ph_pos_qrph_maya.tests.common import MAYA_REQUEST, TestL10nPhPosQrphCommon
from odoo.addons.l10n_ph_qrph_maya import const


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestL10nPhPosQrph(TestL10nPhPosQrphCommon):
    """ A cashier is shown a QRPH transaction for an order that is not stored until it is paid. """

    def test_link_transaction_to_order(self):
        """ The transaction is generated for an order that is not stored until it is paid. """
        # Orders are stored the way the point of sale does, with no more access than a cashier.
        cashier_orders = self.env['pos.order'].with_user(self.cashier)
        order_uuid = str(uuid.uuid4())
        transaction = self._generate_transaction(order_uuid, 90, state='paid')
        self.assertFalse(transaction.pos_order_id, "there is no order to link yet")
        Transaction = self.env['l10n_ph.qrph.transaction']
        self.assertEqual(
            Transaction._get_latest_transaction('pos.order', None, self.env.company.id, order_uuid),
            transaction,
        )

        order_id = cashier_orders._process_order(
            self.create_ui_order_data([(self.meal, 1)], {'state': 'draft'}, payments=[], uuid=order_uuid), False,
        )
        # An order still being keyed in has not recorded the payment.
        self.assertRecordValues(transaction, [{'pos_order_id': order_id, 'settled_date': False}])
        # Deleting the order keeps the transaction, as it may be the only trace of a payment.
        self.env['pos.order'].browse(order_id).unlink()
        self.assertRecordValues(transaction, [{'pos_order_id': False, 'pos_order_uuid': order_uuid}])

        # Once the order is stored as paid, the transaction behind its payment cannot pay again, unless it
        # is short of the order: then the merchant still has to settle the difference.
        for amount, settles in ((90, True), (50, False)):
            with self.subTest(amount=amount):
                order_uuid = str(uuid.uuid4())
                transaction = self._generate_transaction(order_uuid, amount, state='paid')
                order = self.env['pos.order'].browse(cashier_orders._process_order(
                    self.create_ui_order_data([(self.meal, 1)], payments=[(self.qrph_method, 90)], uuid=order_uuid),
                    False,
                ))
                self.assertEqual(order.state, 'paid')
                self.assertEqual(bool(transaction.settled_date), settles)

        # The orders of a company outside the Philippines are left alone.
        order_uuid = str(uuid.uuid4())
        transaction = self._generate_transaction(order_uuid, 90, state='paid')
        self.config.company_id.country_id = self.env.ref('base.us')
        cashier_orders._process_order(
            self.create_ui_order_data([(self.meal, 1)], payments=[(self.qrph_method, 90)], uuid=order_uuid), False,
        )
        self.assertRecordValues(transaction, [{'pos_order_id': False, 'settled_date': False}])

    def test_cashier_access(self):
        Transaction = self.env['l10n_ph.qrph.transaction']
        order_transaction = self._generate_transaction(str(uuid.uuid4()), 90)
        invoice = self.env['account.move'].create({'move_type': 'out_invoice'})
        Transaction.sudo().create({
            **Transaction._get_record_vals('account.move', str(invoice.id)),
            'bank_id': self.bank_qrph.id,
            'currency_id': self.config.currency_id.id,
            'amount': 90,
            'maya_payment_id': 'maya-invoice-payment',
            'qr_code_body': 'payload-for-maya-invoice-payment',
        })
        self.assertEqual(Transaction.with_user(self.cashier).search([]), order_transaction)

        # Only what Maya answers makes a transaction paid: a cashier must not be able to say it.
        with self.assertRaises(AccessError):
            order_transaction.with_user(self.cashier).write({'state': 'paid'})

        # The cashier still gets a transaction, as the customer is shown it before the order exists.
        order_uuid = str(uuid.uuid4())
        bank = self.bank_qrph.with_user(self.cashier).with_context(
            l10n_ph_qrph_model='pos.order',
            l10n_ph_qrph_model_uuid=order_uuid,
            l10n_ph_qrph_company_id=self.config.company_id.id,
        )
        with patch('requests.request') as request:
            request.return_value.json.return_value = {'paymentId': 'maya-generated', 'qrCodeBody': 'payload-generated'}
            qr_content = bank._get_qr_vals(
                const.QR_METHOD, 90, self.config.currency_id, self.env['res.partner'], 'Order', '',
            )

        self.assertEqual(qr_content, 'payload-generated')
        transaction = Transaction.search([('pos_order_uuid', '=', order_uuid)])
        self.assertRecordValues(transaction, [{
            'maya_payment_id': 'maya-generated',
            'company_id': self.config.company_id.id,
        }])

    @mute_logger('odoo.addons.l10n_ph_qrph_maya.models.l10n_ph_qrph_transaction')
    def test_verify_payment_status(self):
        method = self.qrph_method.with_user(self.cashier)
        company_id = self.config.company_id.id
        order_uuid = str(uuid.uuid4())
        # Without it, the point of sale cannot tell that a payment has to be checked with Maya.
        self.assertIn('qr_code_method', method._load_pos_data_fields(self.config))
        self.assertTrue(
            self.cash_pm1.with_user(self.cashier).l10n_ph_qrph_verify_payment_status(order_uuid, company_id, 90),
            "what is not a QRPH payment is always fine",
        )
        with self.assertRaises(UserError):
            method.l10n_ph_qrph_verify_payment_status(order_uuid, company_id, None)
        with self.assertRaises(UserError):
            method.l10n_ph_qrph_verify_payment_status(order_uuid, company_id, 90)

        transaction = self._generate_transaction(order_uuid, 90)
        with self.assertRaises(UserError):
            method.l10n_ph_qrph_verify_payment_status(order_uuid, company_id + 1000, 90)
        with patch(MAYA_REQUEST, return_value={'status': 'PENDING_PAYMENT'}):
            self.assertFalse(method.l10n_ph_qrph_verify_payment_status(order_uuid, company_id, 90))
        with patch(MAYA_REQUEST, return_value={'status': 'PAYMENT_SUCCESS'}):
            self.assertFalse(
                method.l10n_ph_qrph_verify_payment_status(order_uuid, company_id, 140),
                "a transaction generated for 90 does not pay 140",
            )
            self.assertTrue(method.l10n_ph_qrph_verify_payment_status(order_uuid, company_id, 90))
        # Only storing the paid order settles the transaction.
        self.assertRecordValues(transaction, [{'state': 'paid', 'settled_date': False}])

        # An order paid with two transactions, 70 then 30: the 30 is not received because the 70 was.
        split_uuid = str(uuid.uuid4())
        first = self._generate_transaction(split_uuid, 70, state='paid')
        second = self._generate_transaction(split_uuid, 30)
        with patch(MAYA_REQUEST, return_value={'status': 'PENDING_PAYMENT'}):
            self.assertFalse(method.l10n_ph_qrph_verify_payment_status(split_uuid, company_id, 30))
        with patch(MAYA_REQUEST, return_value={'status': 'PAYMENT_SUCCESS'}):
            self.assertTrue(method.l10n_ph_qrph_verify_payment_status(split_uuid, company_id, 30))
        self.assertEqual((first | second).mapped('state'), ['paid', 'paid'])

    def _generate_transaction(self, order_uuid, amount, state='pending'):
        """ Stand in for a transaction Maya generated for an order, at the amount it was generated for. """
        Transaction = self.env['l10n_ph.qrph.transaction']
        return Transaction.sudo().create({
            **Transaction._get_record_vals('pos.order', None, order_uuid),
            'bank_id': self.bank_qrph.id,
            'currency_id': self.config.currency_id.id,
            'amount': amount,
            'state': state,
            'maya_payment_id': f'maya-{order_uuid}-{amount}',
            'qr_code_body': f'payload-for-{order_uuid}-{amount}',
        })
