# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import timedelta
from urllib.parse import urlencode

from odoo import api, fields, models
from odoo.exceptions import ValidationError

from odoo.addons.payment import utils as payment_utils
from odoo.addons.payment.logging import get_payment_logger
from odoo.addons.payment_custom import const

_logger = get_payment_logger(__name__)


class PaymentTransaction(models.Model):
    _inherit = 'payment.transaction'

    def _l10n_id_is_qris(self):
        self.ensure_one()
        return self.provider_id.custom_mode == 'wire_transfer' and self.payment_method_code == 'qris'

    def _l10n_id_get_paid_qr_codes(self):
        """ Return the paid QR codes, except those of another amount as they are not registered. """
        self.ensure_one()
        return self.env['l10n_id.qris.transaction'].sudo().search([
            ('model', '=', self._name), ('model_id', '=', str(self.id)), ('paid', '=', True),
            ('qris_amount', '=', int(self.amount)),  # QRIS only supports whole rupiahs
        ])

    def _l10n_id_has_document_to_pay(self):
        """ Tell whether the amount is still due on the invoices or orders, if there are any. """
        self.ensure_one()
        tx_sudo = self.sudo()
        invoices = tx_sudo.invoice_ids
        orders = tx_sudo['sale_order_ids'] if 'sale_order_ids' in self._fields else []  # Requires `sale`
        if not invoices and not orders:
            return True

        amount_due = 0
        for order in orders:
            if self._l10n_id_is_subscription_renewal(order):
                amount_due += self.amount
            elif order.state != 'cancel' and not order._is_paid():
                amount_due += order.amount_unpaid  # Without the part to pay through the invoices
                invoices |= order.invoice_ids.filtered(lambda move: move.move_type == 'out_invoice')
        amount_due += sum(invoices.filtered(
            lambda move: move.state != 'cancel' and move.payment_state in ('not_paid', 'partial'),
        ).mapped('amount_residual'))
        return self.currency_id.compare_amounts(amount_due, self.amount) >= 0

    def _l10n_id_is_subscription_renewal(self, order):
        """ Tell whether the transaction pays the next period of a subscription, not invoiced yet.

        The amounts of the order only cover the periods already invoiced. The next one is not due
        anymore once a more recent transaction paid it.
        """
        return (
            'is_subscription' in order._fields  # Requires `sale_subscription`
            and order.is_subscription
            and order.state == 'sale'
            and not self.sudo().invoice_ids
            and not order.transaction_ids.filtered(lambda tx: tx.id > self.id and tx.state in ('authorized', 'done'))
        )

    def _l10n_id_is_awaiting_qris_payment(self):
        """ Tell whether the customer still has to pay with QRIS. """
        self.ensure_one()
        return (
            self._l10n_id_is_qris()
            and self.state == 'pending'
            and self.provider_id.sudo()._l10n_id_supports_qris()
            and self._l10n_id_has_document_to_pay()
            and not self._l10n_id_get_paid_qr_codes()  # The payment might still have to be processed
        )

    def _l10n_id_is_registering_qris_payment(self):
        """ Tell whether a QRIS payment was received, but is not registered on the documents yet. """
        self.ensure_one()
        return (
            self._l10n_id_is_qris()
            and (self.state == 'pending' or not self.is_post_processed)
            and bool(self._l10n_id_get_paid_qr_codes())
        )

    def _l10n_id_must_refresh_qr_code(self):
        """ Tell whether the QR code shown must not be paid anymore, or is about to expire. """
        self.ensure_one()
        if self._l10n_id_is_registering_qris_payment():
            return False
        if not self._l10n_id_is_awaiting_qris_payment():
            return True
        qr_code = self.env['l10n_id.qris.transaction'].sudo()._get_latest_transaction(self._name, str(self.id))
        # A QR code is valid for 30 minutes and reused for 25 minutes
        return not qr_code or fields.Datetime.now() - qr_code.qris_creation_datetime >= timedelta(minutes=25)

    def _l10n_id_get_qris_access_token(self):
        self.ensure_one()
        return payment_utils.generate_access_token(self.id, env=self.env, scope='l10n_id_qris_status')

    def _get_specific_rendering_values(self, processing_values):
        """ Override of `payment` to land on a page showing the QR code, if the original one does not. """
        if self._l10n_id_is_qris() and self.landing_route == '/my/invoices/':  # Overdue invoices
            access_token = payment_utils.generate_access_token(
                self.partner_id.id, self.amount, self.currency_id.id, env=self.env,
            )
            self.landing_route = f"/payment/confirmation?{urlencode({'tx_id': self.id, 'access_token': access_token})}"
        return super()._get_specific_rendering_values(processing_values)

    def _get_custom_qr_code(self):
        """ Override of `payment_custom` to only show a QRIS QR code to customers paying with QRIS. """
        self.ensure_one()
        if not self.provider_id.sudo()._l10n_id_supports_qris():
            return super()._get_custom_qr_code()
        if not self._l10n_id_is_awaiting_qris_payment():
            return ""

        tx_sudo = self.sudo().with_context(
            is_online_qr=True, qris_model=self._name, qris_model_id=str(self.id),
        )
        try:
            return super(PaymentTransaction, tx_sudo)._get_custom_qr_code()
        except (ValidationError, AttributeError, TypeError, ValueError):  # Refused, or malformed response
            _logger.warning("Could not generate the QRIS QR code of transaction %s.", self.reference, exc_info=True)
            return ""

    def _get_sent_message(self):
        """ Override of `payment` to name QRIS instead of the provider. """
        if self._l10n_id_is_qris():
            return self.env._("The customer has selected QRIS to make the payment.")
        return super()._get_sent_message()

    def _requires_payment_instructions(self):
        """ Override of `payment` to show the status message once paid with QRIS. """
        self.ensure_one()
        if self._l10n_id_is_qris():
            return self.state == 'pending'
        return super()._requires_payment_instructions()

    def _l10n_id_confirm_qris_payment(self, qr_code, data):
        """ Confirm the transaction, or report the payment if it does not match the transaction.

        :param l10n_id.qris.transaction qr_code: the QR code that has been paid
        :param dict data: the payment details sent by QRIS
        """
        self.ensure_one()
        if (
            self.state in ('done', 'cancel')
            or self._l10n_id_get_paid_qr_codes() - qr_code
            or qr_code.qris_amount != int(self.amount)
        ):
            _logger.warning("Unexpected QRIS payment received for transaction %s.", self.reference)
            self._log_message_on_linked_documents(self.env._(
                "A QRIS payment of %(amount)s was received for transaction %(ref)s, but it was not"
                " registered: the transaction is already processed, or its amount is different."
                " Please check it manually.",
                amount=self.currency_id.format(qr_code.qris_amount),
                ref=self.reference,
            ))
            return

        payer, app = data.get('qris_payment_customername'), data.get('qris_payment_methodby')
        if payer and app:
            message = self.env._(
                "Transaction %(ref)s was paid by %(payer)s using QRIS through %(app)s.",
                ref=self.reference, payer=payer, app=app,
            )
        else:
            message = self.env._("Transaction %s was paid using QRIS.", self.reference)
        self._log_message_on_linked_documents(message)
        if not self._l10n_id_has_document_to_pay():
            self._log_message_on_linked_documents(self.env._(
                "The QRIS payment of transaction %s exceeds the amount still due on its documents."
                " Please check whether it must be refunded.",
                self.reference,
            ))
        self._record({
            'reference': self.reference,
            'qris_invoice_id': qr_code.qris_invoice_id,
            const.CUSTOM_STATE_DONE_KEY: True,
        })

    def _apply_updates(self, payment_data):
        """ Override of `payment` to save the QRIS invoice id as the provider reference. """
        if self._l10n_id_is_qris() and (qris_invoice_id := payment_data.get('qris_invoice_id')):
            self.provider_reference = qris_invoice_id
        return super()._apply_updates(payment_data)

    @api.model
    def _l10n_id_cron_update_qris_status(self):
        """ Check the recent QR codes, in case the webhook did not notify us of their payment. """
        # QRIS blocks the API keys checking too often: with 2 hours, each QR code is checked twice.
        now = fields.Datetime.now()
        qr_codes = self.env['l10n_id.qris.transaction'].search([
            ('model', '=', self._name),
            ('paid', '=', False),
            ('qris_creation_datetime', '>=', now - timedelta(hours=2)),
            # Skip the QR codes already checked, if the cron resumes after running out of time
            '|', ('last_status_check', '=', False), ('last_status_check', '<', now - timedelta(minutes=30)),
        ], order='qris_creation_datetime, id')
        IrCron = self.env['ir.cron']
        IrCron._commit_progress(remaining=len(qr_codes))
        for qr_code in qr_codes:
            qr_code.last_status_check = fields.Datetime.now()
            IrCron._commit_progress()  # Do not lock the QR code during the request
            try:
                qr_code._l10n_id_fetch_payment()
            except Exception:  # noqa: BLE001
                IrCron._rollback_progress()
                _logger.warning("Could not fetch the status of the QRIS transaction %s.", qr_code.id, exc_info=True)
            if not IrCron._commit_progress(processed=1):
                break
