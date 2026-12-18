# Part of Odoo. See LICENSE file for full copyright and licensing details.
from unittest.mock import patch

from odoo.fields import Command
from odoo.tests import tagged
from odoo.tools import format_amount

from odoo.addons.l10n_ph_pos_qrph_maya.tests.common import MAYA_REQUEST, TestL10nPhPosQrphCommon


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestL10nPhKioskQrph(TestL10nPhPosQrphCommon):
    """ A kiosk customer is alone with the screen, so nothing they do to it may settle their order.

    Maya has no way of taking a transaction back once it is generated, which is what these tests are
    about: a transaction the kiosk gave up on stays payable for as long as Maya honours it, and what it
    was generated for is not necessarily what the order ended up costing.
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.config.self_ordering_mode = 'kiosk'
        # The kiosk acts as the default user of its configuration.
        cls.config.self_ordering_default_user_id = cls.cashier
        cls.kiosk_method = cls.qrph_method.with_user(cls.cashier)

        cls.snack = cls.create_product("Snack", cls.categ_basic, 10.0)

    def test_short_transaction_does_not_settle_grown_order(self):
        """ The customer is shown a QR code, goes back to their order, adds to it, and pays it.

        That transaction is payable — Maya cannot take it back — but it no longer buys this order, so
        settling on it would hand over the difference.
        """
        order = self._create_kiosk_order(self.snack)
        self.assertEqual(order.amount_total, 10)
        cheap_transaction = self._generate_transaction(order, 10, 'maya-cheap')

        order.write({'lines': [self._line_vals(self.meal)]})
        self._recompute_order(order)
        self.assertEqual(order.amount_total, 100)
        self._generate_transaction(order, 100, 'maya-real')

        with self._patch_maya_request('maya-cheap'), self._patch_send_payment_result() as send_payment_result:
            self.assertFalse(self.kiosk_method._l10n_ph_kiosk_qrph_settle_if_paid(order))

        send_payment_result.assert_not_called()
        # The order is not bought by a transaction generated for a tenth of it.
        self.assertRecordValues(order, [{'state': 'draft', 'payment_ids': []}])
        # The money did reach Maya, so the merchant has to be able to see it and refund it.
        self.assertRecordValues(cheap_transaction, [{'state': 'paid', 'settled_date': False}])
        self.assertTrue(
            any('short of the' in (message.body or '') for message in order.message_ids),
            "the merchant is told on the order",
        )

        # The kiosk is told as well, otherwise the customer who paid is only ever told that nothing
        # was received.
        with self._patch_maya_request('maya-cheap'):
            result = self.kiosk_method.l10n_ph_kiosk_qrph_verify_payment(order.uuid)
        self.assertFalse(result['paid'])
        self.assertEqual(result['short_payment']['received'], format_amount(self.env, 10, order.currency_id))
        self.assertEqual(result['short_payment']['total'], format_amount(self.env, 100, order.currency_id))

    def test_covering_transaction_settles_once(self):
        """ A transaction covering the order pays it, only once, and the merchant is told of any excess.

        The customer was shown a QR code for 100, went back and removed the snack, and paid it.
        """
        order = self._create_kiosk_order(self.meal)
        transaction = self._generate_transaction(order, 100, 'maya-real')

        with self._patch_maya_request('maya-real'), self._patch_send_payment_result() as send_payment_result:
            self.assertTrue(self.kiosk_method._l10n_ph_kiosk_qrph_settle_if_paid(order))

        send_payment_result.assert_called_once_with('Success')
        self.assertEqual(order.state, 'paid')
        self.assertEqual(sum(order.payment_ids.mapped('amount')), 90)
        self.assertTrue(transaction.settled_date)
        self.assertTrue(
            any('more than the' in (message.body or '') for message in order.message_ids),
            "the merchant is told on the order, to refund the difference",
        )

        # The customer may ask about their payment again: the kiosk is told again, so that it gets
        # to the receipt even if it missed the first answer, and the order still has one payment.
        payments = order.payment_ids
        with self._patch_maya_request('maya-real'), self._patch_send_payment_result() as send_payment_result:
            self.assertTrue(self.kiosk_method._l10n_ph_kiosk_qrph_settle_if_paid(order))
        send_payment_result.assert_called_once_with('Success')
        self.assertEqual(order.payment_ids, payments)

    def _create_kiosk_order(self, product):
        """ Return a draft kiosk order, which is what the kiosk stores before showing a QR code. """
        order = self.env['pos.order'].create({
            'company_id': self.config.company_id.id,
            'session_id': self.pos_session.id,
            'amount_total': 0,
            'amount_paid': 0,
            'amount_tax': 0,
            'amount_return': 0,
            'lines': [self._line_vals(product)],
        })
        self._recompute_order(order)
        return order

    def _line_vals(self, product):
        return Command.create({
            'product_id': product.id,
            'qty': 1,
            'price_unit': product.lst_price,
            'price_subtotal': product.lst_price,
            'price_subtotal_incl': product.lst_price,
            'tax_ids': False,
        })

    def _recompute_order(self, order):
        order.lines._onchange_amount_line_all()
        order._compute_prices()

    def _generate_transaction(self, order, amount, maya_payment_id):
        """ Stand in for a transaction Maya generated for an order, at the amount it was generated for. """
        Transaction = self.env['l10n_ph.qrph.transaction']
        return Transaction.sudo().create({
            **Transaction._get_record_vals('pos.order', order.id, order.uuid),
            'bank_id': self.bank_qrph.id,
            'currency_id': order.currency_id.id,
            'amount': amount,
            'maya_payment_id': maya_payment_id,
            'qr_code_body': f'payload-for-{maya_payment_id}',
        })

    def _patch_send_payment_result(self):
        """ Record what the kiosk is sent on the bus about the payment of its order. """
        return patch.object(self.env.registry['pos.order'], '_send_payment_result', autospec=False)

    def _patch_maya_request(self, paid_maya_payment_id):
        """ Have Maya report one transaction paid and every other one still waiting to be scanned. """
        return patch(MAYA_REQUEST, side_effect=lambda endpoint, payload=None: {
            'status': 'PAYMENT_SUCCESS' if paid_maya_payment_id in endpoint else 'PENDING_PAYMENT',
        })
