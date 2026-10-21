# Part of Odoo. See LICENSE file for full copyright and licensing details.

from unittest.mock import patch

from odoo import Command
from odoo.exceptions import UserError, ValidationError
from odoo.tests import tagged

from odoo.addons.account_payment.tests.common import AccountPaymentCommon
from odoo.addons.base.models.ir_qweb import QWebError


@tagged('-at_install', 'post_install')
class TestAccountPayment(AccountPaymentCommon):

    _test_user_groups = None  # FIXME list needed groups

    def test_no_amount_available_for_refund_when_no_tx(self):
        payment = self.env['account.payment'].create({'amount': 10})
        self.assertEqual(
            payment.amount_available_for_refund,
            0,
            msg="The value of `amount_available_for_refund` should be 0 when the payment was not"
                " created by a transaction."
        )

    def test_no_amount_available_for_refund_when_not_supported(self):
        self.provider.support_refund = 'none'
        tx = self._create_transaction('redirect', state='done')
        self._run_post_processing()  # Create the payment
        self.assertEqual(
            tx.payment_id.amount_available_for_refund,
            0,
            msg="The value of `amount_available_for_refund` should be 0 when the provider doesn't "
                "support refunds."
        )

    def test_full_amount_available_for_refund_when_not_yet_refunded(self):
        self._patch_provider_feature_support(support_refund='full_only')  # Must not be 'none'
        tx = self._create_transaction('redirect', state='done')
        self._run_post_processing()  # Create the payment
        self.assertAlmostEqual(
            tx.payment_id.amount_available_for_refund,
            tx.amount,
            places=2,
            msg="The value of `amount_available_for_refund` should be that of `total` when there "
                "are no linked refunds."
        )

    def test_full_amount_available_for_refund_when_refunds_are_pending(self):
        self._patch_provider_feature_support(
            support_refund='full_only',  # Must not be 'none'
            support_manual_capture='partial',  # To create transactions in the 'authorized' state
        )
        tx = self._create_transaction('redirect', state='done')
        self._run_post_processing()  # Create the payment
        for reference_index, state in enumerate(('draft', 'pending', 'authorized')):
            self._create_transaction(
                'dummy',
                amount=-tx.amount,
                reference=f'R-{tx.reference}-{reference_index + 1}',
                state=state,
                operation='refund',  # Override the computed flow
                source_transaction_id=tx.id,
            )
        self.assertAlmostEqual(
            tx.payment_id.amount_available_for_refund,
            tx.payment_id.amount,
            places=2,
            msg="The value of `amount_available_for_refund` should be that of `total` when all the "
                "linked refunds are pending (not in the state 'done')."
        )

    def test_no_amount_available_for_refund_when_fully_refunded(self):
        self._patch_provider_feature_support(support_refund='full_only')  # Must not be 'none'
        tx = self._create_transaction('redirect', state='done')
        self._run_post_processing()  # Create the payment
        self._create_transaction(
            'dummy',
            amount=-tx.amount,
            reference=f'R-{tx.reference}',
            state='done',
            operation='refund',  # Override the computed flow
            source_transaction_id=tx.id,
        )
        self._run_post_processing()
        self.assertEqual(
            tx.payment_id.amount_available_for_refund,
            0,
            msg="The value of `amount_available_for_refund` should be 0 when there is a linked "
                "refund of the full amount that is confirmed (state 'done')."
        )

    def test_no_full_amount_available_for_refund_when_partially_refunded(self):
        self._patch_provider_feature_support(support_refund='partial')
        tx = self._create_transaction('redirect', state='done')
        self._run_post_processing()  # Create the payment
        self._create_transaction(
            'dummy',
            amount=-(tx.amount / 10),
            reference=f'R-{tx.reference}',
            state='done',
            operation='refund',  # Override the computed flow
            source_transaction_id=tx.id,
        )
        self._run_post_processing()
        self.assertAlmostEqual(
            tx.payment_id.amount_available_for_refund,
            tx.payment_id.amount - (tx.amount / 10),
            places=2,
            msg="The value of `amount_available_for_refund` should be equal to the total amount "
                "minus the sum of the absolute amount of the refunds that are confirmed (state "
                "'done')."
        )

    def test_refunds_count(self):
        self._patch_provider_feature_support(support_refund='full_only')  # Must not be 'none'
        tx = self._create_transaction('redirect', state='done')
        self._run_post_processing()  # Create the payment
        for reference_index, operation in enumerate(
            ('online_redirect', 'online_direct', 'online_token', 'validation', 'refund')
        ):
            self._create_transaction(
                'dummy',
                reference=f'R-{tx.reference}-{reference_index + 1}',
                state='done',
                operation=operation,  # Override the computed flow
                source_transaction_id=tx.id,
            )
        self._run_post_processing()
        self.assertEqual(
            tx.payment_id.refunds_count,
            1,
            msg="The refunds count should only consider transactions with operation 'refund'."
        )

    def test_refund_message_author_is_logged_in_user(self):
        """Ensure that the chatter message author is the user processing the refund."""
        self._patch_provider_feature_support(support_refund='full_only')

        tx = self._create_transaction('redirect', state='done')
        self._run_post_processing()

        with patch.object(
            self.env.registry['account.payment'], 'message_post', autospec=True
        ) as message_post_mock:
            tx.action_refund()
            author_id = message_post_mock.call_args[1].get("author_id")

        self.assertEqual(author_id, self.user.partner_id.id)

    def test_pending_tx_does_not_cancel_payment(self):
        """When a token charge results in a 'pending' transaction (e.g SEPA),
        the payment must stay in draft, and be posted once the tx becomes 'done'"""
        payment_token = self._create_token()
        payment = self.env['account.payment'].create({
            'payment_type': 'inbound',
            'partner_type': 'customer',
            'amount': 100.0,
            'currency_id': self.currency.id,
            'partner_id': self.partner.id,
            'journal_id': self.provider.journal_id.id,
            'payment_method_line_id': self.inbound_payment_method_line.id,
            'payment_token_id': payment_token.id,
            'write_off_line_vals': [],
        })

        with patch.object(self.env.registry['payment.transaction'], '_send_payment_request',
                          lambda tx: self._update_transaction(tx, state="pending")):
            payment.with_context(payment_safe_write=True).action_post()

        self.assertEqual(payment.payment_transaction_id.state, 'pending')
        self.assertEqual(payment.state, 'paid')

    def test_action_post_calls_send_payment_request_only_once(self):
        payment_token = self._create_token()
        payment_without_token = self.env['account.payment'].create({
            'payment_type': 'inbound',
            'partner_type': 'customer',
            'amount': 2000.0,
            'date': '2019-01-01',
            'currency_id': self.currency.id,
            'partner_id': self.partner.id,
            'journal_id': self.provider.journal_id.id,
            'payment_method_line_id': self.inbound_payment_method_line.id,
        })
        payment_with_token = payment_without_token.copy()
        payment_with_token.payment_token_id = payment_token.id

        with patch(
            'odoo.addons.payment.models.payment_transaction.PaymentTransaction'
            '._charge_with_token'
        ) as patched:
            payment_without_token.with_context(payment_safe_write=True).action_post()
            patched.assert_not_called()
            payment_with_token.with_context(payment_safe_write=True).action_post()
            patched.assert_called_once()

    def test_duplicate_payment_does_not_copy_transaction_nor_token(self):
        token = self._create_token()
        tx = self._create_transaction('token', token_id=token.id, state='done')
        self._run_post_processing()
        payment = tx.payment_id
        self.assertEqual(payment.payment_token_id, token)

        payment_copy = payment.copy()

        self.assertFalse(payment_copy.payment_transaction_id)
        # Posting the copy must not charge the token again
        self.assertFalse(payment_copy.payment_token_id)
        self.assertEqual(payment.payment_transaction_id, tx)

    def test_no_payment_for_validations(self):
        tx = self._create_transaction(flow='dummy', operation='validation')  # Overwrite the flow
        self._run_post_processing()
        payment_count = self.env['account.payment'].search_count(
            [('payment_transaction_id', '=', tx.id)]
        )
        self.assertEqual(payment_count, 0, msg="validation transactions should not create payments")

    def test_payments_for_source_tx_with_children(self):
        self.provider.support_manual_capture = 'partial'
        source_tx = self._create_transaction(flow='direct', state='authorized')
        child_tx_1 = source_tx._create_child_transaction(100)
        child_tx_1.with_context(payment_safe_write=True)._set_done()
        child_tx_2 = source_tx._create_child_transaction(source_tx.amount - 100)
        self.assertEqual(
            source_tx.state,
            'authorized',
            msg="The source transaction should be authorized when the total processed amount of its"
                " children is not equal to the source amount.",
        )
        child_tx_2.with_context(payment_safe_write=True)._set_canceled()
        self.assertEqual(
            source_tx.state,
            'done',
            msg="The source transaction should be done when the total processed amount of its"
                " children is equal to the source amount.",
        )
        self._run_post_processing()
        self.assertTrue(child_tx_1.payment_id, msg="Child transactions should create payments.")
        self.assertFalse(
            source_tx.payment_id,
            msg="source transactions with done or cancel children should not create payments.",
        )

    def test_prevent_unlink_apml_with_active_provider(self):
        """ Deleting an account.payment.method.line that is related to a provider in 'test' or 'enabled' state
        should raise an error.
        """
        self.assertFalse(self.dummy_provider.is_live)
        self.dummy_provider.module_state = "installed"
        with self.assertRaises(UserError):
            self.dummy_provider.journal_id.inbound_payment_method_line_ids.unlink()

    def test_provider_journal_assignation(self):
        """ Test the computation of the 'journal_id' field and so, the link with the accounting side. """
        def get_payment_method_line(provider):
            return self.env['account.payment.method.line'].search([('payment_provider_id', '=', provider.id)])

        with self.mocked_get_payment_method_information():
            journal = self.company_data['default_journal_bank']
            provider = self.provider
            self.assertRecordValues(provider, [{'journal_id': journal.id}])

            # Test changing the journal.
            copy_journal = journal.copy()
            payment_method_line = get_payment_method_line(provider)
            provider.journal_id = copy_journal
            self.assertRecordValues(provider, [{'journal_id': copy_journal.id}])
            self.assertRecordValues(payment_method_line, [{'journal_id': copy_journal.id}])

            # Test duplication of the provider.
            payment_method_line.payment_account_id = self.inbound_payment_method_line.payment_account_id
            copy_provider = self.provider.copy()
            self.assertRecordValues(copy_provider, [{'journal_id': journal.id}])
            self.assertRecordValues(get_payment_method_line(copy_provider), [{
                'journal_id': journal.id,
                'payment_account_id': payment_method_line.payment_account_id.id,
            }])

            # We are able to have both on the same journal...
            method_line = get_payment_method_line(copy_provider)
            method_line.name = "dummy (copy)"
            provider.journal_id = journal

            # You can't have twice the same acquirer on the same journal.
            copy_provider_pml = get_payment_method_line(copy_provider)
            with self.assertRaises(ValidationError):
                journal.inbound_payment_method_line_ids = [Command.update(copy_provider_pml.id, {'payment_provider_id': provider.id})]

    def test_generate_payment_link_with_no_invoice_line(self):
        invoice = self.invoice.copy({'line_ids': self.invoice.line_ids.browse()})
        assert not invoice.line_ids
        payment_values = invoice._get_default_payment_link_values()

        self.assertDictEqual(payment_values, {
            'currency_id': invoice.currency_id.id,
            'partner_id': invoice.partner_id.id,
            'open_installments': [],
            'amount': None,
            'invoice_amount_due': None,
        })

    def test_payment_invoice_same_receivable(self):
        """
        Test that when creating a payment transaction, the payment uses the same account_id as the related invoice
        and not the partner accound_id
        """
        payment_term = self.env['account.payment.term'].create({
            'name': "early_payment_term",
            'company_id': self.company_data['company'].id,
            'discount_percentage': 10,
            'discount_days': 10,
            'early_discount': True,
        })
        invoice = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': self.partner.id,
            'currency_id': self.currency.id,
            'invoice_payment_term_id': payment_term.id,
            'invoice_line_ids': [
                Command.create({
                    'name': 'test line',
                    'price_unit': 100.0,
                    'tax_ids': [Command.set(self.company_data['default_tax_sale'].ids)],
                }),
                Command.create({
                    'name': 'test line 2',
                    'price_unit': 100.0,
                    'tax_ids': [Command.set(self.company_data['default_tax_sale'].ids)],
                }),
            ],
        })

        self.partner.property_account_receivable_id = self.env['account.account'].search([('name', '=', 'Account Payable')], limit=1)
        payment = self._create_transaction(
            reference='payment_3',
            flow='direct',
            state='done',
            amount=invoice.invoice_payment_term_id._get_amount_due_after_discount(
                invoice.amount_residual,
                invoice.amount_tax,
                currency=invoice.currency_id,
            ),
            invoice_ids=[invoice.id],
            partner_id=self.partner.id,
        ).with_context(payment_safe_write=True)._create_payment()

        self.assertNotEqual(self.partner.property_account_receivable_id, payment.destination_account_id)
        self.assertEqual(payment.destination_account_id, invoice.line_ids[-1].account_id)

    def test_epd_payment_with_mixed_taxes_fully_pays_invoice(self):
        """ Paying an invoice with an early payment discount must write off the discount on every
        base line, not only the first one, when invoice lines have different taxes. """
        payment_term = self.env['account.payment.term'].create({
            'name': "early_payment_term",
            'company_id': self.company_data['company'].id,
            'discount_percentage': 10,
            'discount_days': 10,
            'early_discount': True,
            'early_pay_discount_computation': 'included',
        })
        invoice = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': self.partner.id,
            'currency_id': self.currency.id,
            'invoice_payment_term_id': payment_term.id,
            'invoice_line_ids': [
                Command.create({
                    'name': 'taxed line',
                    'price_unit': 100.0,
                    'tax_ids': [Command.set(self.company_data['default_tax_sale'].ids)],
                }),
                Command.create({
                    'name': 'untaxed line',
                    'price_unit': 100.0,
                    'tax_ids': [Command.clear()],
                }),
            ],
        })
        invoice.action_post()

        self._create_transaction(
            reference='payment_epd_mixed_taxes',
            flow='direct',
            state='done',
            amount=invoice._get_invoice_next_payment_values()['amount_due'],
            invoice_ids=[invoice.id],
            partner_id=self.partner.id,
        ).with_context(payment_safe_write=True)._create_payment()

        self.assertTrue(invoice.currency_id.is_zero(invoice.amount_residual))
        self.assertEqual(invoice.payment_state, invoice._get_invoice_in_payment_state())

    def test_vendor_payment_name_remains_same_after_repost(self):
        """
        Test that modifying and reposting a vendor payment does not change its name, except when the journal is changed.
        """
        journal = self.company_data['default_journal_bank']

        payment = self.env['account.payment'].create({
            'partner_id': self.partner.id,
            'partner_type': 'supplier',
            'payment_type': 'outbound',
            'amount': 10,
            'journal_id': journal.id,
            'payment_method_line_id': journal.inbound_payment_method_line_ids[0].id,
        })
        payment.action_post()

        original_name = payment.move_id.name

        payment2 = self.env['account.payment'].create({
            'partner_id': self.partner.id,
            'partner_type': 'supplier',
            'payment_type': 'outbound',
            'amount': 20,
            'journal_id': journal.id,
            'payment_method_line_id': journal.inbound_payment_method_line_ids[0].id,
        })

        payment2.action_post()
        payment.move_id.button_draft()
        payment.move_id.line_ids.unlink()
        payment.amount = 30
        payment.move_id._compute_name()
        payment.move_id._post()

        self.assertEqual(
            payment.move_id.name,
            original_name,
            "Payment name should remain the same after reposting"
        )

        # Now try to change the journal, and check if the name is now updated
        payment.move_id.button_draft()
        new_journal = journal.copy()
        new_payment_method_line = new_journal.outbound_payment_method_line_ids[0]
        new_payment_method_line.write({'payment_account_id': payment.payment_method_line_id.payment_account_id.id})
        payment.write({
            'journal_id': new_journal.id,
            'payment_method_line_id': new_payment_method_line.id,
        })
        payment.move_id.action_post()
        self.assertNotEqual(
            payment.move_id.name,
            original_name,
            "Payment name should be updated after changing the journal"
        )

    def test_post_process_does_not_fail_on_cancelled_invoice(self):
        """ If the payment state is 'pending' and the invoice gets cancelled, and later the payment is confirmed,
            ensure that the _post_process() method does not raise an error.
        """
        invoice = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': self.partner.id,
            'invoice_line_ids': [
                Command.create({
                    'name': 'test line',
                    'price_unit': 100.0,
                }),
            ],
        })
        tx = self._create_transaction(
            flow='direct',
            state='pending',
            invoice_ids=[invoice.id],
        )
        invoice.button_cancel()
        self._update_transaction(tx, state='done')
        # _post_process() shouldn't raise an error even though the invoice is cancelled
        self._run_post_processing()
        self.assertEqual(tx.payment_id.state, 'paid')

    def test_post_process_only_posts_invoices_of_done_transactions(self):
        """ When several transactions are post-processed together, only the draft invoices of the
            confirmed transactions must be posted.
        """
        invoice_done, invoice_error = self.env['account.move'].create([{
            'move_type': 'out_invoice',
            'partner_id': self.partner.id,
            'invoice_line_ids': [
                Command.create({
                    'name': 'test line',
                    'price_unit': 100.0,
                }),
            ],
        } for _i in range(2)])
        tx_done = self._create_transaction(
            flow='direct',
            state='pending',
            reference='tx_done',
            invoice_ids=[invoice_done.id],
        )
        tx_error = self._create_transaction(
            flow='direct',
            state='pending',
            reference='tx_error',
            invoice_ids=[invoice_error.id],
        )
        self._update_transaction(tx_done, state='done')
        self._update_transaction(tx_error, state='error')
        (tx_done | tx_error).with_context(payment_safe_write=True)._post_process()
        self.assertEqual(invoice_done.state, 'posted')
        self.assertEqual(
            invoice_error.state,
            'draft',
            msg="The invoice of a failed transaction should not be posted.",
        )

    def test_payment_token_for_invoice_partner_is_available(self):
        """Test that the payment token of the invoice partner is available"""
        Wizard = self.env['account.payment.register'].with_context(active_model='account.move')
        bank_journal = self.company_data['default_journal_bank']
        payment_method_line = bank_journal.inbound_payment_method_line_ids.filtered(
            lambda line: line.payment_provider_id == self.dummy_provider,
        )
        self.assertTrue(payment_method_line)

        def payment_register_wizard(invoices):
            return Wizard.with_context(active_ids=invoices.ids).create({
                'payment_method_line_id': payment_method_line.id,
            })

        self.partner.write({
            'vat': 'BE0477472701',
            'child_ids': [Command.create({
                'name': name,
            }) for name in ("Child 1", "Child 2")],
        })
        child_1, child_2 = self.partner.child_ids
        invoice_1, invoice_2 = self.env['account.move'].create([{
            'partner_id': partner.id,
            'move_type': 'out_invoice',
            'invoice_line_ids': [Command.create({'product_id': self.product.id})],
        } for partner in (child_1, child_2)])
        invoice_1.action_post()
        payment_token = self._create_token(partner_id=child_1.id)
        wizard = payment_register_wizard(invoice_1)
        self.assertRecordValues(wizard, [{
            'suitable_payment_token_ids': payment_token.ids,
            'payment_token_id': payment_token.id,
        }])

        # Check that tokens assigned to the specific partner as well as their
        # commercial partner can be selected.
        parent_token = self._create_token(partner_id=self.partner.id)
        wizard = payment_register_wizard(invoice_1)
        self.assertEqual(wizard.suitable_payment_token_ids, payment_token + parent_token)

        # Check that payments for multiple invoices with multiple partners
        # only retrieve tokens assigned to a common commercial partner.
        invoice_2.action_post()
        wizard = payment_register_wizard(invoice_1 + invoice_2)
        self.assertEqual(wizard.suitable_payment_token_ids, parent_token)

    def test_generate_and_send_invoice_with_payment_link(self):
        """Test generating & sending invoices with the payment link enabled."""
        self.env.company.display_payment_link = True
        move = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': self.partner.id,
            'invoice_line_ids': [Command.create({'name': "$100", 'price_unit': 100.0})],
        })
        move.action_post()

        with patch.object(
            move.__class__, '_get_portal_payment_link', wraps=move._get_portal_payment_link,
        ) as payment_link_mock:
            self._assert_does_not_raise(
                QWebError,
                self.env['account.move.send']._generate_and_send_invoices(move),
            )
            self.assertTrue(payment_link_mock.called)

    def test_no_payment_link_without_online_payment(self):
        """The PDF payment link must not be displayed when invoices can't be paid online."""
        self.env.company.display_payment_link = True
        self.env['ir.config_parameter'].sudo().set_bool('account_payment.enable_portal_payment', False)
        move = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': self.partner.id,
            'invoice_line_ids': [Command.create({'name': "$100", 'price_unit': 100.0})],
        })
        move.action_post()
        self.assertFalse(move.display_payment_link)

    def test_post_process_existing_payment_provider_reference(self):
        """Provider reference should propagate to a pre-existing payment."""
        tx = self._create_transaction(
            "direct",
            provider_reference="provider_ref",
            state="done",
        )

        payment_method_line = tx.provider_id.journal_id.inbound_payment_method_line_ids.filtered(
            lambda line: line.payment_provider_id == tx.provider_id
        )

        payment = self.env["account.payment"].create({
            "amount": tx.amount,
            "payment_type": "inbound",
            "currency_id": tx.currency_id.id,
            "partner_id": tx.partner_id.id,
            "partner_type": "customer",
            "journal_id": tx.provider_id.journal_id.id,
            "company_id": tx.company_id.id,
            "payment_method_line_id": payment_method_line.id,
            "memo": tx.reference,
        })
        payment.action_post()

        tx.with_context(payment_safe_write=True).payment_id = payment

        with patch.object(
                self.env.registry["payment.transaction"],
                "_create_payment",
                autospec=True,
        ) as create_payment_mock:
            self._run_post_processing()

        create_payment_mock.assert_not_called()

        expected_reference = f"{tx.reference} - {tx.provider_reference}"
        self.assertEqual(payment.memo, expected_reference)

        liquidity_lines, counterpart_lines, _writeoff_lines = payment._seek_for_lines()
        expected_line_name = f"{payment.payment_method_line_id.name}: {expected_reference}"

        self.assertEqual(
            liquidity_lines.mapped("name"),
            [expected_line_name],
        )
        self.assertEqual(
            counterpart_lines.mapped("name"),
            [expected_line_name],
        )
