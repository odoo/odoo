# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, fields, models
from odoo.exceptions import ValidationError

from odoo.addons.payment_loyalty import const


class PaymentTransaction(models.Model):
    _inherit = "payment.transaction"

    loyalty_card_id = fields.Many2one(
        string="Gift Card", comodel_name="loyalty.card", readonly=True, index="btree_not_null"
    )

    # === BUSINESS METHODS === #

    @api.model
    def _hold_gift_card_amount(self, card, amount, provider, partner, **custom_create_values):
        """Create a transaction that holds an amount of the gift card balance.

        The amount is debited from the card when the transaction is captured.

        :param loyalty.card card: The gift card to hold the amount on.
        :param float amount: The amount to hold, in the currency of the card.
        :param payment.provider provider: The gift card provider.
        :param res.partner partner: The partner making the payment.
        :param dict custom_create_values: Additional create values, e.g., the linked documents.
        :return: The authorized transaction.
        :rtype: payment.transaction
        """
        tx = self.create({
            "provider_id": provider.id,
            "payment_method_id": provider.payment_method_ids[:1].id,
            "reference": self._compute_reference(provider.code, **custom_create_values),
            "amount": amount,
            "currency_id": card.currency_id.id,
            "partner_id": partner.id,
            "operation": "online_direct",
            "loyalty_card_id": card.id,
            **custom_create_values,
        })
        tx._process_gift_card_update("authorized")
        return tx

    def _can_pay_with_loyalty_card(self):
        """Return whether the customer can debit a loyalty card for this transaction.

        Note: self.ensure_one()

        :return: Whether the transaction pays a document that loyalty cards can pay.
        :rtype: bool
        """
        self.ensure_one()
        return bool(self.invoice_ids)

    def _pay_with_loyalty_card(self, card):
        """Debit the loyalty card of the amount that it can pay, up to the transaction amount.

        The transaction amount is reduced to the available balance of the card, if lower. The linked
        documents are then partially paid, and the customer pays the rest with another payment.

        Note: self.ensure_one()

        :param loyalty.card card: The gift card or eWallet to debit.
        :return: None
        :raise ValidationError: If the card can't pay the transaction.
        """
        self.ensure_one()
        if (
            self.state != "draft"
            or self.provider_code not in const.PROVIDER_CODES
            or card.program_id.program_type != self.provider_code
        ):
            raise ValidationError(self.env._("This card can't pay this transaction."))
        if card.currency_id != self.currency_id:
            raise ValidationError(
                self.env._(
                    "The card %(code)s is in %(card_currency)s and can't pay in %(currency)s.",
                    code=card.code,
                    card_currency=card.currency_id.name,
                    currency=self.currency_id.name,
                )
            )

        card._lock_balance()  # Retry on a concurrent debit, not spend the balance twice
        amount = self.currency_id.round(min(self.amount, card._get_available_amount()))
        if self.currency_id.compare_amounts(amount, 0) <= 0:
            raise ValidationError(
                self.env._("The card %(code)s has no balance left.", code=card.code)
            )

        self.with_context(
            payment_safe_write=True  # No API call was made; safe to replay
        ).write({"amount": amount, "loyalty_card_id": card.id})
        self._process_gift_card_update("done")

    def _void_gift_card_holds(self):
        """Release the amounts that the gift card transactions hold.

        :return: None
        """
        for tx in self:
            tx._void()

    def _get_loyalty_card(self):
        """Return the loyalty card that the transaction debits or credits.

        Refunds don't hold the card: their source transaction does.

        Note: self.ensure_one()

        :return: The loyalty card.
        :rtype: loyalty.card
        """
        self.ensure_one()
        return self.loyalty_card_id or self.source_transaction_id.loyalty_card_id

    def _refund_loyalty_card_debits(self):
        """Credit back to the loyalty cards the amounts that the transactions debited.

        Only the amounts that are not refunded yet are credited back.

        :return: The refund transactions.
        :rtype: payment.transaction
        """
        refund_txs = self.env["payment.transaction"]
        debit_txs = self.filtered(
            lambda tx: (
                tx.provider_code in const.PROVIDER_CODES
                and tx.state == "done"
                and tx.operation != "refund"
            )
        )
        for tx in debit_txs:
            refunded_amount = -sum(
                tx.child_transaction_ids.filtered(
                    lambda child: child.operation == "refund" and child.state == "done"
                ).mapped("amount")
            )
            amount_to_refund = tx.amount - refunded_amount
            if tx.currency_id.compare_amounts(amount_to_refund, 0) > 0:
                refund_txs |= tx._refund(amount_to_refund=amount_to_refund)
        return refund_txs

    def _is_capture_in_progress(self):
        """Return whether the capture of the loyalty card transaction waits for the processing cron.

        Note: self.ensure_one()

        :return: Whether the transaction has a capture that is not processed yet.
        :rtype: bool
        """
        self.ensure_one()
        return self.provider_code in const.PROVIDER_CODES and any(
            not data.errored and data.payload.get("state") == "done"
            for data in self.payment_data_ids
        )

    def _capture(self, amount_to_capture=None):
        """Override of `payment` to debit the loyalty card by confirming the hold itself.

        Loyalty providers only support full captures, so no capture child transaction is created:
        the payment is created on the hold, which is linked to the documents it pays, and is thus
        reconciled with their invoices, even if they are created after the capture.

        The capture goes through the processing cron, as it can start during the post-processing of
        another transaction (e.g., when the payment that completes the order confirms it).

        Note: self.ensure_one()

        :param float amount_to_capture: The amount to capture; only the full amount is supported.
        :return: The captured transaction.
        :rtype: payment.transaction
        """
        if self.provider_code not in const.PROVIDER_CODES:
            return super()._capture(amount_to_capture=amount_to_capture)

        self.ensure_one()
        if self._is_capture_in_progress():  # No external provider refuses a second capture
            return self
        self._ensure_provider_is_active()
        self._record({"reference": self.reference, "state": "done"})
        return self

    def _send_void_request(self):
        if self.provider_code not in const.PROVIDER_CODES:
            return super()._send_void_request()
        self._process_gift_card_update("cancel")

    def _send_refund_request(self):
        """Override of `payment` to credit the loyalty card back."""
        if self.provider_code not in const.PROVIDER_CODES:
            return super()._send_refund_request()
        self._process_gift_card_update("done")

    def _process_gift_card_update(self, state):
        """Process the new state of the gift card transaction immediately.

        Note: self.ensure_one()

        :param str state: The new state of the transaction.
        :return: None
        """
        self.with_context(
            payment_safe_write=True  # No API call was made; safe to replay
        )._process({"reference": self.reference, "state": state})
        # Post-process immediately, as the state change skipped the processing cron
        self._try_post_process()

    def _apply_updates(self, payment_data):
        if self.provider_code not in const.PROVIDER_CODES:
            return super()._apply_updates(payment_data)

        state = payment_data["state"]
        if state == "authorized":
            self._set_authorized()
        elif state == "done":
            if not self._set_done():
                return None  # A replayed payload must not change the balance again
            # Refunds have a negative amount, so they credit the card back
            card_sudo = self._get_loyalty_card().sudo()
            card_sudo._adjust_points(
                {card_sudo: -self.amount},
                self.env._("Refund %s", self.reference)
                if self.operation == "refund"
                else self.env._("Payment %s", self.reference),
                order_model=self._name,
                order_id=self.id,
            )
        elif state == "cancel":
            self._set_canceled()

    def _create_payment(self, **extra_create_values):
        """Override of `account_payment` to link the payment to the debited loyalty card.

        The payment gets a journal entry even with accounting installed, as no bank statement line
        will ever match it, and must thus be reconciled with its invoices right away.
        """
        if self.provider_code not in const.PROVIDER_CODES:
            return super()._create_payment(**extra_create_values)
        if card := self._get_loyalty_card():
            extra_create_values.setdefault("loyalty_card_id", card.id)
        return super(
            PaymentTransaction, self.with_context(force_payment_move=True)
        )._create_payment(**extra_create_values)

    def _extract_amount_data(self, payment_data):
        """Override of `payment` to skip the amount validation for gift card flows."""
        if self.provider_code not in const.PROVIDER_CODES:
            return super()._extract_amount_data(payment_data)
        return None
