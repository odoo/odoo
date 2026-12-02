# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import timedelta
from unittest.mock import patch

from psycopg2 import OperationalError

from odoo import fields
from odoo.exceptions import AccessError, LockError, UserError, ValidationError
from odoo.tests import tagged
from odoo.tools import mute_logger
from odoo.tools.translate import code_translations

from odoo.addons.payment.tests.common import PaymentCommon


@tagged("-at_install", "post_install")
class TestPaymentTransaction(PaymentCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        cls.IrCron = cls.registry["ir.cron"]
        cls.PaymentTransaction = cls.registry["payment.transaction"]

    def test_is_live_when_created_by_live_provider(self):
        self.provider.is_live = True
        tx = self._create_transaction("redirect")
        self.assertTrue(tx.is_live)

    def test_is_not_live_when_created_by_test_provider(self):
        self.provider.is_live = False
        tx = self._create_transaction("redirect")
        self.assertFalse(tx.is_live)

    def test_write_guard_prevents_writing_on_transactions(self):
        tx = self._create_transaction("redirect")
        self.assertRaises(UserError, tx.write, {})

    def test_write_guard_can_be_bypassed(self):
        tx = self._create_transaction("redirect")
        self._assert_does_not_raise(UserError, tx.with_context(payment_safe_write=True).write, {})

    def test_capture_allowed_for_authorized_users(self):
        """Test that users who have access to a transaction can capture it."""
        if not self.env.ref("account.group_account_invoice", raise_if_not_found=False):
            self.skipTest("account needed for test")
        self.provider.support_manual_capture = "full_only"
        tx = self._create_transaction("redirect", state="authorized")
        user = self._prepare_user(self.internal_user, "account.group_account_invoice")
        self._assert_does_not_raise(AccessError, tx.with_user(user).action_capture)

    def test_void_allowed_for_authorized_users(self):
        """Test that users who have access to a transaction can void it."""
        if not self.env.ref("account.group_account_invoice", raise_if_not_found=False):
            self.skipTest("account needed for test")
        self.provider.support_manual_capture = "full_only"
        tx = self._create_transaction("redirect", state="authorized")
        user = self._prepare_user(self.internal_user, "account.group_account_invoice")
        self._assert_does_not_raise(AccessError, tx.with_user(user).action_void)

    def test_refund_allowed_for_authorized_users(self):
        """Test that users who have access to a transaction can refund it."""
        if not self.env.ref("account.group_account_invoice", raise_if_not_found=False):
            self.skipTest("account needed for test")
        self.provider.support_refund = "full_only"
        tx = self._create_transaction("redirect", state="done")
        user = self._prepare_user(self.internal_user, "account.group_account_invoice")
        self._assert_does_not_raise(AccessError, tx.with_user(user).action_refund)

    def test_capture_blocked_for_unauthorized_user(self):
        """Test that users who don't have access to a transaction cannot capture it."""
        self.provider.support_manual_capture = "full_only"
        tx = self._create_transaction("redirect", state="authorized")
        self.assertRaises(AccessError, tx.with_user(self.internal_user).action_capture)

    def test_void_blocked_for_unauthorized_user(self):
        """Test that users who don't have access to a transaction cannot void it."""
        self.provider.support_manual_capture = "full_only"
        tx = self._create_transaction("redirect", state="authorized")
        self.assertRaises(AccessError, tx.with_user(self.internal_user).action_void)

    def test_refund_blocked_for_unauthorized_user(self):
        """Test that users who don't have access to a transaction cannot refund it."""
        self.provider.support_refund = "full_only"
        tx = self._create_transaction("redirect", state="done")
        self.assertRaises(AccessError, tx.with_user(self.internal_user).action_refund)

    def test_received_message_is_one_translatable_sentence(self):
        """Test that the message of a transaction and the one of a refund are complete translatable
        sentences, so that each language can agree the article and the verb with the noun."""
        self.env['res.lang']._activate_lang('es_ES')
        key = ('payment', 'es_ES')
        previous = code_translations.get_python_translations(*key)
        code_translations.python_translations[key] = {
            **previous,
            "The transaction %(ref)s of %(formatted_amount)s has been confirmed.":
                "La transacción %(ref)s de %(formatted_amount)s ha sido confirmada.",
            "The refund %(ref)s of %(formatted_amount)s has been confirmed.":
                "El reembolso %(ref)s de %(formatted_amount)s ha sido confirmado.",
        }
        self.addCleanup(code_translations.python_translations.__setitem__, key, previous)
        tx = self._create_transaction('direct', state='done')
        refund_tx = self._create_transaction(
            'direct', reference='Test Refund', operation='refund', state='done'
        )

        self.assertIn('La transacción', tx.with_context(lang='es_ES')._get_received_message())
        self.assertIn('El reembolso', refund_tx.with_context(lang='es_ES')._get_received_message())

    def test_refunds_count(self):
        self.provider.support_refund = "full_only"  # Should simply not be False
        tx = self._create_transaction("redirect", state="done")
        for reference_index, operation in enumerate({
            "online_redirect",
            "online_direct",
            "online_token",
            "validation",
            "refund",
        }):
            self._create_transaction(
                "dummy",
                reference=f"R-{tx.reference}-{reference_index + 1}",
                state="done",
                operation=operation,  # Override the computed flow
                source_transaction_id=tx.id,
            )
            self._run_post_processing()

        self.assertEqual(
            tx.refunds_count,
            1,
            msg="The refunds count should only consider transactions with operation 'refund'.",
        )

    def test_capturing_tx_creates_child_tx(self):
        """Test that capturing a transaction creates a child capture transaction."""
        self.provider.capture_manually = True
        self.provider.support_manual_capture = "partial"
        source_tx = self._create_transaction("direct", state="authorized")
        child_tx = source_tx._capture()
        self.assertTrue(child_tx)
        self.assertNotEqual(child_tx, source_tx)

    def test_voiding_tx_creates_child_tx(self):
        """Test that voiding a transaction creates a child void transaction."""
        self.provider.capture_manually = True
        self.provider.support_manual_capture = "partial"
        source_tx = self._create_transaction("direct", state="authorized")
        child_tx = source_tx._void()
        self.assertTrue(child_tx)
        self.assertNotEqual(child_tx, source_tx)

    def test_refund_transaction_values(self):
        self.provider.support_refund = "partial"
        tx = self._create_transaction("redirect", state="done")

        # Test the default values of a full refund transaction
        refund_tx = tx._create_child_transaction(tx.amount, is_refund=True)
        self.assertEqual(
            refund_tx.reference,
            f"R-{tx.reference}",
            msg="The reference of the refund transaction should be the prefixed reference of the "
            "source transaction.",
        )
        self.assertLess(
            refund_tx.amount, 0, msg="The amount of a refund transaction should always be negative."
        )
        self.assertAlmostEqual(
            refund_tx.amount,
            -tx.amount,
            places=2,
            msg="The amount of the refund transaction should be taken from the amount of the "
            "source transaction.",
        )
        self.assertEqual(
            refund_tx.currency_id,
            tx.currency_id,
            msg="The currency of the refund transaction should be that of the source transaction.",
        )
        self.assertEqual(
            refund_tx.operation,
            "refund",
            msg="The operation of the refund transaction should be 'refund'.",
        )
        self.assertEqual(
            tx,
            refund_tx.source_transaction_id,
            msg="The refund transaction should be linked to the source transaction.",
        )
        self.assertEqual(
            refund_tx.partner_id,
            tx.partner_id,
            msg="The partner of the refund transaction should be that of the source transaction.",
        )

        # Test the values of a partial refund transaction with custom refund amount
        partial_refund_tx = tx._create_child_transaction(11.11, is_refund=True)
        self.assertAlmostEqual(
            partial_refund_tx.amount,
            -11.11,
            places=2,
            msg="The amount of the refund transaction should be the negative value of the amount "
            "to refund.",
        )

    def test_partial_capture_transaction_values(self):
        self.provider.support_manual_capture = "partial"
        self.provider.capture_manually = True
        tx = self._create_transaction("redirect", state="authorized")

        capture_tx = tx._create_child_transaction(11.11)
        self.assertEqual(
            capture_tx.reference,
            f"P-{tx.reference}",
            msg="The reference of a partial capture should be the prefixed reference of the source "
            "transaction.",
        )
        self.assertEqual(
            capture_tx.amount,
            11.11,
            msg="The amount of a partial capture should be the one passed as argument.",
        )
        self.assertEqual(
            capture_tx.currency_id,
            tx.currency_id,
            msg="The currency of the partial capture should be that of the source transaction.",
        )
        self.assertEqual(
            capture_tx.operation,
            tx.operation,
            msg="The operation of the partial capture should be the same as the source"
            " transaction.",
        )
        self.assertEqual(
            tx,
            capture_tx.source_transaction_id,
            msg="The partial capture transaction should be linked to the source transaction.",
        )
        self.assertEqual(
            capture_tx.partner_id,
            tx.partner_id,
            msg="The partner of the partial capture should be that of the source transaction.",
        )

    def test_capturing_child_tx_triggers_source_tx_state_update(self):
        self.provider.support_manual_capture = "partial"
        self.provider.capture_manually = True
        source_tx = self._create_transaction(flow="direct", state="authorized")
        child_tx_1 = source_tx._create_child_transaction(100)
        with patch.object(self.PaymentTransaction, "_update_source_transaction_state") as patched:
            child_tx_1.with_context(payment_safe_write=True)._set_done()
            patched.assert_called_once()

    def test_voiding_child_tx_triggers_source_tx_state_update(self):
        self.provider.support_manual_capture = "partial"
        self.provider.capture_manually = True
        source_tx = self._create_transaction(flow="direct", state="authorized")
        child_tx_1 = source_tx._create_child_transaction(100)
        self._update_transaction(child_tx_1, state="done")
        child_tx_2 = source_tx._create_child_transaction(source_tx.amount - 100)
        with patch.object(self.PaymentTransaction, "_update_source_transaction_state") as patched:
            child_tx_2.with_context(payment_safe_write=True)._set_canceled()
            patched.assert_called_once()

    def test_capturing_partial_amount_leaves_source_tx_authorized(self):
        self.provider.support_manual_capture = "partial"
        self.provider.capture_manually = True
        source_tx = self._create_transaction(flow="direct", state="authorized")
        child_tx_1 = source_tx._create_child_transaction(100)
        child_tx_1.with_context(payment_safe_write=True)._set_done()
        self.assertEqual(
            source_tx.state,
            "authorized",
            msg="The whole amount of the source transaction has not been processed yet, it's state "
            "should still be 'authorized'.",
        )

    def test_capturing_full_amount_confirms_source_tx(self):
        self.provider.support_manual_capture = "partial"
        self.provider.capture_manually = True
        source_tx = self._create_transaction(flow="direct", state="authorized")
        child_tx_1 = source_tx._create_child_transaction(100)
        child_tx_1.with_context(payment_safe_write=True)._set_done()
        child_tx_2 = source_tx._create_child_transaction(source_tx.amount - 100)
        child_tx_2.with_context(payment_safe_write=True)._set_canceled()
        self.assertEqual(
            source_tx.state,
            "done",
            msg="The whole amount of the source transaction has been processed, it's state is now "
            "'done'.",
        )

    def test_action_confirm_post_processes_tx(self):
        tx = self._create_transaction("redirect", state="done")
        tx.action_confirm()
        self.assertEqual(self.post_process_mock.call_count, 1)

    def test_action_post_process_acquires_lock(self):
        tx = self._create_transaction("redirect", state="done")
        with patch.object(
            self.PaymentTransaction, "try_lock_for_update"
        ) as try_lock_for_update_mock:
            tx.action_post_process()
        self.assertEqual(try_lock_for_update_mock.call_count, 1)

    def test_recording_payment_data_registers_payload(self):
        tx = self._create_transaction("redirect")
        payload = {"key": "value"}
        tx._record(payload)
        payment_data = self.env["payment.data"].search([("transaction_id", "=", tx.id)])
        self.assertEqual(len(payment_data), 1)
        self.assertDictEqual(payment_data.payload, payload)

    def test_recording_payment_data_triggers_processing_cron(self):
        tx = self._create_transaction("redirect")
        with patch.object(self.IrCron, "_trigger") as trigger_mock:
            tx._record({"key", "value"})
        self.assertEqual(trigger_mock.call_count, 1)

    def test_run_processing_triggers_cron_if_not_already_running(self):
        with patch.object(self.IrCron, "method_direct_trigger") as direct_trigger_mock:
            self.env["payment.transaction"]._run_processing()
        self.assertEqual(direct_trigger_mock.call_count, 1)

    def test_run_processing_does_not_trigger_cron_if_already_running(self):
        with (
            patch.object(self.IrCron, "lock_for_update", side_effect=LockError("dummy")),
            patch.object(self.IrCron, "method_direct_trigger") as direct_trigger_mock,
        ):
            self.env["payment.transaction"]._run_processing()
        self.assertEqual(direct_trigger_mock.call_count, 0)

    def test_processing_applies_updates_to_error_txs_with_valid_amount_data(self):
        self._disable_process_patcher()
        tx = self._create_transaction("redirect", state="error")
        with (
            patch.object(self.PaymentTransaction, "_validate_amount"),
            patch.object(self.PaymentTransaction, "_apply_updates") as apply_updates_mock,
        ):
            tx._process({})
        self.assertEqual(apply_updates_mock.call_count, 1)

    def test_processing_sets_authorized_and_done_tx_to_error_on_invalid_amount(self):
        self._disable_process_patcher()
        self.provider.support_manual_capture = "full_only"
        for state in ["authorized", "done"]:
            tx = self._create_transaction(
                "redirect", reference=f"Test {state}", state=state, amount=100
            )
            with patch.object(
                self.PaymentTransaction,
                "_extract_amount_data",
                return_value={"amount": 10, "currency_code": "USD"},
            ):
                tx.with_context(payment_safe_write=True)._process({})
            self.assertEqual(tx.state, "error")

    def test_processing_skips_amount_validation_for_non_authorized_and_done_states(self):
        self._disable_process_patcher()
        for state in ["draft", "pending", "error", "cancel"]:
            tx = self._create_transaction("redirect", reference=f"Test {state}", state=state)
            with patch.object(self.PaymentTransaction, "_validate_amount") as validate_amount_mock:
                tx._process({})
            self.assertEqual(validate_amount_mock.call_count, 0)

    def test_processing_tokenizes_validated_transaction(self):
        """Test that `_process` tokenizes 'authorized' and 'done' transactions when possible."""
        self._disable_process_patcher()
        self.provider.support_manual_capture = "partial"
        self.provider.capture_manually = True
        for state in ["authorized", "done"]:
            tx = self._create_transaction(
                "redirect", reference=f"Test {state}", state=state, tokenize=True
            )
            with (
                patch.object(self.PaymentTransaction, "_validate_amount", return_value=None),
                patch.object(
                    self.PaymentTransaction,
                    "_extract_token_values",
                    return_value={"provider_ref": "test"},
                ),
            ):
                tx.with_context(payment_safe_write=True)._process({})
            self.assertTrue(tx.token_id)

    def test_processing_only_tokenizes_when_requested(self):
        """Test that `_process` only triggers tokenization if the user requested it."""
        self._disable_process_patcher()
        tx = self._create_transaction("redirect", state="done", tokenize=False)
        with (
            patch.object(self.PaymentTransaction, "_validate_amount", return_value=None),
            patch.object(self.PaymentTransaction, "_tokenize") as tokenize_mock,
        ):
            tx._process({})
        self.assertEqual(tokenize_mock.call_count, 0)

    def test_validate_amount_skips_validation_transactions(self):
        """Test that the amount validation is skipped for validation transactions."""
        tx = self._create_transaction("redirect", operation="validation")
        with patch.object(
            self.PaymentTransaction,
            "_extract_amount_data",
            return_value={"amount": None, "currency_code": None},
        ):
            tx._validate_amount({})
        self.assertNotEqual(tx.state, "error")

    @mute_logger("odoo.addons.payment.models.payment_transaction")
    def test_update_state_to_illegal_target_state(self):
        tx = self._create_transaction("redirect", state="done")
        tx.with_context(payment_safe_write=True)._update_state(
            ["draft", "pending", "authorized"], "cancel", None
        )
        self.assertEqual(tx.state, "done")

    def test_update_state_to_extra_allowed_state(self):
        tx = self._create_transaction("redirect", state="done")
        tx.with_context(payment_safe_write=True)._update_state(
            ["draft", "pending", "authorized", "done"], "cancel", None
        )
        self.assertEqual(tx.state, "cancel")

    def test_updating_state_resets_post_processing_status(self):
        if self.account_payment_installed:
            self.skipTest("This test should not be run after account_payment is installed.")

        tx = self._create_transaction("redirect", state="draft")
        tx.with_context(payment_safe_write=True)._set_pending()
        self.assertFalse(tx.is_post_processed)
        self._run_post_processing()
        self.assertTrue(tx.is_post_processed)

        tx.with_context(payment_safe_write=True)._set_done()
        self.assertFalse(tx.is_post_processed)

    def test_validate_amount_uses_payment_minor_unit(self):
        self.currency_euro.rounding = 0.001
        tx = self._create_transaction("direct", amount=123.452, currency_id=self.currency_euro.id)
        with patch.object(
            self.PaymentTransaction,
            "_extract_amount_data",
            return_value={"amount": 123.45, "currency_code": self.currency_euro.name},
        ):
            tx._validate_amount({})
        self.assertNotEqual(tx.state, "error")

    def test_post_processing_cron_post_processes_transactions(self):
        self._create_transaction("redirect", state="done")
        self._run_post_processing()
        self.assertEqual(self.post_process_mock.call_count, 1)

    def test_post_processing_cron_skips_old_transactions(self):
        self._create_transaction(
            "redirect", state="done", last_state_change=fields.Datetime.now() - timedelta(days=2)
        )
        self._run_post_processing()
        self.assertEqual(self.post_process_mock.call_count, 0)

    def test_post_processing_cron_locks_records(self):
        tx = self._create_transaction("redirect", state="done")
        with patch.object(
            self.PaymentTransaction, "try_lock_for_update", return_value=tx
        ) as lock_mock:
            self._run_post_processing()
        self.assertEqual(lock_mock.call_count, 1)

    @mute_logger("odoo.addons.payment.models.payment_transaction")
    def test_post_processing_cron_releases_locks_when_post_processing_fails(self):
        self._create_transaction("redirect", state="done")
        with patch.object(self.IrCron, "_rollback_progress") as rollback_mock:
            self.post_process_mock.side_effect = OperationalError
            self._run_post_processing()
            self.post_process_mock.side_effect = Exception
            self._run_post_processing()
        self.assertEqual(rollback_mock.call_count, 2)

    def test_try_post_process_post_processes_transaction(self):
        tx = self._create_transaction("redirect", state="done")
        tx._try_post_process()
        self.assertEqual(self.post_process_mock.call_count, 1)

    def test_try_post_process_post_includes_source_transaction(self):
        source_tx = self._create_transaction("redirect", state="done")
        child_tx = source_tx._create_child_transaction(source_tx.amount)
        child_tx._try_post_process()
        self.assertEqual(self.post_process_mock.call_args[0][0], child_tx + source_tx)

    @mute_logger("odoo.addons.payment.models.payment_transaction")
    def test_try_post_process_rolls_back_on_failure(self):

        def fail_post_process(txs):
            txs.is_post_processed = True  # Have something to roll back
            raise ValidationError

        tx = self._create_transaction("redirect", state="done")
        self.post_process_mock.side_effect = fail_post_process
        tx._try_post_process()
        self.assertFalse(tx.is_post_processed)

    @mute_logger("odoo.addons.payment.models.payment_transaction")
    def test_try_post_process_defers_to_cron_on_failure(self):
        tx = self._create_transaction("redirect", state="done")
        post_processing_cron = self.env.ref("payment.post_processing_cron")
        post_processing_cron.active = True  # Allow triggering the cron
        trigger_count = self.env["ir.cron.trigger"].search_count([
            ("cron_id", "=", post_processing_cron.id)
        ])
        self.post_process_mock.side_effect = Exception
        tx._try_post_process()
        new_trigger_count = self.env["ir.cron.trigger"].search_count([
            ("cron_id", "=", post_processing_cron.id)
        ])
        self.assertEqual(new_trigger_count, trigger_count + 1)

    def test_try_post_process_notifies_client_on_success(self):
        tx = self._create_transaction("redirect", state="done")
        with patch.object(self.PaymentTransaction, "_notify_status") as notify_status_mock:
            tx._try_post_process()
        self.assertEqual(notify_status_mock.call_count, 1)

    @mute_logger("odoo.addons.payment.models.payment_transaction")
    def test_try_post_process_notifies_client_on_failure(self):
        tx = self._create_transaction("redirect", state="done")
        self.post_process_mock.side_effect = Exception
        with patch.object(self.PaymentTransaction, "_notify_status") as notify_status_mock:
            tx._try_post_process()
        self.assertEqual(notify_status_mock.call_count, 1)

    def test_post_process_with_lock_skips_post_processed_transactions(self):
        tx = self._create_transaction("redirect", state="done", is_post_processed=True)
        tx._post_process_with_lock()
        self.assertFalse(self.post_process_mock.call_args.args[0])

    def test_post_process_with_lock_acquires_lock(self):
        tx = self._create_transaction("redirect", state="done")
        with patch.object(
            self.PaymentTransaction, "try_lock_for_update"
        ) as try_lock_for_update_mock:
            tx._post_process_with_lock()
        self.assertEqual(try_lock_for_update_mock.call_count, 1)
