# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import timedelta
from unittest.mock import patch

from odoo import fields
from odoo.exceptions import UserError
from odoo.fields import Command
from odoo.tests import tagged

from odoo.addons.payment_loyalty.tests.common import publish_loyalty_provider
from odoo.addons.sale_loyalty.tests.common import TestSaleCouponCommon


@tagged("-at_install", "post_install")
class TestGiftCardPayment(TestSaleCouponCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        publish_loyalty_provider(cls.env, "gift_card", cls.env.company)
        cls.env["loyalty.generate.wizard"].with_context(active_id=cls.program_gift_card.id).create({
            "coupon_qty": 1,
            "points_granted": 100,
        }).generate_coupons()
        cls.gift_card = cls.program_gift_card.coupon_ids
        cls.order = cls._create_so(  # Total of 115 with the 15% tax
            order_line=[Command.create({"product_id": cls.product_A.id})],
            user_id=cls._test_user.id,  # The tests run as this salesman, who sees only own orders
        )

    def _run_processing(self):
        with self.registry_test_mode():
            self.env(su=True).ref("payment.processing_cron").method_direct_trigger()

    def _invoice_order_paid_with_gift_card(self):
        self.gift_card.points = 1000
        tx = self.order._pay_with_gift_card(self.gift_card)
        self.order.action_confirm()
        self._run_processing()
        invoice = self.order.sudo()._create_invoices()  # Invoicing is an accounting task
        invoice.action_post()
        return tx, invoice

    def _confirm_order_paid_by_gift_card(self):
        tx = self.order._pay_with_gift_card(self.gift_card)
        self.order.action_confirm()
        self._run_processing()
        return tx

    def test_gift_card_holds_at_most_its_balance(self):
        tx = self.order._pay_with_gift_card(self.gift_card)
        self.assertEqual(tx.amount, 100)

    def test_gift_card_holds_at_most_the_unpaid_amount(self):
        self.gift_card.points = 1000
        tx = self.order._pay_with_gift_card(self.gift_card)
        self.assertEqual(tx.amount, 115)

    def test_gift_card_hold_counts_as_paid_amount(self):
        self.order._pay_with_gift_card(self.gift_card)
        self.assertEqual(self.order.amount_paid, 100)

    def test_gift_card_covering_the_order_keeps_it_draft(self):
        # The customer may still change the cart; the order is confirmed at the end of the checkout
        self.gift_card.points = 1000
        self.order._pay_with_gift_card(self.gift_card)
        self.assertEqual(self.order.state, "draft")

    def test_held_balance_is_not_available_twice(self):
        self.order._pay_with_gift_card(self.gift_card)
        other_order = self._create_so(
            order_line=[Command.create({"product_id": self.product_A.id})]
        )
        with self.assertRaises(UserError):
            other_order._pay_with_gift_card(self.gift_card)

    def test_gift_card_cannot_be_applied_twice_on_an_order(self):
        self.gift_card.points = 50
        self.order._pay_with_gift_card(self.gift_card)
        self.gift_card.points = 100
        with self.assertRaises(UserError):
            self.order._pay_with_gift_card(self.gift_card)

    def test_gift_card_cannot_pay_an_already_paid_order(self):
        self.gift_card.points = 1000
        self.order._pay_with_gift_card(self.gift_card)
        other_gift_card = (
            self
            .env["loyalty.card"]
            .sudo()
            .create({  # Card setup is a manager task
                "program_id": self.program_gift_card.id,
                "points": 100,
            })
        )
        with self.assertRaisesRegex(UserError, "already paid"):
            self.order._pay_with_gift_card(other_gift_card)

    def test_gift_card_hold_locks_balance_like_direct_payments(self):
        # A row lock alone lets a concurrent hold, committed after this snapshot, spend it twice
        with patch.object(
            self.registry["loyalty.card"], "_lock_balance", autospec=True
        ) as lock_balance_mock:
            self.order._pay_with_gift_card(self.gift_card)
        lock_balance_mock.assert_called_once_with(self.gift_card)

    def test_voiding_gift_card_hold_releases_balance(self):
        self.order._pay_with_gift_card(self.gift_card)._void_gift_card_holds()
        self.assertEqual(self.gift_card._get_available_amount(), 100)

    def test_hold_does_not_debit_gift_card(self):
        self.order._pay_with_gift_card(self.gift_card)
        self.assertEqual(self.gift_card.points, 100)

    def test_order_confirmation_debits_gift_card(self):
        self.order._pay_with_gift_card(self.gift_card)
        self.order.action_confirm()
        self._run_processing()
        self.assertEqual(self.gift_card.points, 0)

    def test_order_confirmation_settles_gift_card_transaction(self):
        tx = self.order._pay_with_gift_card(self.gift_card)
        self.order.action_confirm()
        self._run_processing()
        self.assertEqual(tx.state, "done")

    def test_order_confirmation_creates_payment_on_gift_card_transaction(self):
        # The payment must be on the transaction linked to the order to reach its invoices
        tx = self.order._pay_with_gift_card(self.gift_card)
        self.order.action_confirm()
        self._run_processing()
        self.assertTrue(tx.payment_id)

    def test_invoice_of_order_paid_with_gift_card_has_no_amount_due(self):
        _tx, invoice = self._invoice_order_paid_with_gift_card()
        self.assertEqual(invoice.amount_residual, 0)

    def test_gift_card_hold_of_quotation_is_not_offered_for_capture(self):
        # The confirmation captures the hold; an earlier capture can't follow later cart changes
        self.order._pay_with_gift_card(self.gift_card)
        self.assertFalse(self.order.has_authorized_transaction_ids)

    def test_order_confirmation_hides_capture_of_gift_card_hold(self):
        # The capture waits for the processing cron; the hold is still authorized until then
        self.order._pay_with_gift_card(self.gift_card)
        self.order.action_confirm()
        self.assertFalse(self.order.has_authorized_transaction_ids)

    def test_invoice_hides_capture_of_gift_card_hold_being_captured(self):
        self.order._pay_with_gift_card(self.gift_card)
        self.order.action_confirm()
        invoice = self.order._create_invoices()
        self.assertFalse(invoice.authorized_transaction_ids)

    def test_capture_during_gift_card_capture_debits_gift_card_once(self):
        tx = self.order._pay_with_gift_card(self.gift_card)
        self.order.action_confirm()
        tx._capture()
        self._run_processing()
        self.assertEqual(self.gift_card.points, 0)

    def test_order_cancellation_releases_gift_card_hold(self):
        tx = self.order._pay_with_gift_card(self.gift_card)
        self.order._action_cancel()
        self.assertEqual(tx.state, "cancel")

    def test_confirmed_order_cancellation_credits_gift_card_back(self):
        self._confirm_order_paid_by_gift_card()
        self.order._action_cancel()
        self.assertEqual(self.gift_card.points, 100)

    def test_confirmed_order_cancellation_confirms_gift_card_refund(self):
        self._confirm_order_paid_by_gift_card()
        self.order._action_cancel()
        refund_tx = (
            self
            .env["payment.transaction"]
            .sudo()
            .search([("operation", "=", "refund"), ("provider_code", "=", "gift_card")])
        )
        self.assertEqual(refund_tx.mapped("state"), ["done"])

    def test_confirmed_order_cancellation_creates_outbound_payment(self):
        self._confirm_order_paid_by_gift_card()
        self.order._action_cancel()
        refund_payment = (
            self
            .env["account.payment"]
            .sudo()
            .search([
                ("payment_transaction_id.operation", "=", "refund"),
                ("loyalty_card_id", "=", self.gift_card.id),
            ])
        )
        self.assertEqual(refund_payment.mapped("payment_type"), ["outbound"])

    def test_order_cancelled_again_does_not_credit_gift_card_twice(self):
        self._confirm_order_paid_by_gift_card()
        self.order._action_cancel()
        self.order.action_draft()
        self.order._action_cancel()
        self.assertEqual(self.gift_card.points, 100)

    def test_invoiced_order_cancellation_keeps_gift_card_debited(self):
        # The card payment settles the posted invoice, which must be reversed before a refund
        self._confirm_order_paid_by_gift_card()
        self.order.sudo()._create_invoices().action_post()
        self.order._action_cancel()
        self.assertEqual(self.gift_card.points, 0)

    def test_cart_reduction_reduces_gift_card_hold(self):
        self.gift_card.points = 1000
        self.order.order_line.product_uom_qty = 2
        self.order._pay_with_gift_card(self.gift_card)
        self.order.order_line.product_uom_qty = 1
        self.order._sync_gift_card_payments()
        self.assertEqual(self.order._get_gift_card_holds().amount, 115)

    def test_abandoned_gift_card_hold_is_released(self):
        tx = self.order._pay_with_gift_card(self.gift_card)
        tx.with_context(payment_safe_write=True).last_state_change = (
            fields.Datetime.now() - timedelta(days=2)
        )
        self.env(su=True)["payment.transaction"]._cron_void_abandoned_gift_card_holds()
        self.assertEqual(tx.state, "cancel")

    def test_gift_card_payment_skips_payment_mail(self):
        self.gift_card.points = 50
        with patch.object(
            self.registry["sale.order"], "_send_order_notification_mail"
        ) as send_mail_mock:
            self.order._pay_with_gift_card(self.gift_card)
        send_mail_mock.assert_not_called()

    def _apply_code_with_wizard(self, code):
        self.env["sale.loyalty.coupon.wizard"].create({
            "order_id": self.order.id,
            "coupon_code": code,
        }).action_apply()

    def test_coupon_wizard_debits_gift_card(self):
        self._apply_code_with_wizard(self.gift_card.code)
        self.assertEqual(self.gift_card.points, 0)

    def test_coupon_wizard_does_not_hold_gift_card_amount(self):
        # The hourly cron would release the hold of a quotation that stays a draft for a day
        self._apply_code_with_wizard(self.gift_card.code)
        self.assertFalse(self.order._get_gift_card_holds())

    def test_coupon_wizard_debits_at_most_the_unpaid_amount(self):
        self.gift_card.points = 1000
        self._apply_code_with_wizard(self.gift_card.code)
        self.assertEqual(self.gift_card.points, 885)

    def test_coupon_wizard_partial_debit_keeps_quotation_draft(self):
        self._apply_code_with_wizard(self.gift_card.code)
        self.assertEqual(self.order.state, "draft")

    def test_coupon_wizard_debit_completing_amount_confirms_quotation(self):
        self.gift_card.points = 1000
        self._apply_code_with_wizard(self.gift_card.code)
        self.assertEqual(self.order.state, "sale")

    def test_coupon_wizard_refuses_gift_card_already_used_on_order(self):
        self.gift_card.points = 50
        self._apply_code_with_wizard(self.gift_card.code)
        self.gift_card.points = 100
        with self.assertRaisesRegex(UserError, "already applied"):
            self._apply_code_with_wizard(self.gift_card.code)

    def test_coupon_wizard_does_not_add_gift_card_reward_line(self):
        self._apply_code_with_wizard(self.gift_card.code)
        self.assertFalse(self.order.order_line.filtered("is_reward_line"))

    def test_coupon_wizard_debits_gift_card_of_confirmed_order(self):
        self.order.action_confirm()
        self._apply_code_with_wizard(self.gift_card.code)
        self.assertEqual(self.gift_card.points, 0)

    def test_coupon_wizard_does_not_debit_gift_card_for_gift_card_purchase(self):
        self.gift_card.points = 1000
        self._add_gift_card_product()
        self._apply_code_with_wizard(self.gift_card.code)
        self.assertEqual(self.gift_card.points, 885)

    def _add_gift_card_product(self):
        """Add the product that buys a gift card of the program, for 50 without tax."""
        self.order.order_line = [Command.create({"product_id": self.product_gift_card.id})]

    def test_gift_card_hold_excludes_gift_card_purchase(self):
        self.gift_card.points = 1000
        self._add_gift_card_product()
        tx = self.order._pay_with_gift_card(self.gift_card)
        self.assertEqual(tx.amount, 115)

    def test_other_gift_card_of_program_cannot_pay_gift_card_purchase(self):
        self.gift_card.points = 1000
        self._add_gift_card_product()
        self.order._pay_with_gift_card(self.gift_card)
        other_gift_card = self.gift_card.sudo().copy({"code": "OTHER-GIFT", "points": 100})
        with self.assertRaisesRegex(UserError, "own top-up"):
            self.order._pay_with_gift_card(other_gift_card)

    def test_gift_card_code_is_not_applied_as_reward(self):
        status = self.order._try_apply_code(self.gift_card.code)
        self.assertIn("error", status)


@tagged("-at_install", "post_install")
class TestEwalletPayment(TestSaleCouponCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.provider = publish_loyalty_provider(cls.env, "ewallet", cls.env.company)
        cls.ewallet = cls.env["loyalty.card"].create({
            "program_id": cls
            .env["loyalty.program"]
            .create({"name": "eWallet", "program_type": "ewallet"})
            .id,
            "partner_id": cls.partner.id,
            "points": 100,
        })
        cls.order = cls._create_so(  # Total of 115 with the 15% tax
            order_line=[Command.create({"product_id": cls.product_A.id})],
            user_id=cls._test_user.id,  # The tests run as this salesman, who sees only own orders
        )

    def _run_processing(self):
        with self.registry_test_mode():
            self.env(su=True).ref("payment.processing_cron").method_direct_trigger()

    def test_ewallet_holds_at_most_its_balance(self):
        tx = self.order._pay_with_gift_card(self.ewallet)
        self.assertEqual(tx.amount, 100)

    def test_ewallet_hold_uses_ewallet_provider(self):
        tx = self.order._pay_with_gift_card(self.ewallet)
        self.assertEqual(tx.provider_id, self.provider)

    def test_ewallet_hold_counts_as_paid_amount(self):
        self.order._pay_with_gift_card(self.ewallet)
        self.assertEqual(self.order.amount_paid, 100)

    def test_ewallet_hold_does_not_add_reward_line(self):
        # The eWallet pays the order instead of discounting it
        self.order._pay_with_gift_card(self.ewallet)
        self.assertFalse(self.order.order_line.filtered("is_reward_line"))

    def test_hold_does_not_debit_ewallet(self):
        self.order._pay_with_gift_card(self.ewallet)
        self.assertEqual(self.ewallet.points, 100)

    def test_order_confirmation_debits_ewallet(self):
        self.order._pay_with_gift_card(self.ewallet)
        self.order.action_confirm()
        self._run_processing()
        self.assertEqual(self.ewallet.points, 0)

    def test_order_cancellation_releases_ewallet_hold(self):
        tx = self.order._pay_with_gift_card(self.ewallet)
        self.order._action_cancel()
        self.assertEqual(tx.state, "cancel")

    def test_abandoned_ewallet_hold_is_released(self):
        tx = self.order._pay_with_gift_card(self.ewallet)
        tx.with_context(payment_safe_write=True).last_state_change = (
            fields.Datetime.now() - timedelta(days=2)
        )
        self.env(su=True)["payment.transaction"]._cron_void_abandoned_gift_card_holds()
        self.assertEqual(tx.state, "cancel")

    def test_ewallet_is_not_a_claimable_reward(self):
        # The backend "Rewards" button must not discount the order with the eWallet balance
        self.ewallet.program_id.sudo().reward_ids = [  # Program setup is a manager task
            Command.create({
                "discount_mode": "per_point",
                "discount": 1,
                "discount_applicability": "order",
            })
        ]
        self.order._update_programs_and_rewards()
        claimable_rewards = self.order._get_claimable_rewards(forced_coupons=self.ewallet)
        self.assertNotIn(self.ewallet, claimable_rewards)

    def _add_top_up_product(self):
        """Add a product that tops up the eWallet, for 100 without tax."""
        self.ewallet.program_id.sudo().rule_ids = [  # Program setup is a manager task
            Command.create({
                "product_ids": [Command.set(self.product_C.ids)],
                "reward_point_mode": "money",
                "reward_point_amount": 1,
            })
        ]
        self.order.order_line = [Command.create({"product_id": self.product_C.id})]

    def test_ewallet_hold_excludes_its_top_up(self):
        self.ewallet.points = 1000
        self._add_top_up_product()
        tx = self.order._pay_with_gift_card(self.ewallet)
        self.assertEqual(tx.amount, 115)

    def test_ewallet_cannot_pay_order_of_only_its_top_up(self):
        self._add_top_up_product()
        self.order.order_line.filtered(lambda line: line.product_id == self.product_A).unlink()
        with self.assertRaisesRegex(UserError, "own top-up"):
            self.order._pay_with_gift_card(self.ewallet)

    def test_ewallet_cannot_pay_when_provider_is_unpublished(self):
        self.provider.sudo().is_published = False
        with self.assertRaises(UserError):
            self.order._pay_with_gift_card(self.ewallet)

    def _pay_the_rest(self, state):
        """Hold the eWallet balance, then pay the rest of the order with another provider."""
        hold = self.order._pay_with_gift_card(self.ewallet)
        hold.copy({
            "reference": f"{state}-rest",
            "amount": 15,
            "provider_id": self.env.ref("payment.payment_provider_adyen").id,
            "loyalty_card_id": False,
            "state": state,
            "sale_order_ids": [Command.set(self.order.ids)],
        })

    def test_pending_payment_of_the_rest_ends_partial_payment(self):
        # The customer pays the rest by wire transfer: the cart must not come back to the payment
        self._pay_the_rest("pending")
        self.order.action_quotation_sent()  # As the post-processing of the pending payment does
        self.assertFalse(self.order.sudo()._is_partially_paid())  # The shop reads the cart as sudo

    def test_payment_of_the_rest_ends_partial_payment(self):
        # The order is still a draft when the payment is processed; it must not ask for more
        self._pay_the_rest("done")
        self.assertFalse(self.order.sudo()._is_partially_paid())  # The shop reads the cart as sudo


@tagged("-at_install", "post_install")
class TestOrderPaymentFormGiftCard(TestSaleCouponCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.provider = publish_loyalty_provider(cls.env, "gift_card", cls.env.company)
        cls.env["loyalty.generate.wizard"].with_context(active_id=cls.program_gift_card.id).create({
            "coupon_qty": 1,
            "points_granted": 100,
        }).generate_coupons()
        cls.gift_card = cls.program_gift_card.coupon_ids
        cls.order = cls._create_so(  # Total of 115 with the 15% tax
            order_line=[Command.create({"product_id": cls.product_A.id})],
            user_id=cls._test_user.id,  # The tests run as this salesman, who sees only own orders
        )

    def _run_processing(self):
        with self.registry_test_mode():
            self.env(su=True).ref("payment.processing_cron").method_direct_trigger()

    def _pay_from_payment_form(self):
        """Debit the gift card as the "Pay now" button of the order portal does."""
        tx = (
            self
            .env["payment.transaction"]
            .sudo()
            .create({
                "provider_id": self.provider.id,
                "payment_method_id": self.provider.sudo().payment_method_ids[:1].id,
                "reference": f"{self.order.name}-gift-card",
                "amount": self.order.amount_total - self.order.amount_paid,
                "currency_id": self.order.currency_id.id,
                "partner_id": self.order.partner_invoice_id.id,
                "operation": "online_direct",
                "sale_order_ids": [Command.set(self.order.ids)],
            })
        )
        tx._pay_with_loyalty_card(self.gift_card)
        return tx

    def _hold_rest_with_other_gift_card(self):
        """Hold the 15 that the gift card doesn't cover, as the checkout does."""
        other_card = self.gift_card.sudo().copy({"code": "OTHER-GIFT", "points": 15})
        self.order._pay_with_gift_card(other_card)
        return other_card

    def test_gift_card_provider_is_shown_in_order_payment_form(self):
        providers = (
            self
            .env["payment.provider"]
            .sudo()
            ._find_available_providers(
                self.order.company_id.id,
                self.order.partner_id.id,
                self.order.amount_total,
                currency_id=self.order.currency_id.id,
                sale_order_id=self.order.id,
            )
        )
        self.assertIn(self.provider, providers)

    def test_order_transaction_can_debit_gift_card(self):
        tx = self.env["payment.transaction"].new({"sale_order_ids": self.order.ids})
        self.assertTrue(tx._can_pay_with_loyalty_card())

    def test_payment_form_debits_gift_card(self):
        self._pay_from_payment_form()
        self.assertEqual(self.gift_card.points, 0)

    def test_payment_form_debits_at_most_the_gift_card_balance(self):
        tx = self._pay_from_payment_form()
        self.assertEqual(tx.amount, 100)

    def test_payment_form_partially_pays_order(self):
        self._pay_from_payment_form()
        self.assertEqual(self.order.amount_paid, 100)

    def test_partial_gift_card_payment_keeps_quotation_draft(self):
        self._pay_from_payment_form()
        self.assertEqual(self.order.state, "draft")

    def test_gift_card_covering_quotation_confirms_it(self):
        self.gift_card.points = 1000
        self._pay_from_payment_form()
        self.assertEqual(self.order.state, "sale")

    def test_payment_form_completing_held_amount_confirms_quotation(self):
        self._hold_rest_with_other_gift_card()
        self._pay_from_payment_form()
        self.assertEqual(self.order.state, "sale")

    def test_payment_form_does_not_debit_gift_card_for_gift_card_purchase(self):
        self.gift_card.points = 1000
        self.order.order_line = [Command.create({"product_id": self.product_gift_card.id})]
        tx = self._pay_from_payment_form()
        self.assertEqual(tx.amount, 115)

    def test_confirmation_by_payment_form_captures_held_amount(self):
        other_card = self._hold_rest_with_other_gift_card()
        self._pay_from_payment_form()
        self._run_processing()
        self.assertEqual(other_card.points, 0)
