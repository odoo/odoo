# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.tests import tagged

from .common import TestInPosBase


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestPosFlow(TestInPosBase):
    """
    Test class for GSTR-related POS functionality.
    """
    _test_user_groups = None  # FIXME list needed groups

    def test_invoice_order_after_session_closed(self):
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

        with self.with_pos_session():
            # Create a POS order without an invoice, simulating basic sale and payment
            pos_order_going_to_invoice = self._create_order({
                'pos_order_lines_ui_args': [
                    (self.product_a, 2.0),  # 2 units of product A
                    (self.product_b, 2.0),  # 2 units of product B
                ],
                'payments': [(self.bank_pm1, 630.0)],  # Payment of 630 through bank payment method
            })
            # Create a POS order with an invoice and a linked customer
            pos_order_with_invoice = self._create_order({
                'pos_order_lines_ui_args': [
                    (self.product_a, 3.0),  # 3 units of product A
                    (self.product_b, 3.0),  # 3 units of product B
                ],
                'payments': [(self.bank_pm1, 945.0)],  # Payment of 945 through bank payment method
                'customer': self.partner_a,
            })

        # Initial state: no reversal moves for both orders
        self.assertFalse(pos_order_going_to_invoice.reversed_move_ids,
                        "Order with 'to_invoice' = False should have no reversal moves after session is closed.")
        self.assertFalse(pos_order_with_invoice.reversed_move_ids,
                        "Immediate invoiced order should have no reversal moves after session is closed.")

        b2c_invoice_number = pos_order_going_to_invoice._l10n_in_get_b2c_invoice_number()
        # Now, set a partner and invoice the order after the session is closed
        # with self.with_pos_session() as session2:
        pos_order_going_to_invoice.partner_id = self.partner_a
        pos_order_going_to_invoice.action_pos_order_invoice()

        self.assertIn(b2c_invoice_number, pos_order_going_to_invoice.account_move.invoice_origin.split(', '))
        self.assertEqual(
            pos_order_going_to_invoice.order_receipt_generate_data()['extra_data']['l10n_in_invoice_number'],
            pos_order_going_to_invoice.account_move.name,
        )

        # Confirm that reversal move(s) are now set
        reversal_moves = self.env['account.move'].search([('reversed_pos_order_id', '=', pos_order_going_to_invoice.id)])
        self.assertEqual(pos_order_going_to_invoice.reversed_move_ids, reversal_moves,
                        "Reversal move should be set for the order invoiced after the session is closed.")
        self.assertInvoiceValues(reversal_moves, [
            {'product_id': self.product_a.id, 'l10n_in_hsn_code': '1111', 'product_uom_id': self.product_a.uom_id.id, 'debit': 200.0, 'credit': 0.0},
            {'product_id': self.product_b.id, 'l10n_in_hsn_code': '2222', 'product_uom_id': self.product_b.uom_id.id, 'debit': 400.0, 'credit': 0.0},
            {'product_id': False, 'l10n_in_hsn_code': False, 'product_uom_id': False, 'debit': 15.0, 'credit': 0.0},
            {'product_id': False, 'l10n_in_hsn_code': False, 'product_uom_id': False, 'debit': 15.0, 'credit': 0.0},
            {'product_id': False, 'l10n_in_hsn_code': False, 'product_uom_id': False, 'debit': 0.0, 'credit': 630.0},
        ], {
            'move_type': 'out_refund',
            'journal_id': self.config.journal_id.id,
            'ref': f"Reversal of B2C invoice {b2c_invoice_number}",
            'amount_untaxed': 600.0,
            'amount_tax': 30.0,
            'amount_total': 630.0,
        })
        self.assertEqual(pos_order_going_to_invoice.amount_total, 630.0,
                        "The total amount of the order should match the reversal move total.")

    def test_b2c_invoice_numbers(self):
        order_info = {
            'pos_order_lines_ui_args': [(self.product_a, 1.0)],
            'payments': [(self.bank_pm1, 105.0)],
        }
        with self.mock_datetime_and_now('2023-11-29'), self.with_pos_session():
            draft_data = self.create_ui_order_data(**order_info)
            draft_data.update(state='draft', sequence_number=-123)
            draft_result = self.env['pos.order'].sync_from_ui([draft_data])
            walk_in_order = self.env['pos.order'].browse(draft_result['pos.order'][0]['id'])
            self.assertEqual(walk_in_order.sequence_number, 0)
            self.assertFalse(walk_in_order._l10n_in_get_b2c_invoice_number())
            walk_in_order.action_pos_order_paid()

            invoiced_order = self._create_order({
                **order_info,
                'customer': self.partner_a,
                'is_invoiced': True,
            })
            b2c_refund = self._create_refund_order(walk_in_order)
            b2b_refund = self._create_refund_order(invoiced_order, {'customer': self.partner_a, 'is_invoiced': True})
            walk_in_order.action_pos_order_paid()

            self.assertEqual(
                invoiced_order.order_receipt_generate_data()['extra_data']['l10n_in_invoice_number'],
                invoiced_order.account_move.name,
            )
        with self.mock_datetime_and_now('2024-12-02'), self.with_pos_session():
            customer_order = self._create_order({**order_info, 'customer': self.partner_a})
            next_refund = self._create_refund_order(customer_order)
        self.assertRecordValues(walk_in_order | invoiced_order | b2c_refund | b2b_refund | customer_order | next_refund, [
            {'sequence_number': 1},
            {'sequence_number': 0},
            {'sequence_number': 1},
            {'sequence_number': 0},
            {'sequence_number': 2},
            {'sequence_number': 2},
        ])
        self.assertEqual(walk_in_order.order_receipt_generate_data()['extra_data']['l10n_in_invoice_number'], f"{self.config.id}/1")
        self.assertEqual(b2c_refund.order_receipt_generate_data()['extra_data']['l10n_in_invoice_number'], f"R{self.config.id}/1")
