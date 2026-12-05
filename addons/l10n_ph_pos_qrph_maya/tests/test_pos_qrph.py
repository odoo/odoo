# Part of Odoo. See LICENSE file for full copyright and licensing details.
import uuid
from unittest.mock import patch

from odoo import fields
from odoo.exceptions import AccessError, UserError
from odoo.fields import Command
from odoo.tests import tagged
from odoo.tools import mute_logger

from odoo.addons.l10n_ph_pos_qrph_maya.tests.common import MAYA_REQUEST, TestL10nPhPosQrphCommon
from odoo.addons.l10n_ph_qrph_maya import const


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestL10nPhPosQrph(TestL10nPhPosQrphCommon):
    """ A cashier is shown a QRPH transaction for an order that is not stored until it is paid. """

    def test_link_transaction_to_order(self):
        """ The transaction is minted for an order that is not stored until it is paid. """
        order_uuid = str(uuid.uuid4())
        transaction = self._mint(order_uuid, 90)
        self.assertFalse(transaction.res_id, "there is no order to link yet")
        Transaction = self.env['l10n_ph.qrph.transaction']
        self.assertEqual(
            Transaction._get_latest_transaction('pos.order', None, self.env.company.id, order_uuid),
            transaction,
        )

        order = self._process_order(order_uuid)
        self.assertEqual(transaction.res_id, order.id)
        self.assertEqual(order.l10n_ph_qrph_transaction_ids, transaction)

        # Once the order is stored as paid, the transaction behind its payment cannot pay again.
        paid_uuid = str(uuid.uuid4())
        paid = self._mint(paid_uuid, 90, state='paid')
        paid_order = self._process_order(paid_uuid)
        self.assertFalse(paid.settled_date, "an order still being keyed in has not recorded the payment")
        self._pay_order(paid_order, 90)
        self.assertEqual(paid_order.state, 'paid')
        self.assertTrue(paid.settled_date)

        short_uuid = str(uuid.uuid4())
        short = self._mint(short_uuid, 50, state='paid')
        short_order = self._process_order(short_uuid)
        self._pay_order(short_order, 90)
        self.assertEqual(short_order.state, 'paid')
        self.assertFalse(short.settled_date, "the merchant still has to settle the difference")

    def test_cashier_access(self):
        Transaction = self.env['l10n_ph.qrph.transaction']
        order_transaction = self._mint(str(uuid.uuid4()), 90)
        Transaction.sudo().create({
            **Transaction._get_record_vals('account.move', '1'),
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
            request.return_value.json.return_value = {'paymentId': 'maya-minted', 'qrCodeBody': 'payload-minted'}
            qr_content = bank._get_qr_vals(const.QR_METHOD, 90, self.config.currency_id, self.env['res.partner'], 'Order', '')

        self.assertEqual(qr_content, 'payload-minted')
        transaction = Transaction.search([('pos_order_uuid', '=', order_uuid)])
        self.assertEqual(transaction.maya_payment_id, 'maya-minted')
        self.assertEqual(transaction.company_id, self.config.company_id)

    @mute_logger('odoo.addons.l10n_ph_qrph_maya.models.l10n_ph_qrph_transaction')
    def test_verify_payment_status(self):
        method = self.qrph_method.with_user(self.cashier)
        company_id = self.config.company_id.id
        order_uuid = str(uuid.uuid4())
        self.assertTrue(
            self.cash_pm1.with_user(self.cashier).l10n_ph_qrph_verify_payment_status(order_uuid, company_id, 90),
            "what is not a QRPH payment is always fine",
        )
        with self.assertRaises(UserError):
            method.l10n_ph_qrph_verify_payment_status(order_uuid, company_id, None)
        with self.assertRaises(UserError):
            method.l10n_ph_qrph_verify_payment_status(order_uuid, company_id, 90)

        transaction = self._mint(order_uuid, 90)
        with self.assertRaises(UserError):
            method.l10n_ph_qrph_verify_payment_status(order_uuid, company_id + 1000, 90)
        with patch(MAYA_REQUEST, return_value={'status': 'PENDING_PAYMENT'}):
            self.assertFalse(method.l10n_ph_qrph_verify_payment_status(order_uuid, company_id, 90))
        with patch(MAYA_REQUEST, return_value={'status': 'PAYMENT_SUCCESS'}):
            self.assertFalse(
                method.l10n_ph_qrph_verify_payment_status(order_uuid, company_id, 140),
                "a transaction minted for 90 does not pay 140",
            )
            self.assertTrue(method.l10n_ph_qrph_verify_payment_status(order_uuid, company_id, 90))
        self.assertEqual(transaction.state, 'paid')
        self.assertFalse(transaction.settled_date, "only storing the paid order settles the transaction")

        # An order paid with two codes, 70 then 30: the 30 is not received because the 70 was.
        split_uuid = str(uuid.uuid4())
        first = self._mint(split_uuid, 70, state='paid')
        second = self._mint(split_uuid, 30)
        with patch(MAYA_REQUEST, return_value={'status': 'PENDING_PAYMENT'}):
            self.assertFalse(method.l10n_ph_qrph_verify_payment_status(split_uuid, company_id, 30))
        with patch(MAYA_REQUEST, return_value={'status': 'PAYMENT_SUCCESS'}):
            self.assertTrue(method.l10n_ph_qrph_verify_payment_status(split_uuid, company_id, 30))
        self.assertEqual((first | second).mapped('state'), ['paid', 'paid'])

    def _mint(self, order_uuid, amount, state='pending'):
        """ Stand in for a transaction Maya handed out for an order, at the amount it was minted for. """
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

    def _order_vals(self, order_uuid):
        return {
            'uuid': order_uuid,
            'company_id': self.config.company_id.id,
            'session_id': self.pos_session.id,
            'amount_total': 90,
            'amount_paid': 90,
            'amount_tax': 0,
            'amount_return': 0,
        }

    def _process_order(self, order_uuid):
        """ Store a draft order the way the point of sale does, with no more access than a cashier. """
        cashier_orders = self.env['pos.order'].with_user(self.cashier)
        return self.env['pos.order'].browse(cashier_orders._process_order({
            **self._order_vals(order_uuid),
            'state': 'draft',
            'lines': [Command.create({
                'product_id': self.meal.id,
                'qty': 1,
                'price_unit': 90,
                'price_subtotal': 90,
                'price_subtotal_incl': 90,
                'tax_ids': False,
            })],
        }, False))

    def _pay_order(self, order, amount):
        """ Store the order again, as the point of sale does once it is paid with QRPH. """
        vals = self._order_vals(order.uuid)
        self.env['pos.order'].with_user(self.cashier)._process_order({
            **vals,
            'state': 'paid',
            'payment_ids': [Command.create({
                'amount': amount,
                'payment_date': fields.Datetime.now(),
                'payment_method_id': self.qrph_method.id,
            })],
        }, order)
