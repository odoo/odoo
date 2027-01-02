import copy
import odoo

from freezegun import freeze_time
from unittest.mock import patch
from odoo import fields
from odoo.fields import Command
from odoo.tests import Form
from datetime import datetime, timedelta
from odoo.addons.point_of_sale.tests.common import CommonPosTest
from odoo.exceptions import ValidationError, UserError


@odoo.tests.tagged('post_install', '-at_install')
class TestPointOfSaleFlow(CommonPosTest):

    def setup_tags(self):
        tags = self.env['account.account.tag'].create([
            {
                'name': f"tag{i}",
                'applicability': 'taxes',
                'country_id': self.company_data['company'].country_id.id,
            }
            for i in range(1, 5)
        ])
        self.twenty_dollars_with_15_excl.taxes_id = [Command.set(self.tax_sale_a.ids)]
        self.tax_sale_a.invoice_repartition_line_ids.filtered(
            lambda l: l.repartition_type == 'base').write({'tag_ids': tags[0].ids})
        self.tax_sale_a.invoice_repartition_line_ids.filtered(
            lambda l: l.repartition_type == 'tax').write({'tag_ids': tags[1].ids})
        self.tax_sale_a.refund_repartition_line_ids.filtered(
            lambda l: l.repartition_type == 'base').write({'tag_ids': tags[2].ids})
        self.tax_sale_a.refund_repartition_line_ids.filtered(
            lambda l: l.repartition_type == 'tax').write({'tag_ids': tags[3].ids})

        return tags

    def test_order_refund(self):
        self.pos_config_usd.open_ui()

        # The amount_total will be 30 with 3.52 taxes included
        order, refund = self.create_backend_pos_order({
            'line_data': [
                {'product_id': self.ten_dollars_with_10_incl.product_variant_id.id},
                {'product_id': self.twenty_dollars_with_10_incl.product_variant_id.id},
            ],
            'payment_data': [
                {'payment_method_id': self.cash_payment_method.id, 'amount': 10},
                {'payment_method_id': self.bank_payment_method.id, 'amount': 20},
            ],
            'refund_data': [
                {'payment_method_id': self.cash_payment_method.id, 'amount': -30},
            ]
        })

        self.assertAlmostEqual(order.amount_total, order.amount_paid)
        self.assertEqual(refund.state, 'paid', "The refund is not marked as paid")
        self.assertTrue(refund.payment_ids.payment_method_id.is_cash_count)
        # refund lines should be positive
        self.assertEqual(refund.lines[0].price_subtotal_incl, 10.0)
        self.assertEqual(refund.lines[1].price_subtotal_incl, 20.0)

        current_session = self.pos_config_usd.current_session_id
        total_cash_payment = sum(current_session.mapped('order_ids.payment_ids').filtered(
            lambda payment: payment.payment_method_id.type == 'cash').mapped('amount')
        )
        current_session.post_closing_cash_details(total_cash_payment)
        current_session.close_session_from_ui()
        self.assertEqual(current_session.state, 'closed')

    def test_refund_multiple_payment_rounding(self):
        """
            This test makes sure that the refund amount always correspond to what
            has been paid in the original order. In this example we have a
            rounding, so we pay 5 in bank that is not rounded, then we pay the
            rest in cash that is rounded. This sum up to 10 paid, so the refund
            should be 10.
        """
        self.account_cash_rounding_down.rounding = 5.0
        self.pos_config_usd.write({
            'rounding_method': self.account_cash_rounding_down.id,
            'cash_rounding': True,
        })

        self.pos_config_usd.open_ui()
        # order total will be 11.5 with 1.5 taxes excluded, with rounding 10 should be paid
        order, refund = self.create_backend_pos_order({
            'line_data': [
                {'product_id': self.ten_dollars_with_15_excl.product_variant_id.id},
            ],
            'payment_data': [
                {'payment_method_id': self.bank_payment_method.id, 'amount': 5},
                {'payment_method_id': self.cash_payment_method.id},
            ],
            'refund_data': [
                {'payment_method_id': self.cash_payment_method.id, 'amount': -10},
            ]
        })

        self.assertEqual(order.amount_paid, 10.0)
        self.assertEqual(order.state, 'paid')
        self.assertEqual(refund.amount_paid, -10.0)
        self.assertEqual(refund.state, 'paid')

    def test_order_partial_refund_rounding(self):
        """ This test ensures that the refund amound of a partial order corresponds to
        the price of the item, without rounding. """
        self.account_cash_rounding_down.rounding = 5.0
        self.pos_config_usd.write({
            'rounding_method': self.account_cash_rounding_down.id,
            'cash_rounding': True,
        })

        self.pos_config_usd.open_ui()
        current_session = self.pos_config_usd.current_session_id

        # order total will be 34.5 with 4.5 taxes excluded, with rounding 10 should be paid
        order, _ = self.create_backend_pos_order({
            'line_data': [
                {'product_id': self.ten_dollars_with_15_excl.product_variant_id.id, 'qty': 3},
            ],
            'payment_data': [
                {'payment_method_id': self.bank_payment_method.id, 'amount': 34.5},
            ],
        })

        self.assertEqual(order._get_rounded_amount(order.amount_total), order.amount_paid)
        refund_action = order.refund()
        refund = self.env['pos.order'].browse(refund_action['res_id'])

        with Form(refund) as refund_form:
            with refund_form.lines.edit(0) as line:
                line.qty = 1
        refund = refund_form.save()

        self.assertEqual(refund.amount_total, 10.0)
        payment_context = {"active_ids": refund.ids, "active_id": refund.id}
        refund_payment = self.env['pos.make.payment'].with_context(**payment_context).create({
            'amount': refund.amount_total,
            'payment_method_id': self.cash_payment_method.id,
        })
        refund_payment.with_context(**payment_context).check()
        self.assertEqual(refund.state, 'paid')
        current_session.action_pos_session_closing_control()
        self.assertEqual(current_session.state, 'closed')

    def test_order_partial_refund(self):
        """ The purpose of this test is to make a partial refund of a pos order.
        The amount to refund should depend on the article returned and once the
        payment made, the refund order should be marked as paid."""
        self.pos_config_usd.open_ui()
        current_session = self.pos_config_usd.current_session_id

        # order total will be 30 with 3.52 taxes included
        order, _ = self.create_backend_pos_order({
            'line_data': [
                {'product_id': self.ten_dollars_with_10_incl.product_variant_id.id},
                {'product_id': self.twenty_dollars_with_15_incl.product_variant_id.id},
            ],
            'payment_data': [
                {'payment_method_id': self.cash_payment_method.id, 'amount': 10},
                {'payment_method_id': self.bank_payment_method.id, 'amount': 20},
            ]
        })

        refund_action = order.refund()
        refund = self.env['pos.order'].browse(refund_action['res_id'])

        with Form(refund) as refund_form:
            with refund_form.lines.edit(0) as line:
                line.qty = 0
        refund = refund_form.save()

        self.assertEqual(refund.amount_total, -20.0)

        payment_context = {"active_ids": refund.ids, "active_id": refund.id}
        refund_payment = self.env['pos.make.payment'].with_context(**payment_context).create({
            'amount': refund.amount_total,
            'payment_method_id': self.cash_payment_method.id,
        })
        refund_payment.with_context(**payment_context).check()

        self.assertEqual(refund.state, 'paid')

        refund_action = order.refund()
        remaining_refund = self.env['pos.order'].browse(refund_action['res_id'])
        self.assertEqual(remaining_refund.amount_total, -10.0)

        payment_context = {"active_ids": remaining_refund.ids, "active_id": remaining_refund.id}
        refund_payment = self.env['pos.make.payment'].with_context(**payment_context).create({
            'amount': remaining_refund.amount_total,
            'payment_method_id': self.cash_payment_method.id,
        })
        refund_payment.with_context(**payment_context).check()

        self.assertEqual(remaining_refund.state, 'paid')

        current_session.action_pos_session_closing_control()
        self.assertEqual(current_session.state, 'closed')

    def test_pos_orders_count(self):
        parent_partner = self.env['res.partner'].create({
            'name': 'Parent Partner',
        })
        child_partner = self.env['res.partner'].create({
            'name': 'Child Partner',
            'parent_id': parent_partner.id
        })
        order_1, _ = self.create_backend_pos_order({
            'order_data': {
                'partner_id': parent_partner.id,
            },
            'line_data': [
                {'product_id': self.twenty_dollars_with_15_incl.product_variant_id.id},
            ],
            'payment_data': [
                {'payment_method_id': self.credit_payment_method.id, 'amount': 20},
            ],
        })
        order_2, _ = self.create_backend_pos_order({
            'order_data': {
                'partner_id': child_partner.id,
            },
            'line_data': [
                {'product_id': self.ten_dollars_with_10_incl.product_variant_id.id},
            ],
            'payment_data': [
                {'payment_method_id': self.credit_payment_method.id, 'amount': 10},
            ],
        })
        self.assertEqual(len(order_1), 1, "Expected 1 order directly on parent partner")
        self.assertEqual(len(order_2), 1, "Expected 1 order directly on child partner")
        self.assertEqual(parent_partner.pos_order_count, 2, "Parent partner should see 2 orders including child’s")
        self.assertEqual(child_partner.pos_order_count, 1, "Child partner should see only their own order")

    def test_backend_order_refund_flow(self):
        """ The purpose of this test is to test the basic flow of
        refunding orders from the backend. More precisely making sure:
        - We do not refund more than the initial order's quantity"""
        self.pos_config_usd.open_ui()

        order, _ = self.create_backend_pos_order({
            'line_data': [
                {'product_id': self.ten_dollars_with_10_incl.product_variant_id.id},
            ],
            'payment_data': [
                {'payment_method_id': self.cash_payment_method.id, 'amount': 10},
            ]
        })

        refund_action = order.refund()
        refund = self.env['pos.order'].browse(refund_action['res_id'])

        with Form(refund) as refund_form:
            with refund_form.lines.edit(0) as line:
                with self.assertRaises(ValidationError, msg="You cannot refund more than the original order."):
                    line.qty = -3

    def test_backend_refund_edit_qty_keeps_refund_sign(self):
        """ Editing the quantity of a backend refund line must keep the refund
        amounts positive, like the lines created by refund(), so that the margin
        of the refund stays negative."""
        self.pos_config_usd.open_ui()
        self.ten_dollars_with_10_incl.standard_price = 5
        self.twenty_dollars_with_15_incl.standard_price = 10

        order, _ = self.create_backend_pos_order({
            'line_data': [
                {'product_id': self.ten_dollars_with_10_incl.product_variant_id.id, 'qty': 6},
                {'product_id': self.twenty_dollars_with_15_incl.product_variant_id.id, 'qty': 2},
            ],
            'payment_data': [
                {'payment_method_id': self.cash_payment_method.id, 'amount': 100},
            ]
        })

        refund_action = order.refund()
        refund = self.env['pos.order'].browse(refund_action['res_id'])

        with Form(refund) as refund_form:
            with refund_form.lines.edit(0) as line:
                line.qty = -1
        refund = refund_form.save()

        edited_line, untouched_line = refund.lines
        self.assertAlmostEqual(edited_line.price_subtotal_incl, 10.0)
        self.assertAlmostEqual(edited_line.price_subtotal, 9.09)
        self.assertAlmostEqual(untouched_line.price_subtotal_incl, 40.0)
        self.assertAlmostEqual(untouched_line.price_subtotal, 34.78)
        self.assertAlmostEqual(refund.amount_total, -50.0)

        refund._compute_total_cost_in_real_time()
        self.assertAlmostEqual(edited_line.margin, -4.09)
        self.assertAlmostEqual(untouched_line.margin, -14.78)
        self.assertAlmostEqual(refund.margin, -18.87)

    def test_order_to_payment_currency(self):
        """
            In order to test the Point of Sale in module, I will do a full flow
            from the sale to the payment and invoicing. I will use two products,
            one with price including a 10% tax, the other one with 5% tax
            excluded from the price.

            The order will be in a different currency than the company currency.
        """
        self.env.cr.execute(
            "UPDATE res_company SET currency_id = %s WHERE id = %s",
            [self.env.ref('base.USD').id, self.env.company.id])

        # Demo data are crappy, clean-up the rates
        self.env['res.currency.rate'].search([]).unlink()
        self.env['res.currency.rate'].create({
            'name': '2010-01-01',
            'rate': 2.0,
            'currency_id': self.env.ref('base.EUR').id,
        })

        order, _ = self.create_backend_pos_order({
            'order_data': {
                'partner_id': self.partner_mobt.id,
                'pricelist_id': self.partner_mobt.property_product_pricelist.id,
            },
            'line_data': [
                {'product_id': self.ten_dollars_no_tax.product_variant_id.id},
                {'product_id': self.twenty_dollars_no_tax.product_variant_id.id},
            ],
            'payment_data': [
                {'payment_method_id': self.bank_payment_method.id, 'amount': 10},
                {'payment_method_id': self.bank_payment_method.id},
            ],
            'pos_config': self.pos_config_eur,
        })

        self.assertEqual(order.amount_total, 30)
        self.assertEqual(order.amount_paid, 30)
        self.assertEqual(order.state, 'paid')
        current_session = self.pos_config_eur.current_session_id
        current_session.action_pos_session_validate()
        self.assertTrue(current_session.move_id)
        debit_lines = current_session.move_id.mapped('line_ids.debit')
        credit_lines = current_session.move_id.mapped('line_ids.credit')
        amount_currency_lines = current_session.move_id.mapped('line_ids.amount_currency')
        for a, b in zip(sorted(debit_lines), [0.0, 15.0]):
            self.assertAlmostEqual(a, b)
        for a, b in zip(sorted(credit_lines), [0.0, 15.0]):
            self.assertAlmostEqual(a, b)
        for a, b in zip(sorted(amount_currency_lines), [-30, 30]):
            self.assertAlmostEqual(a, b)

    def test_order_to_invoice_no_tax(self):
        order, _ = self.create_backend_pos_order({
            'order_data': {
                'partner_id': self.partner_mobt.id,
                'pricelist_id': self.partner_mobt.property_product_pricelist.id,
            },
            'line_data': [
                {'product_id': self.ten_dollars_no_tax.product_variant_id.id},
                {'product_id': self.twenty_dollars_no_tax.product_variant_id.id},
            ],
            'payment_data': [
                {'payment_method_id': self.bank_payment_method.id, 'amount': 30},
            ],
        })
        self.assertEqual(order.state, 'paid', "Order should be in paid state.")
        self.assertFalse(order.account_move, 'Invoice should not be attached to order yet.')

        res = order.action_pos_order_invoice()
        self.assertIn('res_id', res, "No invoice created")

        # I test that the total of the attached invoice is correct
        invoice = self.env['account.move'].browse(res['res_id'])
        if invoice.state != 'posted':
            invoice.action_post()

        # Making the invoice draft should send a warning notification to the user
        with patch.object(self.env.registry['bus.bus'], '_sendone') as mock_send:
            invoice.button_draft()
            mock_send.assert_called_with(self.env.user, 'simple_notification', {
                'type': 'danger',
                'message': "You can't reset this invoice to draft because the POS session is still open. Please close the ongoing session first, then try again.",
                'sticky': True,
            })

        self.assertEqual(invoice.state, 'posted')

        self.assertAlmostEqual(invoice.amount_total, order.amount_total, places=2)

        for iline in invoice.invoice_line_ids:
            self.assertFalse(iline.tax_ids)

        self.pos_config_usd.current_session_id.action_pos_session_closing_control()

    def test_order_with_deleted_tax(self):
        order, _ = self.create_backend_pos_order({
            'line_data': [
                {'product_id': self.ten_dollars_with_10_excl.product_variant_id.id},
            ],
        })

        untax, atax = self.compute_tax(self.ten_dollars_with_10_excl.product_variant_id, 10.0)
        self.ten_dollars_with_10_excl.taxes_id.active = False
        current_session = self.pos_config_usd.current_session_id
        payment = self.env['pos.make.payment'].create({
            'config_id': self.pos_config_usd.id,
            'amount': untax + atax,
            'payment_method_id': self.cash_payment_method.id,
        })
        payment.with_context(active_ids=order.ids, active_id=order.id).check()
        self.assertEqual(order.state, 'paid', "Order should be in paid state.")

        total_cash_payment = sum(current_session.mapped('order_ids.payment_ids').filtered(
            lambda payment: payment.payment_method_id.type == 'cash').mapped('amount'))
        current_session.post_closing_cash_details(total_cash_payment)

        # close session (should not fail here)
        # We don't call `action_pos_session_closing_control` to force the failed
        # closing which will return the action because the internal rollback call messes
        # with the rollback of the test runner. So instead, we directly call the method
        # that returns the action by specifying the imbalance amount.
        action = current_session._close_session_action(1.0)
        wizard = self.env['pos.close.session.wizard'].browse(action['res_id'])
        wizard.with_context(action['context']).close_session()

        diff_line = current_session.move_id.line_ids.filtered(
            lambda line: line.name == 'Difference at closing PoS session')
        self.assertAlmostEqual(diff_line.credit, 1.0, msg="Missing amount of 1.0")

    def test_pos_order_invoice_payment_term(self):
        """ Test that when invoicing a POS order paid with customer account, the partner's payment term is then applied to the invoice. """
        self.customer_account_payment_method = self.env['pos.payment.method'].create({
            'name': 'Customer Account',
            'split_transactions': True,
        })
        payment_methods = self.pos_config_usd.payment_method_ids | self.customer_account_payment_method
        self.pos_config_usd.write({'payment_method_ids': [Command.set(payment_methods.ids)]})

        pay_term_30 = self.env.ref('account.account_payment_term_30days')
        partner_a = self.env["res.partner"].create({
            'name': 'APartner',
            'property_payment_term_id': pay_term_30.id,
        })

        self.pos_config_usd.open_ui()
        current_session = self.pos_config_usd.current_session_id
        order = self.env['pos.order'].create({
            'company_id': self.env.company.id,
            'session_id': current_session.id,
            'partner_id': partner_a.id,
            'lines': [Command.create({
                'product_id': self.product_a.id,
                'price_unit': 10,
                'discount': 0,
                'qty': 1,
                'price_subtotal': 10,
                'price_subtotal_incl': 10,
            })],
            'amount_paid': 10.0,
            'amount_total': 10.0,
            'amount_tax': 0.0,
            'amount_return': 0.0,
            'to_invoice': True,
            'last_order_preparation_change': '{}'
        })
        payment_context = {"active_ids": order.ids, "active_id": order.id}
        order_payment = self.env['pos.make.payment'].with_context(**payment_context).create({
            'amount': 10.0,
            'payment_method_id': self.customer_account_payment_method.id
        })
        order_payment.with_context(**payment_context).check()

        self.assertEqual(order.account_move.invoice_date_due, (datetime.now() + timedelta(days=30)).date())

    def test_order_with_different_payments_and_refund(self):
        """
        Test that all the payments are correctly taken into account when the order
        contains multiple payments and money refund.
        In this example, we create an order with two payments for a product of 750$:
            - one payment of $300 with customer account
            - one payment of $460 with cash
        Then, we refund the order with $10, and check that the amount still due is 300$.
        """
        self.twenty_dollars_no_tax.product_variant_id.write({
            'is_storable': True,
        })
        order, _ = self.create_backend_pos_order({
            'order_data': {
                'partner_id': self.partner_adgu.id,
                'to_invoice': True,
            },
            'line_data': [
                {'product_id': self.twenty_dollars_no_tax.product_variant_id.id},
            ],
            'payment_data': [
                {'payment_method_id': self.cash_payment_method.id, 'amount': 10},
                {'payment_method_id': self.credit_payment_method.id, 'amount': 20},
                {'payment_method_id': self.cash_payment_method.id, 'amount': -10},
            ],
        })
        self.assertEqual(order.account_move.amount_residual, 20)

    def test_sale_order_postponed_invoicing(self):
        """
            Test the flow of creating an invoice later, after the POS session
            has been closed and everything has been processed. Process should:
                - Create a new misc entry, that will revert part of the POS
                    closing entry.
                - Create the move and associating payment(s) entry, as it would
                    do when closing with invoice.
                - Reconcile the receivable lines from the created misc entry
                    with the ones from the created payment(s)
        """
        tags = self.setup_tags()
        with freeze_time('2020-01-01'):
            order, _ = self.create_backend_pos_order({
                'line_data': [
                    {'product_id': self.twenty_dollars_with_15_excl.product_variant_id.id},
                ],
                'payment_data': [
                    {'payment_method_id': self.bank_payment_method.id, 'amount': 23.0},
                ],
            })
            self.pos_config_usd.current_session_id.action_pos_session_closing_control()

            # Check the closing entry.
            closing_entry = order.session_move_id
            self.assertRecordValues(closing_entry.line_ids.sorted(), [{
                    'balance': -3.0,
                    'account_id': self.company_data['default_account_tax_sale'].id,
                    'tax_ids': [],
                    'tax_tag_ids': tags[1].ids,
                    'reconciled': False
                }, {
                    'balance': -20.0,
                    'account_id': self.company_data['default_account_revenue'].id,
                    'tax_ids': self.tax_sale_a.ids,
                    'tax_tag_ids': tags[0].ids,
                    'reconciled': False
                }, {
                    'balance': 23.0,
                    'account_id': self.company_data['default_account_receivable'].id,
                    'tax_ids': [],
                    'tax_tag_ids': [],
                    'reconciled': True
            }])

        with freeze_time('2020-01-03'):
            order.partner_id = self.partner_adgu.id
            order.action_pos_order_invoice()

        # Check the reverse moves, one for the closing entry, one for the statement lines.
        reverse_closing_entries = self.env['account.move'].search([
            ('id', '!=', closing_entry.id),
            ('company_id', '=', self.env.company.id),
            ('statement_line_id', '=', False),
            ('move_type', '=', 'entry'),
            ('state', '=', 'posted'),
        ])
        self.assertRecordValues(reverse_closing_entries[0].line_ids.sorted(), [{
                'balance': 3.0,
                'account_id': self.company_data['default_account_tax_sale'].id,
                'tax_ids': [],
                'tax_tag_ids': tags[1].ids,
                'reconciled': False
            }, {
                'balance': 20.0,
                'account_id': self.company_data['default_account_revenue'].id,
                'tax_ids': self.tax_sale_a.ids,
                'tax_tag_ids': tags[0].ids,
                'reconciled': False
            }, {
                'balance': -23.0,
                'account_id': self.company_data['default_account_receivable'].id,
                'tax_ids': [],
                'tax_tag_ids': [],
                'reconciled': True
        }])
        self.assertRecordValues(reverse_closing_entries[2].line_ids.sorted(), [{
                'balance': -23.0,
                'account_id': self.company_data['default_account_receivable'].id,
                'tax_ids': [],
                'tax_tag_ids': [],
                'reconciled': True
            }, {
                'balance': 23.0,
                'account_id': self.company_data['default_account_receivable'].id,
                'tax_ids': [],
                'tax_tag_ids': [],
                'reconciled': True
        }])

    def test_sale_order_postponed_invoicing_storno(self):
        """
            Test the flow of creating an invoice later, after the POS session
            has been closed and everything has been processed. Process should:
                - Create a new misc entry, that will revert part of the POS
                    closing entry.
                - Create the move and associating payment(s) entry, as it would
                    do when closing with invoice.
                - Reconcile the receivable lines from the created misc entry
                    with the ones from the created payment(s)
            This test is the same as test_sale_order_postponed_invoicing but
            with the storno feature enabled.
        """
        self.env.company.account_storno = True

        tags = self.setup_tags()
        with freeze_time('2020-01-01'):
            order, _ = self.create_backend_pos_order({
                'line_data': [
                    {'product_id': self.twenty_dollars_with_15_excl.product_variant_id.id},
                ],
                'payment_data': [
                    {'payment_method_id': self.bank_payment_method.id, 'amount': 23.0},
                ],
            })
            self.pos_config_usd.current_session_id.action_pos_session_closing_control()

            # Check the closing entry.
            closing_entry = order.session_move_id
            self.assertRecordValues(closing_entry.line_ids.sorted(), [{
                    'balance': -3.0,
                    'debit': 0.0,
                    'credit': 3.0,
                    'account_id': self.company_data['default_account_tax_sale'].id,
                    'tax_ids': [],
                    'tax_tag_ids': tags[1].ids,
                    'reconciled': False,
                }, {
                    'balance': -20.0,
                    'debit': 0.0,
                    'credit': 20.0,
                    'account_id': self.company_data['default_account_revenue'].id,
                    'tax_ids': self.tax_sale_a.ids,
                    'tax_tag_ids': tags[0].ids,
                    'reconciled': False,
                }, {
                    'balance': 23.0,
                    'debit': 23.0,
                    'credit': 0.0,
                    'account_id': self.company_data['default_account_receivable'].id,
                    'tax_ids': [],
                    'tax_tag_ids': [],
                    'reconciled': True,
            }])

        with freeze_time('2020-01-03'):
            order.partner_id = self.partner_adgu.id
            order.action_pos_order_invoice()

        # Check the reverse moves, one for the closing entry, one for the statement lines.
        reverse_closing_entries = self.env['account.move'].search([
            ('id', '!=', closing_entry.id),
            ('company_id', '=', self.env.company.id),
            ('statement_line_id', '=', False),
            ('move_type', '=', 'entry'),
            ('state', '=', 'posted'),
        ])
        self.assertRecordValues(reverse_closing_entries[0].line_ids.sorted(), [{
                'balance': 3.0,
                'debit': 0.0,
                'credit': -3.0,
                'account_id': self.company_data['default_account_tax_sale'].id,
                'tax_ids': [],
                'tax_tag_ids': tags[1].ids,
                'reconciled': False,
            }, {
                'balance': 20.0,
                'debit': 0.0,
                'credit': -20.0,
                'account_id': self.company_data['default_account_revenue'].id,
                'tax_ids': self.tax_sale_a.ids,
                'tax_tag_ids': tags[0].ids,
                'reconciled': False,
            }, {
                'balance': -23.0,
                'debit': -23.0,
                'credit': 0.0,
                'account_id': self.company_data['default_account_receivable'].id,
                'tax_ids': [],
                'tax_tag_ids': [],
                'reconciled': True,
        }])
        self.assertTrue(all(amount >= 0 for amount in reverse_closing_entries[1:].line_ids.mapped('debit') + reverse_closing_entries[1:].line_ids.mapped('credit')),
                "Non-reverse entries should have positive debit or credit amounts.")

    def test_order_pos_tax_same_as_company(self):
        """
            Test that when the default_pos_receivable_account and the partner
            account_receivable are the same, payment are correctly reconciled
            and the invoice is correctly marked as paid.
        """
        self.pos_config_usd.open_ui()
        current_session = self.pos_config_usd.current_session_id
        account = self.partner_jcb.property_account_receivable_id
        current_session.company_id.account_default_pos_receivable_account_id = account

        order, _ = self.create_backend_pos_order({
            'order_data': {
                'partner_id': self.partner_jcb.id,
                'to_invoice': True,
                'pricelist_id': self.partner_jcb.property_product_pricelist.id,
            },
            'line_data': [
                {'product_id': self.ten_dollars_with_10_incl.product_variant_id.id},
                {'product_id': self.twenty_dollars_with_10_incl.product_variant_id.id},
            ],
            'payment_data': [
                {'payment_method_id': self.cash_payment_method.id, 'amount': 30},
            ],
        })

        self.assertEqual(order.account_move.amount_residual, 0)

    def test_order_invoiced_by_user_without_accounting_access(self):
        """
            Invoicing an order from the POS must reconcile the invoice with its
            payments even when the salesperson has no accounting access rights.
        """
        pos_user = self.env['res.users'].create({
            'name': 'Salesperson without accounting access',
            'login': 'pos_user_no_accounting',
            'company_id': self.company.id,
            'company_ids': [Command.set(self.company.ids)],
            'group_ids': [Command.set([
                self.env.ref('base.group_user').id,
                self.env.ref('point_of_sale.group_pos_user').id,
            ])],
        })

        self.pos_config_usd.open_ui()
        order, _ = self.create_backend_pos_order({
            'order_data': {
                'partner_id': self.partner_jcb.id,
                'pricelist_id': self.partner_jcb.property_product_pricelist.id,
            },
            'line_data': [
                {'product_id': self.twenty_dollars_with_10_incl.product_variant_id.id},
            ],
            'payment_data': [
                {'payment_method_id': self.cash_payment_method.id, 'amount': 20},
            ],
        })

        order.with_user(pos_user).action_pos_order_invoice()

        invoice = order.account_move
        receivable_account = self.partner_jcb.property_account_receivable_id
        invoice_receivable_lines = invoice.line_ids.filtered(lambda line: line.account_id == receivable_account)
        self.assertTrue(all(invoice_receivable_lines.mapped('reconciled')))
        self.assertEqual(invoice.amount_residual, 0)

    def test_journal_entries_category_without_account(self):
        # Set company's default accounts to false
        self.env.company.income_account_id = False
        self.env.company.expense_account_id = False
        self.twenty_dollars_with_10_incl.write({
            'property_account_income_id': False,
            'property_account_expense_id': False,
        })
        account = self.env['account.account'].create({
            'name': 'Account for category without account',
            'code': 'X1111',
        })

        self.pos_config_usd.journal_id.default_account_id = account.id
        self.create_backend_pos_order({
            'line_data': [
                {'product_id': self.twenty_dollars_with_10_incl.product_variant_id.id},
            ],
            'payment_data': [
                {'payment_method_id': self.cash_payment_method.id, 'amount': 20},
            ],
        })
        current_session = self.pos_config_usd.current_session_id
        current_session.action_pos_session_closing_control()
        self.assertEqual(current_session.move_id.line_ids[0].account_id.id, account.id)

    def test_order_refund_with_invoice(self):
        """This test make sure that credit notes of pos orders are correctly
           linked to the original invoice."""
        self.pos_config_usd.open_ui()
        current_session = self.pos_config_usd.current_session_id
        self.create_backend_pos_order({
            'order_data': {
                'partner_id': self.partner_adgu.id,
                'to_invoice': True,
            },
            'line_data': [
                {'product_id': self.twenty_dollars_with_15_incl.product_variant_id.id}
            ],
            'payment_data': [
                {'payment_method_id': self.bank_payment_method.id, 'amount': 20}
            ],
            'refund_data': [
                {'payment_method_id': self.bank_payment_method.id, 'amount': -20}
            ]
        })

        current_session.action_pos_session_closing_control()
        invoices = self.env['account.move'].search([('move_type', '=', 'out_invoice')], order='id desc', limit=1)
        credit_notes = self.env['account.move'].search([('move_type', '=', 'out_refund')], order='id desc', limit=1)
        self.assertEqual(credit_notes.ref, "Reversal of: "+invoices.name)
        self.assertEqual(credit_notes.reversed_entry_id.id, invoices.id)

    def test_backend_refund_of_invoiced_order_creates_credit_note(self):
        """Paying the refund of an invoiced order from the backend must create
        a credit note reversing the invoice, even if to_invoice was not set."""
        order, _ = self.create_backend_pos_order({
            'order_data': {'partner_id': self.partner_adgu.id},
            'line_data': [
                {'product_id': self.twenty_dollars_with_15_incl.product_variant_id.id}
            ],
            'payment_data': [
                {'payment_method_id': self.bank_payment_method.id, 'amount': 20}
            ],
        })
        order.action_pos_order_invoice()

        refund = self.env['pos.order'].browse(order.refund()['res_id'])
        payment_context = {"active_ids": refund.ids, "active_id": refund.id}
        self.env['pos.make.payment'].with_context(**payment_context).create({
            'payment_method_id': self.bank_payment_method.id,
        }).check()

        self.assertEqual(refund.account_move.move_type, 'out_refund')
        self.assertEqual(refund.account_move.reversed_entry_id, order.account_move)

    def test_no_default_pricelist(self):
        """Should not have default_pricelist if use_pricelist is false."""

        pricelist = self.env['product.pricelist'].create({
            'name': 'Test Pricelist',
        })
        self.pos_config_usd.write({
            'pricelist_id': pricelist.id,
            'use_pricelist': False,
        })
        self.pos_config_usd.open_ui()
        loaded_data = self.pos_config_usd.current_session_id.load_data([])

        self.assertFalse(loaded_data['pos.config'][0]['pricelist_id'], False)

    def test_refund_rounding_backend(self):
        self.account_cash_rounding_up.rounding = 5.0
        self.pos_config_usd.write({
            'rounding_method': self.account_cash_rounding_up.id,
            'cash_rounding': True,
            'only_round_cash_method': True,
        })
        _, refund = self.create_backend_pos_order({
            'line_data': [
                {'product_id': self.twenty_dollars_with_15_excl.product_variant_id.id},
            ],
            'payment_data': [
                {'payment_method_id': self.cash_payment_method.id, 'amount': 23.0}
            ],
            'refund_data': [
                {'payment_method_id': self.cash_payment_method.id}
            ]
        })

        current_session = self.pos_config_usd.current_session_id
        current_session.action_pos_session_closing_control()
        refund_payment = refund.payment_ids[0]
        self.assertEqual(refund_payment.amount, -25.0)
        self.assertEqual(refund.amount_total, -23.00)
        self.assertEqual(refund.amount_paid, -25.0)
        self.assertEqual(current_session.state, 'closed')

    def test_pos_branch_account(self):
        branch = self.env['res.company'].create({
            'name': 'Sub Company',
            'parent_id': self.env.company.id,
            'chart_template': self.env.company.chart_template,
            'country_id': self.env.company.country_id.id,
        })
        self.env.cr.precommit.run()
        self.env.user.group_ids += self.env.ref('point_of_sale.group_pos_manager')
        bank_payment_method = self.bank_payment_method.copy()
        bank_payment_method.company_id = branch.id
        sub_pos_config = self.env['pos.config'].with_company(branch).create({
            'name': 'Main',
            'journal_id': self.company_data['default_journal_sale'].id,
            'invoice_journal_id': self.company_data['default_journal_sale'].id,
            'payment_method_ids': [(4, bank_payment_method.id)],
        })

        sub_pos_config.open_ui()
        current_session = sub_pos_config.current_session_id
        self.create_backend_pos_order({
            'order_data': {
                'partner_id': self.partner_moda.id,
                'pricelist_id': sub_pos_config.pricelist_id.id,
            },
            'line_data': [
                {'product_id': self.ten_dollars_with_10_incl.product_variant_id.id},
            ],
            'payment_data': [
                {'payment_method_id': bank_payment_method.id},
            ],
            'pos_config': sub_pos_config,
        })

        current_session = sub_pos_config.current_session_id
        sub_pos_config.current_session_id.action_pos_session_closing_control()
        self.assertEqual(current_session.state, 'closed', msg='State of current session should be closed.')

    def test_pos_branch_payment_method_config(self):
        """ This test checks that we don't set a config on a payment
        method that have different companies.
        """
        branch = self.env['res.company'].create({
            'name': 'Sub Company',
            'parent_id': self.env.company.id,
            'chart_template': self.env.company.chart_template,
            'country_id': self.env.company.country_id.id,
        })
        self.env.cr.precommit.run()
        self.env.user.group_ids += self.env.ref('point_of_sale.group_pos_manager')
        bank_payment_method = self.bank_payment_method.copy()
        sub_pos_config = self.env['pos.config'].with_company(branch).create({
            'name': 'Main',
            'journal_id': self.company_data['default_journal_sale'].id,
            'invoice_journal_id': self.company_data['default_journal_sale'].id,
        })

        with self.assertRaises(ValidationError, msg="The points of sale for the payment method Bank must belong to its company."):
            bank_payment_method.write({"config_ids": sub_pos_config.ids})

    def test_pos_creation_in_branch(self):
        branch = self.env['res.company'].create({
            'name': 'Branch 1',
            'parent_id': self.env.company.id,
            'chart_template': self.env.company.chart_template,
        })

        self.env["pos.config"].with_company(branch).create({
            "name": "Branch Point of Sale"
        })

    def test_state_when_closing_register(self):
        self.create_backend_pos_order({
            'line_data': [
                {'product_id': self.ten_dollars_with_10_incl.product_variant_id.id},
            ],
            'payment_data': [
                {'payment_method_id': self.bank_payment_method.id, 'amount': 10},
            ],
        })
        current_session = self.pos_config_usd.current_session_id
        current_session.action_pos_session_closing_control(bank_payment_method_diffs={self.bank_payment_method.id: 5.00})
        self.assertEqual(current_session.state, 'closed')

    def test_change_with_card_only(self):
        """Test that the change is not skipped if order was overpaid only with card"""
        self.pos_config_usd.open_ui()
        pos_session = self.pos_config_usd.current_session_id
        cash_payment_method = pos_session.payment_method_ids.filtered('is_cash_count')[:1]
        product_order = {
            'amount_paid': 500,
            'amount_return': -50,
            'amount_tax': 0,
            'amount_total': 450,
            'date_order': fields.Datetime.to_string(fields.Datetime.now()),
            'fiscal_position_id': False,
            'pricelist_id': self.pos_config_usd.pricelist_id.id,
            'lines': [Command.create({
                'discount': 0,
                'id': 42,
                'price_unit': 450.0,
                'product_id': self.product.id,
                'price_subtotal': 450.0,
                'price_subtotal_incl': 450.0,
                'tax_ids': [[6, False, []]],
                'qty': 1,
            })],
            'name': 'Order 12346-123-1234',
            'partner_id': self.partner.id,
            'session_id': pos_session.id,
            'sequence_number': 2,
            'payment_ids': [Command.create({
                'amount': 500,
                'name': fields.Datetime.now(),
                'payment_method_id': self.bank_payment_method.id
            })],
            'uuid': '12346-123-1234',
            'user_id': self.env.uid,
            'to_invoice': True
        }
        pos_order_id = self.env['pos.order'].sync_from_ui([product_order])['pos.order'][0]['id']
        pos_order = self.env['pos.order'].search([('id', '=', pos_order_id)])
        payments = pos_order.payment_ids
        self.assertRecordValues(payments.sorted(), [
            {'amount': -50.0, 'payment_method_id': cash_payment_method.id, 'is_change': True},
            {'amount': 500.0, 'payment_method_id': self.bank_payment_method.id, 'is_change': False},
        ])
        order_account_move = pos_order.account_move
        self.assertEqual(order_account_move.amount_total, pos_order.amount_total)

        account_moves = self.env['account.move'].search([('pos_payment_ids', 'in', pos_order.payment_ids.ids)])
        self.assertEqual(len(account_moves), 2)
        self.assertRecordValues(account_moves.sorted(), [
            {'amount_total': 50},
            {'amount_total': 500},
        ])

    def test_paid_order_synced_twice_no_duplicate_change(self):
        """A paid order that reaches the server twice (e.g. a retried/duplicated
        sync) must not re-create the server-side change payment, nor duplicate its
        lines or regular payments."""
        self.pos_config_usd.open_ui()
        pos_session = self.pos_config_usd.current_session_id
        cash_payment_method = pos_session.payment_method_ids.filtered('is_cash_count')[:1]
        order_data = {
            'amount_paid': 500,
            'amount_return': -50,
            'amount_tax': 0,
            'amount_total': 450,
            'date_order': fields.Datetime.to_string(fields.Datetime.now()),
            'fiscal_position_id': False,
            'pricelist_id': self.pos_config_usd.pricelist_id.id,
            'lines': [[0, 0, {
                'discount': 0,
                'id': 42,
                'price_unit': 450.0,
                'product_id': self.product.id,
                'price_subtotal': 450.0,
                'price_subtotal_incl': 450.0,
                'tax_ids': [[6, False, []]],
                'qty': 1,
                'uuid': 'line-12346-123-1234',
            }]],
            'name': 'Order 12346-123-1234',
            'partner_id': self.partner.id,
            'session_id': pos_session.id,
            'payment_ids': [[0, 0, {
                'amount': 500,
                'name': fields.Datetime.to_string(fields.Datetime.now()),
                'payment_method_id': self.bank_payment_method.id,
                'uuid': 'pay-bank-12346-123-1234',
            }]],
            'uuid': '12346-123-1234',
            'user_id': self.env.uid,
        }

        self.env['pos.order'].sync_from_ui([copy.deepcopy(order_data)])
        order = self.env['pos.order'].search([('uuid', '=', '12346-123-1234')])
        self.assertEqual(order.state, 'paid')
        self.assertRecordValues(order.payment_ids.sorted(), [
            {'amount': -50.0, 'payment_method_id': cash_payment_method.id, 'is_change': True},
            {'amount': 500.0, 'payment_method_id': self.bank_payment_method.id, 'is_change': False},
        ])

        # Re-sync the exact same paid order (duplicate / retried sync).
        self.env['pos.order'].sync_from_ui([copy.deepcopy(order_data)])
        self.assertEqual(len(order.lines), 1, "Re-syncing must not duplicate the order lines.")
        self.assertRecordValues(order.payment_ids.sorted(), [
            {'amount': -50.0, 'payment_method_id': cash_payment_method.id, 'is_change': True},
            {'amount': 500.0, 'payment_method_id': self.bank_payment_method.id, 'is_change': False},
        ])

    def test_paid_order_resync_replays_payment_deletion(self):
        """Editing the payments of an already paid order and syncing it twice must
        be idempotent: replaying a delete command for a payment that the first sync
        already removed must not raise MissingError nor duplicate the new payment."""
        self.pos_config_usd.open_ui()
        pos_session = self.pos_config_usd.current_session_id
        order_data = {
            'amount_paid': 450,
            'amount_return': 0,
            'amount_tax': 0,
            'amount_total': 450,
            'date_order': fields.Datetime.to_string(fields.Datetime.now()),
            'fiscal_position_id': False,
            'pricelist_id': self.pos_config_usd.pricelist_id.id,
            'lines': [[0, 0, {
                'discount': 0,
                'id': 43,
                'price_unit': 450.0,
                'product_id': self.product.id,
                'price_subtotal': 450.0,
                'price_subtotal_incl': 450.0,
                'tax_ids': [[6, False, []]],
                'qty': 1,
                'uuid': 'line-22346-123-1234',
            }]],
            'name': 'Order 22346-123-1234',
            'partner_id': self.partner.id,
            'session_id': pos_session.id,
            'payment_ids': [[0, 0, {
                'amount': 450,
                'name': fields.Datetime.to_string(fields.Datetime.now()),
                'payment_method_id': self.cash_payment_method.id,
                'uuid': 'pay-cash-22346-123-1234',
            }]],
            'uuid': '22346-123-1234',
            'user_id': self.env.uid,
        }
        self.env['pos.order'].sync_from_ui([copy.deepcopy(order_data)])
        order = self.env['pos.order'].search([('uuid', '=', '22346-123-1234')])
        cash_payment = order.payment_ids
        self.assertEqual(len(cash_payment), 1)

        # The cashier removes the cash payment and pays with the bank instead.
        edit_data = copy.deepcopy(order_data)
        edit_data['payment_ids'] = [
            [2, cash_payment.id],
            [0, 0, {
                'amount': 450,
                'name': fields.Datetime.to_string(fields.Datetime.now()),
                'payment_method_id': self.bank_payment_method.id,
                'uuid': 'pay-bank-22346-123-1234',
            }],
        ]

        # First edit-sync applies the change.
        self.env['pos.order'].sync_from_ui([copy.deepcopy(edit_data)])
        self.assertFalse(cash_payment.exists(), "The cash payment should have been removed.")
        self.assertRecordValues(order.payment_ids, [
            {'amount': 450.0, 'payment_method_id': self.bank_payment_method.id},
        ])

        # The same edit synced again replays the now stale [2, id] delete command:
        # it must be skipped silently instead of raising MissingError.
        self.env['pos.order'].sync_from_ui([copy.deepcopy(edit_data)])
        self.assertRecordValues(order.payment_ids, [
            {'amount': 450.0, 'payment_method_id': self.bank_payment_method.id},
        ])

<<<<<<< 3a1351c62e5a58ca3b7485b1f0e58e53d872bf80
    def _get_sync_order_data(self, uuid, state, lines, payments, amount_total, amount_paid=0, amount_return=0):
        return {
            'amount_paid': amount_paid,
            'amount_return': amount_return,
            'amount_tax': 0,
            'amount_total': amount_total,
            'date_order': fields.Datetime.to_string(fields.Datetime.now()),
            'fiscal_position_id': False,
            'pricelist_id': self.pos_config_usd.pricelist_id.id,
            'lines': [[0, 0, {
                'price_unit': price,
                'product_id': self.product.id,
                'price_subtotal': price,
                'price_subtotal_incl': price,
                'tax_ids': [[6, False, []]],
                'qty': 1,
                'discount': 0,
                'uuid': line_uuid,
            }] for line_uuid, price in lines],
            'name': f'Order {uuid}',
            'session_id': self.pos_config_usd.current_session_id.id,
            'payment_ids': [[0, 0, {
                'amount': amount,
                'name': fields.Datetime.to_string(fields.Datetime.now()),
                'payment_method_id': self.cash_payment_method.id,
                'uuid': payment_uuid,
            }] for payment_uuid, amount in payments],
            'uuid': uuid,
            'user_id': self.env.uid,
            'state': state,
        }

    def test_paid_order_with_lines_added_by_another_device(self):
        """A device pays an order (synced as draft) while another device added a line to it:
        the payment is kept but the order stays draft until the difference is settled."""
        self.pos_config_usd.open_ui()
        self.env['pos.order'].sync_from_ui([self._get_sync_order_data('sync-1', 'draft', [('sync-1-l1', 450)], [], 450)])
        # Another device adds a line
        self.env['pos.order'].sync_from_ui([self._get_sync_order_data('sync-1', 'draft', [('sync-1-l2', 50)], [], 500)])
        # The first device pays what it saw, without knowing the new line
        self.env['pos.order'].sync_from_ui([self._get_sync_order_data('sync-1', 'paid', [], [('sync-1-p1', 450)], 450, 450)])
        order = self.env['pos.order'].search([('uuid', '=', 'sync-1')])
        self.assertEqual(order.state, 'draft')
        self.assertEqual(len(order.lines), 2)
        self.assertEqual(order.payment_ids.mapped('amount'), [450])
        self.assertTrue(
            order.message_ids.filtered(lambda m: 'changed on another device' in m.body),
            "The chatter should explain why the paid order stays draft",
        )

        # The device loaded the new line but still paid the old amount
        self.env['pos.order'].sync_from_ui([self._get_sync_order_data('sync-1', 'paid', [], [], 500, 450)])
        self.assertEqual(order.state, 'draft')

    def test_paid_order_with_change_synced_as_draft_before(self):
        """An order synced as draft then paid in cash with change must be paid."""
        self.pos_config_usd.open_ui()
        self.env['pos.order'].sync_from_ui([self._get_sync_order_data('sync-2', 'draft', [('sync-2-l1', 450)], [], 450)])
        self.env['pos.order'].sync_from_ui([self._get_sync_order_data('sync-2', 'paid', [], [('sync-2-p1', 500)], 450, 500, -50)])
        order = self.env['pos.order'].search([('uuid', '=', 'sync-2')])
        self.assertEqual(order.state, 'paid')
        self.assertEqual(sorted(order.payment_ids.mapped('amount')), [-50, 500])

    def test_paid_order_with_cash_rounding_synced_as_draft_before(self):
        """An order synced as draft then paid in cash with a rounded amount must be paid."""
        self.pos_config_usd.write({
            'rounding_method': self.account_cash_rounding_half.id,
            'cash_rounding': True,
            'only_round_cash_method': True,
        })
        self.pos_config_usd.open_ui()
        self.env['pos.order'].sync_from_ui([self._get_sync_order_data('sync-3', 'draft', [('sync-3-l1', 10.02)], [], 10.02)])
        self.env['pos.order'].sync_from_ui([self._get_sync_order_data('sync-3', 'paid', [], [('sync-3-p1', 10.00)], 10.02, 10.00)])
        order = self.env['pos.order'].search([('uuid', '=', 'sync-3')])
        self.assertEqual(order.state, 'paid')

    def test_paid_order_with_cent_drift_synced_as_draft_before(self):
        """A one cent difference between the frontend and backend totals must not keep the order draft."""
        self.pos_config_usd.open_ui()
        self.env['pos.order'].sync_from_ui([self._get_sync_order_data('sync-4', 'draft', [('sync-4-l1', 450)], [], 450)])
        self.env['pos.order'].sync_from_ui([self._get_sync_order_data('sync-4', 'paid', [], [('sync-4-p1', 449.99)], 449.99, 449.99)])
        order = self.env['pos.order'].search([('uuid', '=', 'sync-4')])
        self.assertEqual(order.state, 'paid')

||||||| 91ce698f645b4c22ae0f354b66034989d2d95d60
=======
    def test_split_cash_change_reconciliation(self):
        """Test that split cash payment with change in an invoiced order reconciles properly upon session closing."""
        cash_pm = self.pos_config_usd.payment_method_ids.filtered('is_cash_count')
        cash_pm.write({'split_transactions': True})
        self.pos_config_usd.open_ui()
        pos_session = self.pos_config_usd.current_session_id
        cash_payment_method = pos_session.payment_method_ids.filtered('is_cash_count')[:1]

        product_order = {
            'amount_paid': 150,
            'amount_return': -50,
            'amount_tax': 0,
            'amount_total': 100,
            'date_order': fields.Datetime.to_string(fields.Datetime.now()),
            'fiscal_position_id': False,
            'pricelist_id': self.pos_config_usd.pricelist_id.id,
            'lines': [Command.create({
                'discount': 0,
                'pack_lot_ids': [],
                'price_unit': 100.0,
                'product_id': self.product.id,
                'price_subtotal': 100.0,
                'price_subtotal_incl': 100.0,
                'tax_ids': [[6, False, []]],
                'qty': 1,
            })],
            'name': 'Order Split Cash Change',
            'partner_id': self.partner.id,
            'session_id': pos_session.id,
            'sequence_number': 2,
            'payment_ids': [Command.create({
                'amount': 150,
                'name': fields.Datetime.now(),
                'payment_method_id': cash_payment_method.id,
            })],
            'uuid': '12347-123-1234',
            'user_id': self.env.uid,
            'to_invoice': True,
        }
        pos_order_id = self.env['pos.order'].sync_from_ui([product_order])['pos.order'][0]['id']
        pos_order = self.env['pos.order'].browse(pos_order_id)
        self.assertTrue(pos_order.is_invoiced)

        # Before closing, intermediate payment move exists
        payment_move = pos_order.payment_ids.account_move_id
        self.assertEqual(len(payment_move), 1)

        # Close session
        pos_session.post_closing_cash_details(100)
        pos_session.close_session_from_ui()

        # Check reconciliation: both intermediate payment line and closing session lines on pos receivable account must be reconciled
        pos_receivable_account = pos_session.company_id.account_default_pos_receivable_account_id
        intermediate_receivable_line = payment_move.line_ids.filtered(lambda l: l.account_id == pos_receivable_account)
        closing_receivable_lines = pos_session.move_id.line_ids.filtered(lambda l: l.account_id == pos_receivable_account)
        self.assertRecordValues(intermediate_receivable_line, [{'debit': 100.0, 'credit': 0.0, 'reconciled': True}])
        self.assertRecordValues(closing_receivable_lines.sorted('balance'), [
            {'debit': 0.0, 'credit': 150.0, 'reconciled': True},
            {'debit': 50.0, 'credit': 0.0, 'reconciled': True},
        ])

>>>>>>> 085a72ec0f5511937f4fd8cf63d8632c6c62c69e
    def test_refund_qty_refund_cancel(self):
        """
        Test the refunded qty of an order, when the refund order has been cancelled
        """

        product1 = self.env['product.product'].create({
            'name': 'Test Product',
            'lst_price': 100,
            'type': 'consu',
        })

        self.pos_config_usd.open_ui()
        current_session = self.pos_config_usd.current_session_id

        pos_order_data = {
            'amount_paid': 100,
            'amount_return': 0,
            'amount_tax': 0,
            'amount_total': 100,
            'date_order': fields.Datetime.to_string(fields.Datetime.now()),
            'fiscal_position_id': False,
            'lines': [(0, 0, {
                'discount': 0,
                'price_unit': 100.0,
                'product_id': product1.id,
                'price_subtotal': 100.0,
                'price_subtotal_incl': 100.0,
                'qty': 1,
                'tax_ids': []
            })],
            'name': 'Order 12345-123-1234',
            'partner_id': False,
            'session_id': current_session.id,
            'sequence_number': 2,
            'payment_ids': [(0, 0, {
                'amount': 100,
                'name': fields.Datetime.now(),
                'payment_method_id': self.cash_payment_method.id
            })],
            'uuid': '12345-123-1234',
            'last_order_preparation_change': '{}',
            'user_id': self.env.uid
        }

        self.env['pos.order'].sync_from_ui([pos_order_data])
        order = current_session.order_ids[0]
        refund_action = order.refund()
        refund = self.env['pos.order'].browse(refund_action['res_id'])
        self.assertEqual(order.lines[0].refunded_qty, 1)
        refund.cancel_order_from_pos()
        self.assertEqual(order.lines[0].refunded_qty, 0)

    def test_cancel_order_with_past_preset(self):
        # Test that cancelling an order with a past preset does not raise an error and does cancel the order.
        preset_takeaway = self.env['pos.preset'].create({
            'name': 'Takeaway',
        })
        self.pos_config_usd.write({
            'use_presets': True,
            'default_preset_id': preset_takeaway.id,
            'available_preset_ids': [(6, 0, [preset_takeaway.id])],
        })
        resource_calendar = self.env['resource.calendar'].create({
            'name': 'Takeaway',
            'attendance_ids': [(0, 0, {
                'dayofweek': str(day),
                'hour_from': 0,
                'hour_to': 24,
            }) for day in range(7)],
        })
        preset_takeaway.write({
            'use_timing': True,
            'resource_calendar_id': resource_calendar
        })
        self.pos_config_usd.open_ui()
        current_session = self.pos_config_usd.current_session_id

        order = self.env['pos.order'].create({
            'company_id': self.env.company.id,
            'session_id': current_session.id,
            'partner_id': False,
            'lines': [(0, 0, {
                'name': "OL/0001",
                'product_id': self.env['product.product'].search([('available_in_pos', '=', True)], limit=1).id,
                'price_unit': 49.99,
                'discount': 0,
                'qty': 1,
                'tax_ids': [],
                'price_subtotal': 49.99,
                'price_subtotal_incl': 49.99,
            })],
            'pricelist_id': False,
            'amount_paid': 49.99,
            'amount_total': 49.99,
            'amount_tax': 0.0,
            'amount_return': 0.0,
            'to_invoice': False,
            'last_order_preparation_change': '{}',
            'preset_id': preset_takeaway.id,
            'preset_time': fields.Datetime.to_string(fields.Datetime.now() + timedelta(days=-2)),
        })
        order.cancel_order_from_pos()
        self.assertEqual(order.state, 'cancel')

    def test_order_of_closed_session_keeps_preset_slot(self):
        """Book a slot an hour later, close the session, then check the slot is still booked."""
        preset = self.env['pos.preset'].create({'name': 'Delivery'})
        slot = fields.Datetime.to_string(fields.Datetime.now() + timedelta(hours=1))
        order, _ = self.create_backend_pos_order({
            'order_data': {'preset_id': preset.id, 'preset_time': slot},
        })
        self.pos_config_usd.current_session_id.action_pos_session_closing_control()
        usage = preset.get_available_slots()['usage_utc']
        self.assertEqual(usage[slot], [order.id])

    def test_order_older_than_a_day_keeps_preset_slot(self):
        """Book a slot in 3 days, then check 2 days later the slot is still booked."""
        preset = self.env['pos.preset'].create({'name': 'Delivery'})
        self.pos_config_usd.open_ui()
        self.pos_config_usd.current_session_id.set_opening_control(0, None)
        slot = fields.Datetime.to_string(fields.Datetime.now() + timedelta(days=3))
        order, _ = self.create_backend_pos_order({
            'order_data': {'preset_id': preset.id, 'preset_time': slot},
        })
        with freeze_time(fields.Datetime.now() + timedelta(days=2)):
            usage = preset.get_available_slots()['usage_utc']
        self.assertEqual(usage[slot], [order.id])

    def _create_and_invoice_order(self):
        current_session = self.pos_config_usd.current_session_id
        order = self.env["pos.order"].create({
            "company_id": self.env.company.id,
            "session_id": current_session.id,
            "partner_id": self.partner.id,
            "lines": [[0, 0, {
                "name": "OL/0001",
                "product_id": self.product_a.id,
                "price_unit": 10,
                "qty": 1,
                "price_subtotal": 10,
                "price_subtotal_incl": 10,
                "total_cost": 10,
            }]],
            "amount_paid": 10,
            "amount_total": 10,
            "amount_tax": 0,
            "amount_return": 0,
            "to_invoice": True,
            "last_order_preparation_change": "{}",
        })
        ctx = {"active_ids": [order.id], "active_id": order.id}
        self.env["pos.make.payment"].with_context(ctx).create({
            "amount": 10,
            "payment_method_id": self.cash_payment_method.id,
        }).with_context(ctx).check()
        res = order.action_pos_order_invoice()
        return self.env["account.move"].browse(res["res_id"])

    def test_pos_order_partner_bank_id(self):
        self.pos_config_usd.open_ui()
        # Case 1: journal bank allows out payment
        allowed_bank = self.env["res.partner.bank"].create({
            "account_number": "FR7612345678901234567890123",
            "partner_id": self.company.partner_id.id,
            "bank_name": "Test Bank",
            "allow_out_payment": True,
        })
        self.cash_payment_method.journal_id.bank_account_id = allowed_bank
        invoice = self._create_and_invoice_order()
        self.assertEqual(
            invoice.partner_bank_id,
            allowed_bank,
            "Invoice should use journal bank account when allowed."
        )

        # Case 2: journal bank not allowed + no company fallback
        self.pos_config_usd.open_ui()
        blocked_bank = self.env["res.partner.bank"].create({
            "account_number": "FR7612345678901234567890124",
            "partner_id": self.company.partner_id.id,
            "bank_name": "Test Bank",
        })
        self.cash_payment_method.journal_id.bank_account_id = blocked_bank
        invoice = self._create_and_invoice_order()
        self.assertNotEqual(
            invoice.partner_bank_id.id,
            blocked_bank.id,
            "Invoice should not use journal bank account when not allowed."
        )

    def test_invoiced_order_keeps_preset_slot(self):
        preset = self.env['pos.preset'].create({'name': 'Delivery'})
        self.pos_config_usd.open_ui()
        self.pos_config_usd.current_session_id.set_opening_control(0, None)
        slot = fields.Datetime.to_string(fields.Datetime.now() + timedelta(days=1))
        order = self._create_and_invoice_order().pos_order_ids
        order.write({'preset_id': preset.id, 'preset_time': slot})
        usage = preset.get_available_slots()['usage_utc']
        self.assertEqual(usage[slot], [order.id])

    def test_order_invoiced_after_session_closed(self):
        """Test that an order can be invoiced after its session is closed.
        Scenario:
            1. Create a POS session and two orders:
            - Order A: Not to be invoiced immediately.
            - Order B: To be invoiced immediately.
            2. Close the POS session.
            3. Ensure:
            - Both orders have `reversed_move_ids` unset.
            4. Assign a partner to Order A and invoice it AFTER the session is closed.
            - Confirm that `reversed_move_ids` is set accordingly.
        """
        order_data = {
            'line_data': [
                {'product_id': self.ten_dollars_with_10_incl.product_variant_id.id},
                {'product_id': self.twenty_dollars_with_10_incl.product_variant_id.id},
            ],
            'payment_data': [
                {'payment_method_id': self.bank_payment_method.id, 'amount': 30},
            ],
        }

        self.pos_config_usd.open_ui()
        current_session = self.pos_config_usd.current_session_id

        order_no_invoice, _ = self.create_backend_pos_order({**order_data, 'to_invoice': False, 'partner_id': False})
        order_invoiced_immediate, _ = self.create_backend_pos_order({**order_data, 'to_invoice': True, 'partner_id': self.partner.id})

        total_cash_payment = sum(
            current_session.mapped('order_ids.payment_ids')
            .filtered(lambda p: p.payment_method_id.type == 'cash')
            .mapped('amount')
        )
        current_session.post_closing_cash_details(total_cash_payment)
        current_session.close_session_from_ui()

        # Ensure the session is closed
        self.assertEqual(current_session.state, 'closed')

        # Initial state: no reversal moves for both orders
        self.assertFalse(order_no_invoice.reversed_move_ids,
                        "Order with 'to_invoice' = False should have no reversal moves after session is closed.")
        self.assertFalse(order_invoiced_immediate.reversed_move_ids,
                        "Immediate invoiced order should have no reversal moves after session is closed.")

        # Now, set a partner and invoice the order after the session is closed
        order_no_invoice.partner_id = self.partner
        order_no_invoice.action_pos_order_invoice()

        # Confirm that reversal move(s) are now set
        reversal_moves = self.env['account.move'].search([('reversed_pos_order_id', '=', order_no_invoice.id)])
        self.assertEqual(order_no_invoice.reversed_move_ids, reversal_moves,
                        "Reversal move should be set for the order invoiced after the session is closed.")

    def test_order_invoiced_in_foreign_currency_after_session_closed(self):
        """The reversal move of an order invoiced after its session is closed must stay
        balanced in company currency when the order is in a foreign currency, even when
        the individually converted and rounded product/tax balances do not sum up to the
        converted payment total."""
        eur = self.env.ref('base.EUR')
        (eur.rate_ids | self.company.currency_id.rate_ids).unlink()
        self.env['res.currency.rate'].create({
            'name': fields.Date.today(),
            'currency_id': eur.id,
            'company_id': self.company.id,
            # 20.0 * 0.4007 -> 8.01 and 3.0 * 0.4007 -> 1.20, while 23.0 * 0.4007 -> 9.22:
            # per-line conversions drift by 0.01 from the converted payment total.
            'inverse_company_rate': 0.4007,
        })

        # 20.0 EUR + 15% excluded tax = 23.0 EUR, paid by bank: 8.01 + 1.20 vs 9.22 -> -0.01
        order, _ = self.create_backend_pos_order({
            'pos_config': self.pos_config_eur,
            'line_data': [
                {'product_id': self.twenty_dollars_with_15_excl.product_variant_id.id},
            ],
            'payment_data': [
                {'payment_method_id': self.bank_payment_method.id},
            ],
        })
        # 1.14 EUR + 15% excluded tax = 1.31 EUR: 0.46 + 0.07 vs 0.52 -> +0.01, so the two
        # drifts cancel each other out and the session closing entry itself stays balanced.
        self.create_backend_pos_order({
            'pos_config': self.pos_config_eur,
            'line_data': [
                {'product_id': self.twenty_dollars_with_15_excl.product_variant_id.id, 'price_unit': 1.14},
            ],
            'payment_data': [
                {'payment_method_id': self.bank_payment_method.id},
            ],
        })

        current_session = self.pos_config_eur.current_session_id
        current_session.close_session_from_ui()
        self.assertEqual(current_session.state, 'closed')

        order.partner_id = self.partner
        order.action_pos_order_invoice()

        reversal_move = order.reversed_move_ids
        self.assertEqual(reversal_move.state, 'posted')
        self.assertAlmostEqual(sum(reversal_move.line_ids.mapped('balance')), 0.0)
        self.assertAlmostEqual(sum(reversal_move.line_ids.mapped('amount_currency')), 0.0)

    def test_payment_difference_accounting_items(self):
        """Verify that the amount of the accounting items are correct when closing a session with a payment difference."""
        self.product1 = self.env['product.product'].create({
            'name': 'Test Product',
            'lst_price': 100,
        })
        # Make a sale paid by bank
        self.pos_config_usd.open_ui()
        session_id = self.pos_config_usd.current_session_id
        order = self.env['pos.order'].create({
            'company_id': self.env.company.id,
            'session_id': session_id.id,
            'partner_id': False,
            'lines': [Command.create({
                'name': 'OL/0001',
                'product_id': self.product1.id,
                'price_unit': 100.00,
                'discount': 0,
                'qty': 1,
                'tax_ids': False,
                'price_subtotal': 100.00,
                'price_subtotal_incl': 100.00,
            })],
            'pricelist_id': self.pos_config_usd.pricelist_id.id,
            'amount_paid': 100.00,
            'amount_total': 100.00,
            'amount_tax': 0.0,
            'amount_return': 0.0,
            'to_invoice': False,
        })

        # Make payment
        payment_context = {"active_ids": order.ids, "active_id": order.id}
        order_payment = self.env['pos.make.payment'].with_context(**payment_context).create({
            'amount': order.amount_total,
            'payment_method_id': self.bank_payment_method.id
        })
        order_payment.with_context(**payment_context).check()

        session_id.action_pos_session_closing_control(bank_payment_method_diffs={self.bank_payment_method.id: -10.00})
        self.bank_payment_move = session_id._get_related_account_moves().filtered(lambda move: 'Combine Bank' in move.ref)
        self.assertRecordValues(self.bank_payment_move.line_ids.sorted('balance'), [{
            'balance': -100.0,
            'account_id': self.bank_payment_method.receivable_account_id.id,
        },
        {
            'balance': 10.0,
            'account_id': self.bank_payment_method.journal_id.loss_account_id.id,
        },
        {
            'balance': 90.0,
            'account_id': self.bank_payment_move.payment_ids.outstanding_account_id.id,
        }])

    def test_invoice_rounding_overpaid_backend(self):
        rouding_method = self.env['account.cash.rounding'].create({
            'name': 'Rounding up',
            'rounding': 0.05,
            'rounding_method': 'UP',
            'profit_account_id': self.company_data['default_account_revenue'].id,
            'loss_account_id': self.company_data['default_account_expense'].id,
        })

        self.product_a.write({
            'name': 'Product Test',
            'list_price': 149.99,
            'taxes_id': False,
        })

        self.pos_config_usd.write({
            'rounding_method': rouding_method.id,
            'cash_rounding': True,
            'only_round_cash_method': True,
        })

        self.pos_config_usd.open_ui()
        current_session = self.pos_config_usd.current_session_id

        pos_order_data = {
            'amount_paid': 149.99,
            'amount_tax': 0,
            'amount_return': 0.01,
            'amount_total': 149.99,
            'date_order': fields.Datetime.to_string(fields.Datetime.now()),
            'fiscal_position_id': False,
            'lines': [[0, 0, {
                'discount': 0,
                'price_unit': 149.99,
                'product_id': self.product_a.id,
                'price_subtotal': 149.99,
                'price_subtotal_incl': 149.99,
                'tax_ids': [[6, False, []]],
                'qty': 1,
            }]],
            'name': 'Order 12345-123-1234',
            'partner_id': self.partner.id,
            'session_id': current_session.id,
            'sequence_number': 2,
            'payment_ids': [[0, 0, {
                'amount': 100,
                'name': fields.Datetime.now(),
                'payment_method_id': self.cash_payment_method.id
            }], [0, 0, {
                'amount': 50,
                'name': fields.Datetime.now(),
                'payment_method_id': self.bank_payment_method.id
            }]],
            'uuid': '12345-123-1234',
            'user_id': self.env.uid,
            'to_invoice': False,
        }
        self.env['pos.order'].sync_from_ui([pos_order_data])

        total_cash_payment = sum(current_session.mapped('order_ids.payment_ids').filtered(lambda payment: payment.payment_method_id.type == 'cash').mapped('amount'))
        current_session.post_closing_cash_details(total_cash_payment)
        current_session.close_session_from_ui()

        pos_order = self.env['pos.order'].search([])
        pos_order.action_pos_order_invoice()
        self.assertEqual(pos_order.state, 'done')

    def test_search_paid_order_ids(self):
        """ Test if the orders from other configs are excluded in search_paid_order_ids """
        other_pos_config = self.env['pos.config'].create({
            'name': 'Other POS',
        })
        self.pos_config_usd.open_ui()
        other_pos_config.open_ui()
        current_session = self.pos_config_usd.current_session_id
        other_session = other_pos_config.current_session_id

        paid_order_1, paid_order_2 = self.env['pos.order'].create([{
            'company_id': self.env.company.id,
            'session_id': session_id,
            'partner_id': self.partner.id,
            'lines': [
                Command.create({
                    'product_id': self.product_a.id,
                    'qty': 1,
                    'price_subtotal': 134.38,
                    'price_subtotal_incl': 134.38,
                }),
            ],
            'amount_tax': 0.0,
            'amount_total': 134.38,
            'amount_paid': 134.38,
            'amount_return': 0.0,
            'state': 'paid',
        } for session_id in (current_session.id, other_session.id)])

        order_ids = [oi[0] for oi in self.env['pos.order'].search_paid_order_ids(other_pos_config.id, [], 80, 0)['ordersInfo']]
        self.assertNotIn(paid_order_1.id, order_ids)
        self.assertIn(paid_order_2.id, order_ids)

        order_ids = [oi[0] for oi in self.env['pos.order'].search_paid_order_ids(other_pos_config.id, [('partner_id.complete_name', 'ilike', self.partner.complete_name)], 80, 0)['ordersInfo']]
        self.assertNotIn(paid_order_1.id, order_ids)
        self.assertIn(paid_order_2.id, order_ids)

    def test_session_name_gap(self):
        self.pos_config_usd.open_ui()
        session = self.pos_config_usd.current_session_id
        session.set_opening_control(0, None)
        current_session_name = session.name
        session.action_pos_session_closing_control()

        self.pos_config_usd.open_ui()
        session = self.pos_config_usd.current_session_id

        def _post_cash_details_message_patch(*_args, **_kwargs):
            raise UserError('Test Error')

        with patch.object(self.env.registry.models['pos.session'], "_post_cash_details_message", _post_cash_details_message_patch):
            with self.assertRaises(UserError):
                session.set_opening_control(0, None)

        session.set_opening_control(0, None)
        self.assertEqual(int(session.name.split('/')[1]), int(current_session_name.split('/')[1]) + 1)

    def test_open_ui_missing_country(self):
        """ Test that a POS can not be opened if it has no country """
        self.pos_config_usd.company_id.account_fiscal_country_id = False
        with self.assertRaises(ValidationError, msg="The company must have a fiscal country set."):
            self.pos_config_usd.open_ui()

    def test_branch_company_access_cost_currency_id(self):
        branch = self.env['res.company'].create({
            'name': 'Branch 1',
            'parent_id': self.env.company.id,
            'chart_template': self.env.company.chart_template,
            'country_id': self.env.company.country_id.id,
        })
        user = self.env['res.users'].create({
            'name': 'Branch user',
            'login': 'branch_user',
            'email': 'branch@yourcompany.com',
            'group_ids': [(6, 0, [self.ref('base.group_user'), self.ref('point_of_sale.group_pos_user')])],
            'company_ids': [(4, branch.id)],
            'company_id': branch.id,
        })
        product = self.env['product.product'].create({
            'name': 'Product A',
            'is_storable': True,
            'company_id': self.env.company.id,
        })
        config = self.env['pos.config'].with_company(branch).create({
            'name': 'Main',
            'company_id': branch.id,
        })
        config.payment_method_ids.filtered(lambda pm: pm.is_cash_count).unlink()

        config.open_ui()
        current_session = config.current_session_id

        order = self.env['pos.order'].with_user(user).with_company(branch).create({
            'session_id': current_session.id,
            'partner_id': self.partner.id,
            'company_id': branch.id,
            'lines': [(0, 0, {
                'name': "OL/0001",
                'product_id': product.id,
                'price_unit': 6,
                'discount': 0,
                'qty': 1,
                'tax_ids': [[6, False, []]],
                'price_subtotal': 6,
                'price_subtotal_incl': 6,
            })],
            'amount_paid': 6.0,
            'amount_total': 6.0,
            'amount_tax': 0.0,
            'amount_return': 0.0,
            'to_invoice': False,
            'last_order_preparation_change': '{}'
        })

        order_line = order.lines[0]
        self.env.invalidate_all()
        order_line.with_user(user).with_company(branch)._compute_total_cost()

    def test_delete_res_partner_linked_to_pos_order(self):
        """ Test that a partner linked to a pos order cannot be deleted. """
        partner = self.env['res.partner'].create({
            'name': 'Partner test',
        })
        self.pos_config_usd.open_ui()
        current_session = self.pos_config_usd.current_session_id

        self.env['pos.order'].create({
            'company_id': self.env.company.id,
            'session_id': current_session.id,
            'partner_id': partner.id,
            'lines': [(0, 0, {
                'name': "OL/0001",
                'product_id': self.product.id,
                'price_unit': 450,
                'discount': 0,
                'qty': 1,
                'tax_ids': [[6, False, []]],
                'price_subtotal': 450,
                'price_subtotal_incl': 450,
            })],
            'pricelist_id': self.pos_config_usd.pricelist_id.id,
            'amount_paid': 450.0,
            'amount_total': 450.0,
            'amount_tax': 0.0,
            'amount_return': 0.0,
            'to_invoice': False,
            'last_order_preparation_change': '{}'
        })

        with self.assertRaises(ValidationError, msg='You cannot delete a customer that has point of sales orders. You can archive it instead.'):
            partner.unlink()

    def test_split_payment_linked_to_accounting_partner(self):
        self.bank_payment_method.write({'split_transactions': True})
        self.pos_config_usd.open_ui()
        current_session = self.pos_config_usd.current_session_id

        child_partner = self.env['res.partner'].create({
            'name': 'partner1 child',
            'parent_id': self.partner.id
        })
        product_order = {
            'amount_paid': 750,
            'amount_tax': 0,
            'amount_return': 0,
            'amount_total': 750,
            'date_order': fields.Datetime.to_string(fields.Datetime.now()),
            'fiscal_position_id': False,
            'lines': [[0, 0, {
                'discount': 0,
                'price_unit': 750.0,
                'product_id': self.product.id,
                'price_subtotal': 750.0,
                'price_subtotal_incl': 750.0,
                'tax_ids': [[6, False, []]],
                'qty': 1,
            }]],
            'name': 'Order 12345-123-1234',
            'partner_id': child_partner.id,
            'session_id': current_session.id,
            'sequence_number': 2,
            'payment_ids': [[0, 0, {
                'amount': 750,
                'name': fields.Datetime.now(),
                'payment_method_id': self.bank_payment_method.id
            }]],
            'uuid': '12345-123-1234',
            'user_id': self.env.uid,
            'to_invoice': False}

        self.env['pos.order'].sync_from_ui([product_order])
        current_session.close_session_from_ui()
        order_balance = current_session.move_id.line_ids.filtered(
            lambda l: l.account_id.account_type == "asset_receivable"
            and l.partner_id == self.partner
        ).balance
        payment_balance = current_session.bank_payment_ids.move_id.line_ids.filtered(
            lambda l: l.account_id.account_type == "asset_receivable"
            and l.partner_id == self.partner
        ).balance
        self.assertEqual(order_balance + payment_balance, 0)

    def test_draft_orders_products_loading(self):
        """ Test that products are correctly loaded when limited product loading is enabled and there are draft orders. """
        self.env['ir.config_parameter'].sudo().set_int('point_of_sale.limited_product_count', 1)
        self.pos_config_usd.open_ui()
        current_session = self.pos_config_usd.current_session_id
        self.env['pos.order'].create([{
            'company_id': self.env.company.id,
            'session_id': current_session.id,
            'partner_id': self.partner.id,
            'lines': [
                Command.create({
                    'product_id': product.id,
                    'qty': 1,
                    'price_subtotal': 1,
                    'price_subtotal_incl': 1,
                }),
            ],
            'amount_tax': 0.0,
            'amount_total': 1,
            'amount_paid': 1,
            'amount_return': 0.0,
            'state': 'draft',
        } for product in (self.product_a, self.product_b)])

        data = current_session.with_context(pos_limited_loading=True).load_data([])
        loaded_product_ids = [p['id'] for p in data['product.product']]
        self.assertIn(self.product_a.id, loaded_product_ids)
        self.assertIn(self.product_b.id, loaded_product_ids)

    def test_filter_local_data_no_errors(self):
        new_company = self.env['res.company'].create({
            'name': 'New Company',
            'country_id': self.env.company.country_id.id,
            'currency_id': self.env.company.currency_id.id,
        })
        self.pos_config_usd.open_ui()
        current_session = self.pos_config_usd.current_session_id
        product = self.env['product.product'].create({
            'name': 'Product A',
            'is_storable': True,
            'available_in_pos': True,
            'lst_price': 200.0,
            'company_id': new_company.id,
        })
        self.env.transaction.clear()
        data = current_session.with_context(allowed_company_ids=self.env.company.ids).filter_local_data({'product.product': [product.id]})
        self.assertIn(product.id, data['product.product'])

    def test_string_sequence_number(self):
        self.pos_config_usd.open_ui()
        current_session = self.pos_config_usd.current_session_id
        current_session.config_id.order_seq_id.prefix = '/AA'
        current_session.config_id.order_seq_id.suffix = '1.B'
        product_order = {
            'amount_paid': 750,
            'amount_tax': 0,
            'amount_return': 0,
            'amount_total': 750,
            'date_order': fields.Datetime.to_string(fields.Datetime.now()),
            'lines': [[0, 0, {
                'price_unit': 750.0,
                'product_id': self.product.id,
                'price_subtotal': 750.0,
                'price_subtotal_incl': 750.0,
                'tax_ids': [[6, False, []]],
                'qty': 1,
            }]],
            'name': 'Order 12345-123-1234',
            'partner_id': False,
            'session_id': current_session.id,
            'payment_ids': [[0, 0, {
                'amount': 750,
                'name': fields.Datetime.now(),
                'payment_method_id': self.bank_payment_method.id
            }]],
            'uuid': '12345-123-1234',
            'user_id': self.env.uid,
            'to_invoice': False}

        self.env['pos.order'].sync_from_ui([product_order])
        order = self.env['pos.order'].search([])
        self.assertEqual(order.name, f"/AA - {order.pos_reference.split('-')[-1]} - 1.B")

    def test_create_journal_and_payment_methods_bank_journal_explicit_company_currency(self):
        """A bank journal whose currency is explicitly set to the company currency
        (instead of left empty) must still be found and used, not treated as a
        foreign-currency journal."""
        self.env['pos.payment.method'].search([]).write({'active': False})
        self.company_data['default_journal_bank'].currency_id = self.company.currency_id
        _, pm_ids = self.pos_config_usd._create_journal_and_payment_methods()
        bank_pm = self.env['pos.payment.method'].browse(pm_ids).filtered(lambda pm: pm.name == 'Card')
        self.assertEqual(bank_pm.journal_id, self.company_data['default_journal_bank'])

    def test_payment_method_sequence(self):
        self.env['pos.payment.method'].search([]).write({'active': False})
        _, pm_ids = self.pos_config_usd._create_journal_and_payment_methods()
        # The 4th one is the online payment method, which is not created without demo data,
        methods = self.env['pos.payment.method'].browse(pm_ids)[:3]
        self.assertEqual(methods.mapped('name'), ['Cash', 'Card', 'Customer Account'])
        self.assertEqual(methods.mapped('sequence'), [1, 2, 4])
        new_pm = self.env['pos.payment.method'].create({'name': 'Quick Pay'})
        self.assertEqual(new_pm.sequence, 5)

    def test_reversal_move_tax_base_amount_sign(self):
        """When a POS order is invoiced after its session is closed, `_create_misc_reversal_move`
        creates a reversal misc entry by negating `balance` and `amount_currency`. It must also
        negate `tax_base_amount` on the tax lines, otherwise the reversal ends up with the tax
        leg on one side (e.g. debit) and a base amount signed for the opposite direction, which
        breaks any downstream report reading `tax_base_amount` directly (Audit view, journal
        items XLSX export, etc.). See client incident where reversal moves showed a negative
        base amount alongside a positive debit.
        """
        order_data = {
            'line_data': [
                {'product_id': self.twenty_dollars_with_15_excl.product_variant_id.id},
            ],
            'payment_data': [
                {'payment_method_id': self.bank_payment_method.id, 'amount': 23},
            ],
        }

        self.pos_config_usd.open_ui()
        current_session = self.pos_config_usd.current_session_id
        order, _ = self.create_backend_pos_order({**order_data, 'order_data': {'to_invoice': False}})
        current_session.close_session_from_ui()
        self.assertEqual(current_session.state, 'closed')

        order.partner_id = self.partner_jcb
        order.action_pos_order_invoice()

        reversal_move = self.env['account.move'].search(
            [('reversed_pos_order_id', '=', order.id)], limit=1
        )
        self.assertTrue(reversal_move, "Invoicing after session close should create a reversal misc move")

        tax_lines = reversal_move.line_ids.filtered(lambda l: l.display_type == 'tax')
        self.assertTrue(tax_lines, "Reversal move should have at least one tax line")

        for tax_line in tax_lines:
            self.assertNotEqual(tax_line.balance, 0.0)
            self.assertNotEqual(tax_line.tax_base_amount, 0.0)
            self.assertEqual(
                tax_line.balance > 0,
                tax_line.tax_base_amount > 0,
                "Reversal tax line %s: balance=%s but tax_base_amount=%s "
                "(signs must agree; _create_misc_reversal_move should negate tax_base_amount)" % (
                    tax_line.name, tax_line.balance, tax_line.tax_base_amount,
                ),
            )

    def test_order_invoiced_customer_account_after_session_closed(self):
        """Test that an order paid via customer account can be invoiced after its session is closed.
           Then make sure that the reversal move is reconciled with the PoS session account move line so that only the invoice remains open.
        """
        order_data = {
            'line_data': [
                {'product_id': self.twenty_dollars_with_10_incl.product_variant_id.id},
            ],
            'payment_data': [
                {'payment_method_id': self.credit_payment_method.id, 'amount': 20},
            ],
            'order_data': {
                'partner_id': self.partner.id,
            },
        }

        self.pos_config_usd.open_ui()
        current_session = self.pos_config_usd.current_session_id

        order_no_invoice, _ = self.create_backend_pos_order({**order_data, 'to_invoice': False})

        current_session.close_session_from_ui()
        self.assertEqual(current_session.state, 'closed')

        order_no_invoice.action_pos_order_invoice()
        customer_account_receivable_entry = current_session.move_id.line_ids.filtered(lambda l: l.partner_id == self.partner)
        reversal_receivable_entry = order_no_invoice.reversed_move_ids.line_ids.filtered(lambda l: l.account_id == self.partner.property_account_receivable_id)
        self.assertTrue(customer_account_receivable_entry.reconciled)
        self.assertTrue(reversal_receivable_entry.reconciled)
        self.assertEqual(customer_account_receivable_entry.reconciled_lines_ids, reversal_receivable_entry)

    def test_reinvoice_order_after_session_closed(self):
        """Re-invoicing an order whose invoice was deleted after closing must only
        reverse the closing entry if that entry booked the order's sale."""
        order_data = {
            'line_data': [
                {'product_id': self.twenty_dollars_with_10_incl.product_variant_id.id},
            ],
            'payment_data': [
                {'payment_method_id': self.credit_payment_method.id, 'amount': 20},
            ],
            'order_data': {
                'partner_id': self.partner.id,
            },
        }

        def partner_balance():
            return sum(self.env['account.move.line'].search([
                ('partner_id', '=', self.partner.id),
                ('account_id', '=', self.partner.property_account_receivable_id.id),
                ('parent_state', '=', 'posted'),
            ]).mapped('balance'))

        def delete_invoice(order):
            invoice = order.account_move
            invoice.button_draft()
            invoice.unlink()

        self.pos_config_usd.open_ui()
        current_session = self.pos_config_usd.current_session_id
        order_invoiced, _ = self.create_backend_pos_order({
            **order_data,
            'order_data': {**order_data['order_data'], 'to_invoice': True},
        })
        order_not_invoiced, _ = self.create_backend_pos_order(order_data)
        self.assertTrue(order_invoiced.account_move)
        self.assertFalse(order_not_invoiced.account_move)
        current_session.close_session_from_ui()
        self.assertEqual(current_session.state, 'closed')
        self.assertTrue(current_session.move_id)
        self.assertEqual(partner_balance(), 40)

        # Invoiced at closing: the closing entry never booked it, nothing to reverse
        delete_invoice(order_invoiced)
        order_invoiced.action_pos_order_invoice()
        self.assertTrue(order_invoiced.account_move)
        self.assertFalse(order_invoiced.reversed_move_ids)
        self.assertEqual(partner_balance(), 40)

        # Invoiced after closing: reversed once, not again when re-invoiced
        order_not_invoiced.action_pos_order_invoice()
        self.assertEqual(len(order_not_invoiced.reversed_move_ids), 1)
        self.assertEqual(partner_balance(), 40)
        delete_invoice(order_not_invoiced)
        order_not_invoiced.action_pos_order_invoice()
        self.assertEqual(len(order_not_invoiced.reversed_move_ids), 1)
        self.assertEqual(partner_balance(), 40)

    def test_reinvoice_order_invoiced_from_wizard_after_session_closed(self):
        """An order invoiced from the "Create Invoices" wizard while its session is open is
        left out of the closing entry, so re-invoicing it after closing reverses nothing."""
        order_data = {
            'line_data': [
                {'product_id': self.twenty_dollars_with_10_incl.product_variant_id.id},
            ],
            'payment_data': [
                {'payment_method_id': self.credit_payment_method.id, 'amount': 20},
            ],
            'order_data': {
                'partner_id': self.partner.id,
            },
        }
        self.pos_config_usd.open_ui()
        current_session = self.pos_config_usd.current_session_id
        order, _ = self.create_backend_pos_order(order_data)
        # Uninvoiced order so that the session has a closing entry
        self.create_backend_pos_order(order_data)
        self.env['pos.make.invoice'].create({}).with_context(active_ids=order.ids).action_create_invoices()
        self.assertTrue(order.account_move)
        self.assertTrue(order.to_invoice)
        current_session.close_session_from_ui()
        self.assertEqual(current_session.state, 'closed')
        self.assertTrue(current_session.move_id)

        invoice = order.account_move
        invoice.button_draft()
        invoice.unlink()
        order.action_pos_order_invoice()
        self.assertTrue(order.account_move)
        self.assertFalse(order.reversed_move_ids)
        receivable_lines = self.env['account.move.line'].search([
            ('partner_id', '=', self.partner.id),
            ('account_id', '=', self.partner.property_account_receivable_id.id),
            ('parent_state', '=', 'posted'),
        ])
        self.assertEqual(sum(receivable_lines.mapped('balance')), 40)

    def test_invoice_wizard_after_session_closed(self):
        """An order invoiced from the "Create Invoices" wizard after its session is closed
        must reverse the closing entry, which booked its sale."""
        self.pos_config_usd.open_ui()
        current_session = self.pos_config_usd.current_session_id
        order, _ = self.create_backend_pos_order({
            'line_data': [
                {'product_id': self.twenty_dollars_with_10_incl.product_variant_id.id},
            ],
            'payment_data': [
                {'payment_method_id': self.credit_payment_method.id, 'amount': 20},
            ],
            'order_data': {
                'partner_id': self.partner.id,
            },
        })
        current_session.close_session_from_ui()
        self.assertEqual(current_session.state, 'closed')

        self.env['pos.make.invoice'].create({}).with_context(active_ids=order.ids).action_create_invoices()
        self.assertTrue(order.account_move)
        self.assertEqual(len(order.reversed_move_ids), 1)
        receivable_lines = self.env['account.move.line'].search([
            ('partner_id', '=', self.partner.id),
            ('account_id', '=', self.partner.property_account_receivable_id.id),
            ('parent_state', '=', 'posted'),
        ])
        self.assertEqual(sum(receivable_lines.mapped('balance')), 20)

    def test_add_two_lines_with_same_uuid_through_sync_from_ui(self):
        """Test that adding two lines with the same UUID doesn't cause issues."""
        self.pos_config_usd.open_ui()
        order_data = {
            'line_data': [
                {'product_id': self.product.product_variant_id.id},
            ],
        }
        order, _ = self.create_backend_pos_order({**order_data})
        sync_from_ui_values = {
            "access_token": order.access_token,
            "date_order": fields.Datetime.to_string(fields.Datetime.now()),
            "session_id": self.pos_config_usd.current_session_id.id,
            "company_id": self.env.company.id,
            "amount_tax": 0.0,
            "amount_total": 10.0,
            "amount_paid": 0,
            "amount_return": 0,
            "uuid": order.uuid,
            "id": order.id,
            "state": "draft",
            "lines": [
                [
                0,
                0,
                {
                    "product_id": self.product.product_variant_id.id,
                    "price_unit": 10.0,
                    "qty": 2,
                    "price_subtotal": 20.0,
                    "price_subtotal_incl": 20.0,
                    "tax_ids": [],
                    "uuid": order.lines[0].uuid,
                }
                ]
            ]
        }
        self.env['pos.order'].sync_from_ui([{
            **sync_from_ui_values,
        }])
        self.assertEqual(len(order.lines), 1, "Two lines with the same UUID were created")
        self.assertEqual(order.lines[0].qty, 2, "The quantity of the line should have been updated to 2")

    def test_manual_refund_negative_qty_invoice_creates_credit_note(self):
        """Invoicing a POS order created with negative qty (manual refund, no Refund action)
        must create a credit note (RINV/out_refund), not a customer invoice (INV)."""
        self.pos_config_usd.open_ui()

        # Create an order with negative qty only (no Refund action → is_refund stays False)
        order, _ = self.create_backend_pos_order({
            'order_data': {
                'partner_id': self.partner_mobt.id,
                'pricelist_id': self.pos_config_usd.pricelist_id.id,
            },
            'line_data': [
                {'product_id': self.ten_dollars_no_tax.product_variant_id.id, 'qty': -1},
            ],
            'payment_data': [
                {'payment_method_id': self.cash_payment_method.id, 'amount': -10},
            ],
        })

        self.assertEqual(order.state, 'paid')
        self.assertLess(order.amount_total, 0, 'Order total should be negative (manual refund).')
        self.assertFalse(order.is_refund, 'Order was not created via Refund action.')

        order.action_pos_order_invoice()

        self.assertTrue(order.account_move, 'An invoice/credit note should be created.')
        self.assertEqual(
            order.account_move.move_type,
            'out_refund',
            'Invoicing a manual refund (negative qty) must create a credit note (RINV), not a customer invoice.',
        )

    def test_pos_payment_direction_and_accounts(self):
        """Ensure POS payments create correct inbound/outbound payments and accounts and related journal items"""

        def _do_pos_transaction(amount, split, index):
            self.bank_payment_method.write({'split_transactions': split})
            self.pos_config_usd.open_ui()
            current_session = self.pos_config_usd.current_session_id
            product_order = {
                'amount_paid': amount,
                'amount_tax': 0,
                'amount_return': 0,
                'amount_total': amount,
                'date_order': fields.Datetime.to_string(fields.Datetime.now()),
                'lines': [[0, 0, {
                    'price_unit': 100.0,
                    'product_id': self.product.id,
                    'price_subtotal': amount,
                    'price_subtotal_incl': amount,
                    'qty': 1 if amount > 0 else -1,
                }]],
                'name': f'Order {index}',
                'partner_id': self.partner.id,
                'session_id': current_session.id,
                'payment_ids': [[0, 0, {
                    'amount': amount,
                    'payment_method_id': self.bank_payment_method.id
                }]],
                'uuid': f'12345-123-1253{index}',
                'user_id': self.env.uid,
                'to_invoice': False
            }
            self.env['pos.order'].sync_from_ui([product_order])
            current_session.close_session_from_ui()
            return current_session

        self.bank_payment_method.outstanding_account_id = self.inbound_payment_method_line.payment_account_id.id
        session_ids = [
            _do_pos_transaction(amount, split, idx).id
            for idx, (amount, split) in enumerate([(100, False), (-100, False), (100, True), (-100, True)])
        ]
        payments = self.env['account.payment'].search([('pos_session_id', 'in', session_ids)], order='id')
        self.assertRecordValues(
            payments,
            [
                {
                    "payment_type": "inbound",
                    "outstanding_account_id": self.bank_payment_method.outstanding_account_id.id,
                    "destination_account_id": self.bank_payment_method.receivable_account_id.id,
                },
                {
                    "payment_type": "outbound",
                    "outstanding_account_id": self.bank_payment_method.outstanding_account_id.id,
                    "destination_account_id": self.bank_payment_method.receivable_account_id.id,
                },
                {
                    "payment_type": "inbound",
                    "outstanding_account_id": self.bank_payment_method.outstanding_account_id.id,
                    "destination_account_id": self.bank_payment_method.receivable_account_id.id,
                },
                {
                    "payment_type": "outbound",
                    "outstanding_account_id": self.bank_payment_method.outstanding_account_id.id,
                    "destination_account_id": self.bank_payment_method.receivable_account_id.id,
                },
            ],
        )

        for payment in payments:
            move_lines = payment.move_id.line_ids.sorted('balance')
            if payment.payment_type == "inbound":
                self.assertRecordValues(move_lines, [
                    {'account_id': self.bank_payment_method.receivable_account_id.id},
                    {'account_id': self.bank_payment_method.outstanding_account_id.id},
                ])
            else:
                self.assertRecordValues(move_lines, [
                    {'account_id': self.bank_payment_method.outstanding_account_id.id},
                    {'account_id': self.bank_payment_method.receivable_account_id.id},
                ])

    def test_pricelist_item_date_loading(self):
        """Pricelist items respect date_start/date_end on full and incremental loads."""
        pricelist = self.env['product.pricelist'].create({'name': 'Date Test Pricelist'})
        self.pos_config_usd.write({
            'use_pricelist': True,
            'available_pricelist_ids': [(6, 0, pricelist.ids)],
            'pricelist_id': pricelist.id,
        })
        self.pos_config_usd.open_ui()
        session = self.pos_config_usd.current_session_id

        now = fields.Datetime.now()
        item_data = {'pricelist_id': pricelist.id, 'compute_price': 'fixed', 'fixed_price': 10}

        item_no_dates = self.env['product.pricelist.item'].create(item_data)
        item_past_start = self.env['product.pricelist.item'].create({
            **item_data, 'date_start': now - timedelta(days=5),
        })
        item_future_start = self.env['product.pricelist.item'].create({
            **item_data, 'date_start': now + timedelta(days=5),
        })
        item_expired = self.env['product.pricelist.item'].create({
            **item_data, 'date_end': now - timedelta(days=1),
        })
        # date_start just became valid; will be fetched via the date_start window check.
        item_just_activated = self.env['product.pricelist.item'].create({
            **item_data, 'date_start': now - timedelta(days=3),
        })
        # Will be modified after last_server_date to bump its write_date.
        item_to_modify = self.env['product.pricelist.item'].create(item_data)

        # Backdate write_date for items that must appear stale during incremental load.
        old_date = now - timedelta(days=30)
        stale_items = item_future_start | item_just_activated | item_to_modify
        stale_items.flush_model()
        self.env.cr.execute(
            "UPDATE product_pricelist_item SET write_date = %s WHERE id IN %s",
            (old_date, tuple(stale_items.ids)),
        )
        stale_items.invalidate_recordset(['write_date'])

        # --- Full load ---
        data = session.load_data([])
        loaded_ids = {i['id'] for i in data['product.pricelist.item']}
        self.assertIn(item_no_dates.id, loaded_ids)
        self.assertIn(item_past_start.id, loaded_ids)
        self.assertIn(item_just_activated.id, loaded_ids)
        self.assertNotIn(item_future_start.id, loaded_ids)
        self.assertNotIn(item_expired.id, loaded_ids)

        # --- Incremental load ---
        # last_server_date = 10 days ago; item_just_activated has write_date = 30 days ago
        # so write_date < last_server_date, but date_start (3 days ago) > last_server_date
        last_server_date = fields.Datetime.to_string(now - timedelta(days=10))

        # Modify item_to_modify now (write_date = now > last_server_date).
        item_to_modify.write({'fixed_price': 99})

        data = session.with_context(pos_last_server_date=last_server_date).load_data([])
        loaded_ids = {i['id'] for i in data['product.pricelist.item']}
        self.assertIn(item_just_activated.id, loaded_ids,
            "item whose date_start fell inside the sync window must be fetched on incremental load")
        self.assertIn(item_to_modify.id, loaded_ids,
            "item modified after last_server_date must be fetched on incremental load")
        self.assertNotIn(item_future_start.id, loaded_ids,
            "item with date_start still in the future must not be fetched")

    def test_incremental_load_attribute_values_of_old_attribute(self):
        """Attribute values created after the last sync must be loaded even if
        their attribute was not modified since (it is not part of the delta)."""
        self.pos_config_usd.open_ui()
        session = self.pos_config_usd.current_session_id
        now = fields.Datetime.now()

        attribute = self.env['product.attribute'].create({
            'name': 'Vintage',
            'create_variant': 'always',
            'value_ids': [Command.create({'name': '2023'}), Command.create({'name': '2024'})],
        })
        # The attribute predates the last sync: backdate its write_date.
        attribute.flush_model()
        self.env.cr.execute(
            "UPDATE product_attribute SET write_date = %s WHERE id = %s",
            (now - timedelta(days=30), attribute.id),
        )
        attribute.invalidate_recordset(['write_date'])
        last_server_date = fields.Datetime.to_string(now - timedelta(days=10))

        # A configurable product created after the last sync, on that old attribute.
        template = self.env['product.template'].create({
            'name': 'Sèvre-et-Maine',
            'available_in_pos': True,
            'attribute_line_ids': [Command.create({
                'attribute_id': attribute.id,
                'value_ids': [Command.set(attribute.value_ids.ids)],
            })],
        })
        ptavs = template.attribute_line_ids.product_template_value_ids
        self.assertEqual(len(ptavs), 2)

        data = session.with_context(pos_last_server_date=last_server_date).load_data([])
        self.assertNotIn(attribute.id, {a['id'] for a in data['product.attribute']},
            "unchanged attribute is not part of the incremental load")
        self.assertTrue(set(template.attribute_line_ids.ids) <= {p['id'] for p in data['product.template.attribute.line']})
        self.assertTrue(set(template.product_variant_ids.ids) <= {p['id'] for p in data['product.product']})
        self.assertTrue(set(ptavs.ids) <= {v['id'] for v in data['product.template.attribute.value']},
            "attribute values of the new line must be loaded even if their attribute is unchanged")

        # A full load still returns them.
        data = session.load_data([])
        self.assertTrue(set(ptavs.ids) <= {v['id'] for v in data['product.template.attribute.value']})

    def test_load_product_from_pos_skips_archived_attribute_values(self):
        """A product loaded on demand (search, barcode) must not bring the
        archived values of its attribute lines, as the initial load does not."""
        self.pos_config_usd.open_ui()
        attribute = self.env['product.attribute'].create({
            'name': 'Grape',
            'create_variant': 'no_variant',
            'value_ids': [Command.create({'name': 'Chardonnay'}), Command.create({'name': 'Merlot'})],
        })
        template = self.env['product.template'].create({
            'name': 'Cuvee Wine',
            'available_in_pos': True,
            'attribute_line_ids': [Command.create({
                'attribute_id': attribute.id,
                'value_ids': [Command.set(attribute.value_ids.ids)],
            })],
        })
        chardonnay, merlot = template.attribute_line_ids.product_template_value_ids
        # Kept archived instead of deleted when the value is still referenced (e.g. on an order)
        chardonnay.ptav_active = False

        data = self.env['product.template'].load_product_from_pos(
            self.pos_config_usd.id, [('id', '=', template.id)],
        )
        self.assertEqual([v['id'] for v in data['product.template.attribute.value']], [merlot.id])

    def test_incremental_load_pricelist_of_changed_item(self):
        """The PoS only applies the rules listed in the item_ids of its cached
        pricelist: a rule created or edited after the last sync must resend its pricelist."""
        pricelist = self.env['product.pricelist'].create({'name': 'Premium'})
        edited_pricelist = self.env['product.pricelist'].create({
            'name': 'Edited',
            'item_ids': [Command.create({'compute_price': 'fixed', 'fixed_price': 10})],
        })
        other_pricelist = self.env['product.pricelist'].create({'name': 'Other'})
        pricelists = pricelist | edited_pricelist | other_pricelist
        self.pos_config_usd.write({
            'use_pricelist': True,
            'available_pricelist_ids': [Command.set(pricelists.ids)],
            'pricelist_id': other_pricelist.id,
        })
        self.pos_config_usd.open_ui()
        session = self.pos_config_usd.current_session_id
        now = fields.Datetime.now()
        pricelists.flush_model()
        pricelists.item_ids.flush_model()
        old_date = now - timedelta(days=30)
        self.env.cr.execute(
            "UPDATE product_pricelist SET write_date = %s WHERE id IN %s",
            (old_date, tuple(pricelists.ids)),
        )
        self.env.cr.execute(
            "UPDATE product_pricelist_item SET write_date = %s WHERE id IN %s",
            (old_date, tuple(pricelists.item_ids.ids)),
        )
        self.env.invalidate_all()
        last_server_date = fields.Datetime.to_string(now - timedelta(days=10))

        item = self.env['product.pricelist.item'].create({
            'pricelist_id': pricelist.id,
            'compute_price': 'fixed',
            'fixed_price': 12,
        })
        edited_pricelist.item_ids.fixed_price = 15

        data = session.with_context(pos_last_server_date=last_server_date).load_data([])
        self.assertIn(item.id, {i['id'] for i in data['product.pricelist.item']})
        loaded_pricelists = {p['id']: p for p in data['product.pricelist']}
        self.assertIn(pricelist.id, loaded_pricelists,
            "pricelist of a rule created after the last sync must be resent")
        self.assertIn(item.id, loaded_pricelists[pricelist.id]['item_ids'])
        self.assertIn(edited_pricelist.id, loaded_pricelists,
            "pricelist of a rule edited after the last sync must be resent")
        self.assertIn(edited_pricelist.item_ids.id, {i['id'] for i in data['product.pricelist.item']})
        self.assertNotIn(other_pricelist.id, loaded_pricelists,
            "unchanged pricelist is not part of the incremental load")

    def test_sequence_dynamic_prefix_suffix(self):
        """Test that sequence_number is correctly extracted when sequence has dynamic prefix/suffix."""
        self.pos_config_usd.open_ui()
        current_session = self.pos_config_usd.current_session_id
        # Use dynamic prefix and suffix with static hyphen separators
        current_session.config_id.order_seq_id.prefix = 'POS-%(year)s'
        current_session.config_id.order_seq_id.suffix = '-%(month)s'

        product_order = {
            'amount_paid': 750,
            'amount_tax': 0,
            'amount_return': 0,
            'amount_total': 750,
            'date_order': fields.Datetime.to_string(fields.Datetime.now()),
            'lines': [[0, 0, {
                'price_unit': 750.0,
                'product_id': self.product.id,
                'price_subtotal': 750.0,
                'price_subtotal_incl': 750.0,
                'tax_ids': [[6, False, []]],
                'qty': 1,
            }]],
            'name': 'Order 12345-123-1234',
            'partner_id': False,
            'session_id': current_session.id,
            'payment_ids': [[0, 0, {
                'amount': 750,
                'name': fields.Datetime.now(),
                'payment_method_id': self.bank_payment_method.id
            }]],
            'uuid': '12345-123-1234',
            'user_id': self.env.uid,
            'to_invoice': False
        }

        self.env['pos.order'].sync_from_ui([product_order])
        order = self.env['pos.order'].search([])

        # Verify order name contains interpolated year and month with static parts
        current_year = fields.Datetime.now().year
        current_month = fields.Datetime.now().strftime('%m')

        self.assertIn(f'POS-{current_year}', order.name,
            f"Order name should contain 'POS-{current_year}', got: {order.name}")
        self.assertIn(f'-{current_month}', order.name,
            f"Order name should contain '-{current_month}', got: {order.name}")

    def test_onchange_qty_fiscal_position_applied(self):
        """
        Test that _onchange_qty correctly applies the fiscal position tax mapping
        when computing price_subtotal and price_subtotal_incl on a pos.order.line.
        """
        self.pos_config_usd.open_ui()
        current_session = self.pos_config_usd.current_session_id

        fiscal_position = self.env['account.fiscal.position'].create({
            'name': 'fp',
            'sequence': 3,
        })

        tax_15 = self.env['account.tax'].create({
            'name': 'Tax 15%',
            'amount': 15.0,
            'amount_type': 'percent',
            'type_tax_use': 'sale',
            'price_include': False,
        })
        tax_10 = self.env['account.tax'].create({
            'name': 'Tax 10%',
            'amount': 10.0,
            'amount_type': 'percent',
            'type_tax_use': 'sale',
            'price_include': False,
            'fiscal_position_ids': fiscal_position,
        })
        tax_10.original_tax_ids = tax_15

        product = self.env['product.product'].create({
            'name': 'FP Test Product',
            'type': 'consu',
            'list_price': 100,
            'taxes_id': [(6, 0, [tax_15.id])],
        })

        order = self.env['pos.order'].create({
            'company_id': self.env.company.id,
            'session_id': current_session.id,
            'partner_id': self.partner.id,
            'pricelist_id': self.partner.property_product_pricelist.id,
            'fiscal_position_id': fiscal_position.id,
            'lines': [
                (0, 0, {
                    'name': "OL/0001",
                    'product_id': product.id,
                    'price_unit': 100,
                    'discount': 0,
                    'qty': 1,
                    'tax_ids': [(6, 0, [tax_15.id])],
                    'price_subtotal': 100,
                    'price_subtotal_incl': 120,
                }),
            ],
            'amount_total': 100.0,
            'amount_tax': 10.0,
            'amount_paid': 0.0,
            'amount_return': 0.0,
        })

        with Form(order) as order_form:
            with order_form.lines.edit(0) as line:
                line.qty = 0
                line.qty = 1
                self.assertEqual(line.price_subtotal, 100)
                self.assertEqual(line.price_subtotal_incl, 110)

    def test_cash_in_out_has_no_partner(self):
        """The cashier is not the counterpart of a cash move: it must not be set as
        partner on the statement line nor on its journal items."""
        self.pos_config_usd.open_ui()
        session = self.pos_config_usd.current_session_id
        session.set_opening_control(0, False)
        session.try_cash_in_out('in', 10, 'Float', self.env.user.partner_id.id, {'translatedType': 'in'})

        cash_move = session.statement_line_ids
        self.assertFalse(cash_move.partner_id)
        self.assertFalse(cash_move.move_id.line_ids.partner_id)
        self.assertEqual(session.get_cash_in_out_list()[0]['cashier_name'], self.env.user.name)

        session.delete_cash_in_out(cash_move.id, self.env.user.partner_id.id)
        self.assertIn(f'{self.env.user.name}: 10.0', session.message_ids[0].body)

    def test_close_session_cash_out_without_accounting_rights(self):
        """A PoS manager without any accounting group cashes out, then closes
        the session with the counted cash matching the expected cash: the
        closed session must not record a cash difference.

        Each RPC of the closing flow runs in its own transaction, so the cache
        is cleared between the calls to reproduce the real flow.
        """
        pos_manager = self.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'PoS manager without accounting rights',
            'login': 'pos_manager_no_accounting',
            'group_ids': [Command.set([
                self.env.ref('base.group_user').id,
                self.env.ref('point_of_sale.group_pos_manager').id,
            ])],
        })
        self.assertFalse(pos_manager.has_group('account.group_account_invoice'))
        self.pos_config_usd.cash_control = True
        self.pos_config_usd.with_user(pos_manager).open_ui()
        session = self.pos_config_usd.current_session_id.with_user(pos_manager)
        session.set_opening_control(0, False)

        self.create_backend_pos_order({
            'line_data': [{'product_id': self.ten_dollars_no_tax.product_variant_id.id}],
            'payment_data': [{'payment_method_id': self.cash_payment_method.id, 'amount': 10}],
        })
        session.try_cash_in_out('out', 4, 'Bank deposit', False, {'translatedType': 'Cash out'})
        self.env.invalidate_all()

        expected_cash = session.get_closing_control_data()['default_cash_details']['amount']
        self.assertEqual(expected_cash, 6)
        self.env.invalidate_all()
        self.assertEqual(session.post_closing_cash_details(expected_cash), {'successful': True})
        self.env.invalidate_all()
        session.update_closing_control_state_session(False)
        self.assertEqual(session.cash_register_balance_end, 6)
        self.assertEqual(session.cash_register_difference, 0)
        closing_message = session.message_ids.filtered(lambda m: 'Closing difference' in (m.body or ''))
        self.assertIn('Closing difference: $\xa00.00', closing_message.body.unescape())
        self.env.invalidate_all()
        self.assertEqual(session.close_session_from_ui(), {'successful': True})
        self.env.invalidate_all()

        self.assertEqual(session.state, 'closed')
        self.assertEqual(session.cash_real_transaction, -4)
        self.assertEqual(session.cash_register_balance_end, 6)
        self.assertEqual(session.cash_register_difference, 0)
        # cash out + cash payments of the session, no loss/profit line
        self.assertRecordValues(session.sudo().statement_line_ids.sorted('id'), [
            {'amount': -4},
            {'amount': 10},
        ])

    def test_refund_of_a_global_discount(self):
        """ The global discount line pins in 'extra_tax_data' base and tax amounts that cannot be
        recomputed from its price. The UI does not refund that line, it applies the discount again
        on the refund order, where the refunded lines are negative and the discount is therefore
        positive. Those pinned amounts have to be booked as they are on both orders, otherwise an
        order and its refund do not cancel each other in the closing entry of the session.
        """
        AccountTax = self.env['account.tax']
        company = self.env.company
        product = self.twenty_dollars_with_10_incl.product_variant_id

        def discount_line(quantity):
            """ The values the UI stores for a 25% global discount on 'quantity' x that product. """
            base_lines = [AccountTax._prepare_base_line_for_taxes_computation(
                None, product_id=product, tax_ids=product.taxes_id, price_unit=product.lst_price,
                quantity=quantity, currency_id=company.currency_id, rate=1.0,
            )]
            AccountTax._add_tax_details_in_base_lines(base_lines, company)
            AccountTax._round_base_lines_tax_details(base_lines, company)
            line = AccountTax._prepare_global_discount_lines(base_lines, company, 'percent', 25.0)[0]
            return {
                'product_id': product.id,
                'qty': line['quantity'],
                'price_unit': company.currency_id.round(line['price_unit']),
                'extra_tax_data': AccountTax._export_base_line_extra_tax_data(line),
            }

        self.pos_config_usd.open_ui()
        for quantity in (1, -1):
            self.create_backend_pos_order({
                'order_data': {'is_refund': quantity < 0},
                'line_data': [{'product_id': product.id, 'qty': quantity}, discount_line(quantity)],
                'payment_data': [{'payment_method_id': self.cash_payment_method.id}],
            })

        session = self.pos_config_usd.current_session_id
        session.post_closing_cash_details(sum(session.order_ids.payment_ids.mapped('amount')))
        session.close_session_from_ui()
        tax_lines = session.move_id.line_ids.filtered(lambda line: line.display_type == 'tax')
        self.assertAlmostEqual(
            sum(tax_lines.mapped('balance')), 0.0,
            msg="The taxes of an order and of its refund should cancel each other.",
        )

    def test_pos_invoice_in_multiple_active_company(self):
        """ Invoicing with another active company uses the order company's receivable and reconciles the reversal. """
        company_a = self.env.company
        company_b = self.setup_other_company(name='Company B')['company']
        partner_a = self.env['res.partner'].create({'name': 'Partner A'})
        receivable_account = partner_a.with_company(company_a).property_account_receivable_id

        self.pos_config_usd.open_ui()
        session = self.pos_config_usd.current_session_id
        self.twenty_dollars_with_15_incl.taxes_id = [Command.set(self.tax_fiften_incl.ids)]
        order, _ = self.create_backend_pos_order({
            'order_data': {
                'partner_id': partner_a.id,
            },
            'line_data': [
                {'product_id': self.twenty_dollars_with_15_incl.product_variant_id.id},
            ],
            'payment_data': [
                {'payment_method_id': self.credit_payment_method.id, 'amount': 20},
            ],
        })
        self.assertEqual(order.state, 'paid')
        session.close_session_from_ui()
        self.assertEqual(session.state, 'closed')

        order.with_context(allowed_company_ids=[company_b.id, company_a.id]).action_pos_order_invoice()

        session_line = session.move_id.line_ids.filtered(lambda l: l.partner_id == partner_a)
        reversal_line = order.reversed_move_ids.line_ids.filtered(lambda l: l.account_id == receivable_account)
        invoice_line = order.account_move.line_ids.filtered(lambda l: l.display_type == 'payment_term')
        self.assertRecordValues(session_line + reversal_line + invoice_line, [
            {'account_id': receivable_account.id, 'reconciled': True, 'reconciled_lines_ids': reversal_line.ids, 'amount_residual': 0},
            {'account_id': receivable_account.id, 'reconciled': True, 'reconciled_lines_ids': session_line.ids, 'amount_residual': 0},
            {'account_id': receivable_account.id, 'reconciled': False, 'reconciled_lines_ids': [], 'amount_residual': 20},
        ])
