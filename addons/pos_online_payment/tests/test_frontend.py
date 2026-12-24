# Part of Odoo. See LICENSE file for full copyright and licensing details.
import uuid
from unittest.mock import patch

from odoo import fields
from odoo.fields import Command
from odoo.tools import mute_logger
from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.addons.point_of_sale.tests.test_frontend import TestPointOfSaleHttpCommon
from odoo.addons.mail.tests.common import mail_new_test_user
from odoo.addons.pos_online_payment.tests.online_payment_common import OnlinePaymentCommon
from odoo.addons.account.models.account_payment_method import AccountPaymentMethod
from odoo.addons.point_of_sale.tests.common import archive_products
from odoo.exceptions import UserError

import odoo.tests


@odoo.tests.tagged('post_install', '-at_install', 'is_tour')
class TestUi(TestPointOfSaleHttpCommon, OnlinePaymentCommon):

    _test_user_groups = None  # FIXME list needed groups

    def _get_url(self):
        return f"/pos/ui/{self.pos_config.id}"

    def start_pos_tour(self, tour_name, login="pos_user", **kwargs):
        self.start_tour(self._get_url(), tour_name, login=login, **kwargs)

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.user.group_ids |= cls.env.ref('point_of_sale.group_pos_manager')
        # Code from addons/account_payment/tests/common.py:
        Method_get_payment_method_information = AccountPaymentMethod._get_payment_method_information

        def _get_payment_method_information(self):
            res = Method_get_payment_method_information(self)
            res['none'] = {'mode': 'multi', 'type': ('bank',)}
            return res

        with patch.object(AccountPaymentMethod, '_get_payment_method_information', _get_payment_method_information):
            cls.env['account.payment.method'].sudo().create({
                'name': 'Dummy method',
                'code': 'none',
                'payment_type': 'inbound'
            })
        # End of code from addons/account_payment/tests/common.py

        # Code inspired by addons/point_of_sale/tests/common.py:
        cls.company = cls.company_data['company']
        cls.cash_journal = cls.env['account.journal'].create({
            'name': 'Cash Journal for POS OP Test',
            'type': 'cash',
            'company_id': cls.company.id,
            'code': 'POPCH',
            'sequence': 10,
        })

        cls.old_account_default_pos_receivable_account_id = cls.company.account_default_pos_receivable_account_id
        cls.account_default_pos_receivable_account_id = cls.env['account.account'].create({
            'code': 'X1012.POSOP',
            'name': 'Debtors - (POSOP)',
            'account_type': 'asset_receivable',
        })
        cls.company.account_default_pos_receivable_account_id = cls.account_default_pos_receivable_account_id
        cls.receivable_cash_account = cls.copy_account(cls.company.account_default_pos_receivable_account_id, {'name': 'POS OP Test Receivable Cash'})

        cls.cash_payment_method = cls.env['pos.payment.method'].create({
            'name': 'Cash',
            'type': 'cash',
            'journal_id': cls.cash_journal.id,
            'receivable_account_id': cls.receivable_cash_account.id,
            'company_id': cls.company.id,
        })
        # End of code inspired by addons/point_of_sale/tests/common.py

        cls.payment_provider = cls.provider # The dummy_provider used by the tests of the 'payment' module.

        cls.payment_provider_old_company_id = cls.payment_provider.company_id.id
        cls.payment_provider_old_journal_id = cls.payment_provider.journal_id.id
        cls.payment_provider.write({
            'company_id': cls.company.id,
            'journal_id': cls.company_data['default_journal_bank'].id,
        })

        cls.online_payment_method = cls.env['pos.payment.method'].create({
            'name': 'Online payment',
            'type': 'online',
            'online_payment_provider_ids': [Command.set([cls.payment_provider.id])],
        })

        cls.sales_journal = cls.env['account.journal'].create({
            'name': 'Sales Journal for POS OP Test',
            'code': 'POPSJ',
            'type': 'sale',
            'company_id': cls.company.id
        })

        cls.pos_config = cls.env['pos.config'].create({
            'name': 'POS OP Test Shop',
            'module_pos_restaurant': False,
            'journal_id': cls.sales_journal.id,
            'payment_method_ids': [Command.link(cls.cash_payment_method.id), Command.link(cls.online_payment_method.id)],
        })

        # Code from addons/point_of_sale/tests/test_frontend.py:
        cls.pos_user = mail_new_test_user(
            cls.env,
            email="pos_op_user@test.com",
            groups="base.group_user,point_of_sale.group_pos_user,account.group_account_invoice",
            login="pos_op_user",
            name="A simple PoS man!",
            tz="Europe/Brussels",
        )

        # End of code from addons/point_of_sale/tests/test_frontend.py

        archive_products(cls.env)

        pos_categ_misc = cls.env['pos.category'].create({
            'name': 'Miscellaneous',
        })
        cls.letter_tray = cls.env['product.product'].create({
            'name': 'Letter Tray',
            'is_storable': True,
            'available_in_pos': True,
            'list_price': 4.8,
            'taxes_id': False,
            'pos_categ_ids': [(4, pos_categ_misc.id)],
        })

    # Code from addons/account_payment/tests/common.py
    @classmethod
    def _prepare_provider(cls, provider_code='none', company=None, update_values=None):
        """ Override of `payment` to prepare and return the first provider matching the given
        provider and company.

        If no provider is found in the given company, we duplicate the one from the base company.
        All other providers belonging to the same company are disabled to avoid any interferences.

        :param str provider_code: The code of the provider to prepare.
        :param recordset company: The company of the provider to prepare, as a `res.company` record.
        :param dict update_values: The values used to update the provider.
        :return: The provider to prepare, if found.
        :rtype: recordset of `payment.provider`
        """
        provider = super()._prepare_provider(provider_code, company, update_values)
        if not provider.journal_id:
            provider.journal_id = cls.env['account.journal'].search(
                [('company_id', '=', provider.company_id.id), ('type', '=', 'bank')],
                limit=1,
            )
        return provider
    # End of code from addons/account_payment/tests/common.py

    def setUp(self):
        self.enable_post_process_patcher = False

        super(TestUi, self).setUp()

        self.assertTrue(self.company)
        self.assertTrue(self.cash_journal)
        self.assertTrue(self.account_default_pos_receivable_account_id)
        self.assertTrue(self.receivable_cash_account)
        self.assertTrue(self.sales_journal)
        self.assertTrue(self.cash_payment_method)
        self.assertTrue(self.payment_provider)
        self.assertTrue(self.online_payment_method)
        self.assertTrue(self.pos_config)
        self.assertTrue(self.pos_user)

    def _open_session_fake_cashier_unpaid_order(self):
        self.pos_config.with_user(self.pos_user).open_ui()

        current_session = self.pos_config.current_session_id
        current_session.set_opening_control(0, None)

        # Simulate a cashier saving an unpaid order on the server
        product = self.letter_tray
        order_uid = '00055-001-0001'
        order_pos_reference = 'Order ' + order_uid

        untax, atax = self.compute_tax(product, product.list_price)
        order_data = {
            'uuid': order_uid,
            'name': order_pos_reference,
            'session_id': current_session.id,
            'user_id': self.pos_user.id,
            'partner_id': False,
            'access_token': str(uuid.uuid4()),
            'amount_paid': 0,
            'amount_return': 0,
            'state': 'draft',
            'amount_tax': atax,
            'amount_total': untax + atax,
            'date_order': fields.Datetime.to_string(fields.Datetime.now()),
            'fiscal_position_id': False,
            'lines': [[0, 0, {
                'product_id': product.id,
                'qty': 1,
                'discount': 0,
                'tax_ids': [(6, 0, product.taxes_id.ids)],
                'price_unit': product.list_price,
                'price_subtotal': untax,
                'price_subtotal_incl': untax + atax,
            }]],
            'payment_ids': [],
        }

        create_result = self.env['pos.order'].with_user(self.pos_user).sync_from_ui([order_data])
        self.assertEqual(len(current_session.order_ids), 1)
        order_id = next(result_order_data for result_order_data in create_result['pos.order'] if result_order_data['uuid'] == order_uid)['id']

        order = self.env['pos.order'].search([('id', '=', order_id)])
        self.assertEqual(order.state, 'draft')
        return order

    def _test_fake_customer_online_payment(self, payments_amount=1, cashier_request_for_remaining=True):
        order = self._open_session_fake_cashier_unpaid_order()
        current_session = self.pos_config.current_session_id

        amount_per_payment = order.amount_total / payments_amount
        for i in range(payments_amount):
            if i != payments_amount - 1 or cashier_request_for_remaining:
                # Simulate the cashier requesting an online payment for the order
                op_data = order.with_user(self.pos_user).get_and_set_online_payments_data(amount_per_payment)
                self.assertEqual(op_data['id'], order.id)
                self.assertTrue('paid_order' not in op_data)

            # Simulate the customer paying the order online
            self._fake_online_payment(order.id, order.access_token, self.payment_provider.id)

        self.assertEqual(order.state, 'paid')
        op_data = order.with_user(self.pos_user).get_and_set_online_payments_data()
        self.assertEqual(op_data['id'], order.id)
        self.assertTrue('paid_order' in op_data)

        # Simulate the cashier closing the session (to detect eventual accounting issues)
        cash_pm = self.pos_config._get_cash_payment_method()
        closing_data = current_session.get_closing_control_data()
        cash_details = closing_data['default_cash_details']
        expected_cashbox_amount = cash_details['payment_amount']
        close_result = current_session.close_session_from_ui({cash_pm.id: expected_cashbox_amount})

        self.assertTrue(close_result['status'])
        self.assertEqual(current_session.state, 'closed', 'Session was not properly closed')

        self.assertEqual(order.state, 'done', "Validated order has payment of " + str(order.amount_paid) + " and total of " + str(order.amount_total))

    # Code from addons/point_of_sale/tests/test_point_of_sale_flow.py
    def compute_tax(self, product, price, qty=1, taxes=None):
        if not taxes:
            taxes = product.taxes_id.filtered(lambda t: t.company_id.id == self.env.company.id)
        currency = self.pos_config.currency_id
        res = taxes.compute_all(price, currency, qty, product=product)
        untax = res['total_excluded']
        return untax, sum(tax.get('amount', 0.0) for tax in res['taxes'])
    # End of code from addons/point_of_sale/tests/test_point_of_sale_flow.py

    def test_1_online_payment_with_cashier(self):
        self._test_fake_customer_online_payment(payments_amount=1, cashier_request_for_remaining=True)

    def test_1_online_payment_without_cashier(self):
        self._test_fake_customer_online_payment(payments_amount=1, cashier_request_for_remaining=False)

    def test_2_online_payments_with_cashier(self):
        self._test_fake_customer_online_payment(payments_amount=2, cashier_request_for_remaining=True)

    def test_invalid_access_token(self):
        order = self._open_session_fake_cashier_unpaid_order()

        with mute_logger('odoo.http'): # Mutes "The provided order or access token is invalid." online payment portal error.
            self.assertRaises(AssertionError, self._fake_open_pos_order_pay_page, order.id, order.access_token[:-1])
            self.assertRaises(AssertionError, self._fake_open_pos_order_pay_page, order.id, '')

            self.assertRaises(AssertionError, self._fake_open_pos_order_pay_confirmation_page, order.id, order.access_token[:-1], 1)
            self.assertRaises(AssertionError, self._fake_open_pos_order_pay_confirmation_page, order.id, '', 1)

        self.assertEqual(order.state, 'draft')

    def test_errors_tour(self):
        self.pos_config.with_user(self.pos_user).open_ui()
        self.start_pos_tour('OnlinePaymentErrorsTour', login="pos_op_user")

    def test_refuse_online_payment_without_accounting_payment(self):
        """
        Test that a an order can not be paid through an online payment method from the backend
        when no accounting payment are set for this payment method. Ensure that it will raise
        an error as soon as it is tried as it is not supported yet. Also ensures that we can still
        close the session afterwards, as it is a side effect of not throwing the error.
        """
        self.main_pos_config.open_ui()
        session = self.main_pos_config.current_session_id
        try:
            self.env["pos.order"].sync_from_ui([{
                "amount_paid": 1180,
                "amount_tax": 180,
                "amount_return": 0,
                "amount_total": 1180,
                "lines": [
                    Command.create({
                        "price_unit": 1000.0,
                        "product_id": self.letter_tray.id,
                        "price_subtotal": 1000.0,
                        "price_subtotal_incl": 1180.0,
                        "qty": 1,
                    }),
                ],
                "name": "Order 12345-123-1234",
                "session_id": session.id,
                "payment_ids": [
                    Command.create({
                        "amount": 1180,
                        "name": fields.Datetime.now(),
                        "payment_method_id": self.online_payment_method.id,
                    }),
                ],
                "uuid": "12345-123-1234",
            }])
            self.fail("An error should be raised if no accounting payment has been set")
        except UserError as e:
            self.assertIn("Cannot create a POS online payment without an accounting payment", str(e))
            # Make sure that we can close the session
            session.order_ids.filtered(lambda o: o.state == 'draft').unlink()
            session.close_session_from_ui()
            self.assertEqual(session.state, 'closed')

    def test_selected_customer_after_adding_payment_sync(self):
        """ Test that the selected customer is kept after adding an online payment."""
        self.pos_config.with_user(self.pos_admin).open_ui()
        self.start_pos_tour('test_selected_customer_after_adding_payment_sync', login="pos_admin")
        order = self.pos_config.current_session_id.order_ids.sorted(lambda o: o.id, reverse=True)[0]
        self.assertEqual(order.partner_id.name, "A simple PoS man!", "The selected customer was not kept after adding an online payment.")
        self.assertEqual(order.state, "draft", "The order should still be in draft state.")
        self.assertEqual(len(order.payment_ids), 0, "There should be no payment line in the order.")

    def test_payment_method_customer_required(self):
        """
        Test that the data sent to the pos contains the information needed to identify
        which payment method requires a customer.
        """
        self.env['res.partner'].create({'name': 'A Test Partner'})
        online_pm = self.pos_config.payment_method_ids.search([('type', '=', 'online')], limit=1)
        self.pos_config.with_user(self.pos_admin).open_ui()

        def _get_customer_required_providers_code_patch(self):
            return ['none']

        with patch.object(self.env.registry.models['pos.payment.method'], "_get_customer_required_providers_code", _get_customer_required_providers_code_patch):
            loaded_data = self.pos_config.current_session_id.load_data({'only_records': True})
            config_online_pm_data = [record.get('_customer_required') for record in loaded_data['pos.payment.method'] if record['id'] == online_pm.id]
            self.assertTrue(all(config_online_pm_data))
            self.start_pos_tour('test_payment_method_customer_required')

    def test_online_payment_with_cash_rounding_only_cash_method(self):
        """ With cash rounding only for cash payment methods, the online payment
            must settle the exact residual (total 15.28, cash 10.00 -> 5.28
            online, not 5.30) and the order must then be considered paid.
        """
        rounding_method = self.env['account.cash.rounding'].create({
            'name': 'Rounding 0.05 HALF-UP',
            'rounding': 0.05,
            'rounding_method': 'HALF-UP',
            'strategy': 'add_invoice_line',
            'profit_account_id': self.company.default_cash_difference_income_account_id.id,
            'loss_account_id': self.company.default_cash_difference_expense_account_id.id,
        })
        self.pos_config.write({
            'rounding_method': rounding_method.id,
            'cash_rounding': True,
            'only_round_cash_method': True,
        })
        product = self.env['product.product'].create({
            'name': 'OP Cash Rounding Product',
            'available_in_pos': True,
            'list_price': 15.28,
            'taxes_id': False,
        })

        self.pos_config.with_user(self.pos_user).open_ui()
        current_session = self.pos_config.current_session_id
        current_session.set_opening_control(0, None)

        # Simulate a cashier saving a draft order with a cash payment of 10.00
        order_uid = '00077-001-0001'
        order_data = {
            'uuid': order_uid,
            'name': 'Order ' + order_uid,
            'session_id': current_session.id,
            'user_id': self.pos_user.id,
            'partner_id': False,
            'access_token': str(uuid.uuid4()),
            'amount_paid': 10.0,
            'amount_return': 0,
            'state': 'draft',
            'amount_tax': 0,
            'amount_total': 15.28,
            'date_order': fields.Datetime.to_string(fields.Datetime.now()),
            'fiscal_position_id': False,
            'lines': [[0, 0, {
                'product_id': product.id,
                'qty': 1,
                'discount': 0,
                'tax_ids': [],
                'price_unit': 15.28,
                'price_subtotal': 15.28,
                'price_subtotal_incl': 15.28,
            }]],
            'payment_ids': [[0, 0, {
                'amount': 10.0,
                'payment_method_id': self.cash_payment_method.id,
            }]],
        }
        create_result = self.env['pos.order'].with_user(self.pos_user).sync_from_ui([order_data])
        order_id = next(result_order_data for result_order_data in create_result['pos.order'] if result_order_data['uuid'] == order_uid)['id']
        order = self.env['pos.order'].browse(order_id)
        self.assertEqual(order.state, 'draft')
        self.assertAlmostEqual(order.amount_paid, 10.0)

        # The amount to pay online is the exact residual, not rounded
        self.assertAlmostEqual(order.get_amount_unpaid(), 5.28)

        # Simulate the cashier requesting an online payment for the residual
        op_data = order.with_user(self.pos_user).get_and_set_online_payments_data(5.28)
        self.assertEqual(op_data['id'], order.id)
        self.assertTrue('paid_order' not in op_data)
        self.assertTrue('deleted' not in op_data)
        self.assertAlmostEqual(op_data['amount_unpaid'], 5.28)
        self.assertAlmostEqual(order.next_online_payment_amount, 5.28)

        # Simulate the customer paying the residual online
        self._fake_online_payment(order.id, order.access_token, self.payment_provider.id)

        self.assertEqual(order.state, 'paid')
        self.assertAlmostEqual(order.amount_paid, 15.28)

        # Simulate the cashier closing the session (to detect eventual accounting issues)
        cash_pm = self.pos_config._get_cash_payment_method()
        total_cash_payment = sum(current_session.order_ids.filtered(lambda o: o.state != 'cancel').payment_ids.filtered(lambda payment: payment.payment_method_id.type == 'cash').mapped('amount'))
        current_session.close_session_from_ui({cash_pm.id: total_cash_payment})
        self.assertEqual(current_session.state, 'closed', 'Session was not properly closed')
        self.assertEqual(order.state, 'done')

    def _sync_draft_order(self, order_uid, payment_commands):
        amount_paid = sum(command[2]['amount'] for command in payment_commands)
        create_result = self.env['pos.order'].with_user(self.pos_user).sync_from_ui([{
            'uuid': order_uid,
            'name': 'Order ' + order_uid,
            'session_id': self.pos_config.current_session_id.id,
            'user_id': self.pos_user.id,
            'partner_id': False,
            'access_token': str(uuid.uuid4()),
            'amount_paid': amount_paid,
            'amount_return': 0,
            'state': 'draft',
            'amount_tax': 0,
            'amount_total': 4.8,
            'date_order': fields.Datetime.to_string(fields.Datetime.now()),
            'fiscal_position_id': False,
            'lines': [Command.create({
                'product_id': self.letter_tray.id,
                'qty': 1,
                'discount': 0,
                'tax_ids': [],
                'price_unit': 4.8,
                'price_subtotal': 4.8,
                'price_subtotal_incl': 4.8,
            })],
            'payment_ids': payment_commands,
        }])
        order_id = next(order_data['id'] for order_data in create_result['pos.order'] if order_data['uuid'] == order_uid)
        return self.env['pos.order'].browse(order_id)

    def test_online_payment_invoiced_order_and_session_closing(self):
        invoiced_order = self._open_session_fake_cashier_unpaid_order()
        current_session = self.pos_config.current_session_id
        invoiced_order.write({'partner_id': self.partner_full.id, 'to_invoice': True})
        invoiced_order.with_user(self.pos_user).get_and_set_online_payments_data(invoiced_order.amount_total)
        self._fake_online_payment(invoiced_order.id, invoiced_order.access_token, self.payment_provider.id)

        invoice = invoiced_order.account_move
        self.assertEqual(invoiced_order.state, 'paid')
        self.assertEqual(invoiced_order.amount_paid, 4.8)
        self.assertEqual(invoice.state, 'posted')
        self.assertEqual(invoice.amount_total, 4.8)
        self.assertEqual(invoice.payment_state, invoice._get_invoice_in_payment_state())
        self.assertEqual(invoiced_order.payment_ids.online_account_payment_id.reconciled_invoice_ids, invoice)

        mixed_order = self._sync_draft_order('00055-001-0002', [Command.create({
            'amount': 2.0,
            'payment_method_id': self.cash_payment_method.id,
        })])
        mixed_order.with_user(self.pos_user).get_and_set_online_payments_data(2.8)
        self._fake_online_payment(mixed_order.id, mixed_order.access_token, self.payment_provider.id)
        self.assertEqual(mixed_order.state, 'paid')
        self.assertEqual(mixed_order.amount_paid, 4.8)
        self.assertEqual(mixed_order.payment_ids.online_account_payment_id.amount, 2.8)

        later_invoiced_order = self._sync_draft_order('00055-001-0003', [])
        later_invoiced_order.with_user(self.pos_user).get_and_set_online_payments_data(4.8)
        self._fake_online_payment(later_invoiced_order.id, later_invoiced_order.access_token, self.payment_provider.id)
        self.assertEqual(later_invoiced_order.state, 'paid')
        later_invoiced_order.partner_id = self.partner_full
        later_invoiced_order.with_user(self.pos_user).action_pos_order_invoice()

        later_invoice = later_invoiced_order.account_move
        self.assertEqual(later_invoice.amount_total, 4.8)
        self.assertEqual(later_invoice.payment_state, later_invoice._get_invoice_in_payment_state())

        current_session.close_session_from_ui({self.cash_payment_method.id: 2.0})

        self.assertEqual(current_session.state, 'closed')
        self.assertEqual(mixed_order.state, 'done')
        receivable = current_session._get_receivable_account()
        closing_move = current_session.sale_move_ids
        self.assertEqual(closing_move.state, 'posted')
        self.assertTrue(closing_move.line_ids.filtered(lambda line: line.account_id == receivable))
        self.assertEqual(self.env['account.move.line'].search_count([
            ('account_id', '=', receivable.id),
            ('parent_state', '=', 'posted'),
            ('reconciled', '=', False),
        ]), 0)

    def test_no_second_online_payment_before_post_processing(self):
        order = self._open_session_fake_cashier_unpaid_order()
        payment_context = self._fake_open_pos_order_pay_page(order.id, order.access_token)
        route_values = {
            'amount': payment_context['amount'],
            'access_token': payment_context['access_token'],
            'landing_route': payment_context['landing_route'],
            'provider_id': self.provider.id,
            'payment_method_id': self.payment_method_id,
            'token_id': None,
            'flow': 'direct',
            'tokenization_requested': False,
        }
        processing_values = self._fake_request_pos_order_pay_transaction_page(order.id, route_values)
        self._update_transaction(self._get_tx(processing_values['reference']), state='done')

        result = self._fake_request_pos_order_pay_transaction_page(order.id, route_values)
        self.assertTrue(result.get('pos_online_payment_nothing_to_pay'))
        self.assertEqual(self.env['payment.transaction'].search_count([('pos_order_id', '=', order.id)]), 1)

    def test_restaurant_online_payment_flow(self):
        self.pos_config.with_user(self.pos_admin).open_ui()
        self.start_pos_tour('RestaurantOnlinePaymentTour', login="pos_admin")
        order = self.pos_config.current_session_id.order_ids.sorted(lambda o: o.id, reverse=True)[0]
        self.assertEqual(order.state, "paid", "The order should be paid.")
        self.assertEqual(len(order.payment_ids), 1, "There should be one payment line in the order.")
        self.assertEqual(order.payment_ids[0].payment_method_id.id, self.cash_payment_method.id, "The payment should be Cash.")

    @classmethod
    def tearDownClass(cls):
        # Restore company values after the tests
        cls.company.account_default_pos_receivable_account_id = cls.old_account_default_pos_receivable_account_id

        # Restore dummy_provider values after the tests
        cls.payment_provider.write({
            'company_id': cls.payment_provider_old_company_id,
            'journal_id': cls.payment_provider_old_journal_id,
        })

        # The online payment method cannot be deleted because it is used by a payment in the database.
        # It would require to delete the paid orders of the tests, the corresponding accounting, the session data...
        cls.pos_config.payment_method_ids = [Command.unlink(cls.online_payment_method.id)]
        cls.cash_payment_method.unlink()
        cls.receivable_cash_account.unlink()
        cls.cash_journal.unlink()
