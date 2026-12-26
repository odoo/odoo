# Part of Odoo. See LICENSE file for full copyright and licensing details.
from datetime import datetime
from zoneinfo import ZoneInfo

from dateutil.relativedelta import relativedelta

from odoo import api, fields, models
from odoo.exceptions import UserError

L10N_KR_EDI_AMENDMENT_CODES = [
    ('1', "Error in details"),
    ('2', "Change in supply value"),
    ('3', "Returned goods"),
    ('4', "Contract cancelled"),
    ('5', "Local L/C opened afterwards"),
    ('6', "Duplicate issuance"),
]
L10N_KR_EDI_REPLACEMENT_AMENDMENT_CODES = ('1', '5')
L10N_KR_EDI_ORIGINAL_DATE_AMENDMENT_CODES = ('1', '5', '6')
L10N_KR_EDI_FULL_CANCELLATION_AMENDMENT_CODES = ('1', '4', '6')
L10N_KR_EDI_ACTIVE_STATES = ('issued', 'sent', 'success')


class AccountMove(models.Model):
    _inherit = 'account.move'

    l10n_kr_edi_document_ids = fields.One2many(comodel_name='l10n_kr_edi.document', inverse_name='move_id', string="Barobill Documents")
    l10n_kr_edi_status = fields.Selection(
        selection=[
            ('issued', "Issued"),
            ('sent', "Sent to NTS"),
            ('success', "NTS Success"),
            ('error', "NTS Error"),
            ('canceled', "Cancelled"),
        ],
        string="e-Issuance Status",
        help="- Issued: issued on Barobill but not sent to the NTS yet. It can still be cancelled.\n"
             "- Sent to NTS: waiting to be sent or being sent to the NTS. The NTS can still reject it.\n"
             "- NTS Success: accepted by the NTS.\n"
             "- NTS Error: rejected by the NTS. The reason is logged in the chatter. Reset the invoice to draft to fix it and issue it again.\n"
             "- Cancelled: cancelled on Barobill before it reached the NTS.",
        compute='_compute_l10n_kr_edi_status',
        store=True,
        init_storage=lambda model: None,
        tracking=True,
    )
    l10n_kr_edi_nts_send_date = fields.Datetime(
        string="NTS Submission Date",
        compute='_compute_l10n_kr_edi_status',
        store=True,
        init_storage=lambda model: None,
        help="Date and time Barobill sent this document to the National Tax Service.",
    )
    l10n_kr_edi_origin_move_id = fields.Many2one(
        comodel_name='account.move',
        string="Original e-Invoice",
        compute='_compute_l10n_kr_edi_origin_move_id',
    )
    l10n_kr_edi_reversal_move_id = fields.Many2one(
        comodel_name='account.move',
        string="Cancelling Credit Note",
        copy=False,
        readonly=True,
        help="Credit note that cancels the original invoice this invoice replaces.",
    )
    l10n_kr_edi_amendment_code = fields.Selection(
        selection=L10N_KR_EDI_AMENDMENT_CODES,
        string="Tax Invoice Amendment Reason",
        copy=False,
        help="Reason for issuing an amended e-Tax Invoice against the original one.",
    )

    @api.depends('l10n_kr_edi_document_ids.status', 'l10n_kr_edi_document_ids.nts_send_date')
    def _compute_l10n_kr_edi_status(self):
        for move in self:
            document = move._l10n_kr_edi_get_document() or move.l10n_kr_edi_document_ids.filtered('status').sorted()[:1]
            move.l10n_kr_edi_status = document.status
            move.l10n_kr_edi_nts_send_date = document.nts_send_date

    @api.depends('reversed_entry_id', 'debit_origin_id', 'l10n_kr_edi_reversal_move_id.reversed_entry_id')
    def _compute_l10n_kr_edi_origin_move_id(self):
        for move in self:
            move.l10n_kr_edi_origin_move_id = move.reversed_entry_id or move.debit_origin_id or move.l10n_kr_edi_reversal_move_id.reversed_entry_id

    @api.depends('l10n_kr_edi_status')
    def _compute_need_cancel_request(self):
        # EXTENDS 'account'
        super()._compute_need_cancel_request()

    def _need_cancel_request(self):
        # EXTENDS 'account'
        return super()._need_cancel_request() or self.l10n_kr_edi_status in L10N_KR_EDI_ACTIVE_STATES

    def action_l10n_kr_edi_refresh_status(self):
        documents = self.env['l10n_kr_edi.document'].union(move._l10n_kr_edi_get_document() for move in self)
        documents.filtered(lambda document: document.status in ('issued', 'sent')).action_refresh_status()

    def button_request_cancel(self):
        # EXTENDS 'account'
        document = self._l10n_kr_edi_get_document()
        if not document:
            return super().button_request_cancel()
        # The Barobill endpoint does not have endpoint for canceling cash receipts before NTS submission. They need to
        # be cancelled via credit note regardless of the EDI state.
        if document.document_type == 'cash_receipt':
            raise UserError(self.env._("A cash receipt cannot be cancelled directly. Issue a credit note to cancel it instead."))
        return document.action_cancel()

    def action_l10n_kr_edi_print(self, print_type):
        print_document_types = ('cash_receipt',) if print_type == 'cash_receipt' else ('tax_invoice', 'tax_exempt_invoice')
        other_moves = self.filtered(
            lambda move: move.country_code != 'KR'
            or move.move_type not in ('out_invoice', 'out_refund')
            or move._l10n_kr_edi_get_document_type() not in print_document_types
        )
        if other_moves:
            document_types = dict(self.env['l10n_kr_edi.document']._fields['document_type']._description_selection(self.env))
            document_type = document_types.get(print_type, print_type)
            if len(self) == 1:
                raise UserError(self.env._(
                    "This invoice cannot be printed as %(document_type)s.",
                    document_type=document_type,
                ))
            raise UserError(self.env._(
                "The selection includes invoices that are not %(document_type)s: %(moves)s",
                document_type=document_type,
                moves=", ".join(other_moves.mapped('display_name')),
            ))
        unreported_moves = self.filtered(lambda move: not move._l10n_kr_edi_get_document())
        if unreported_moves:
            if len(self) == 1:
                raise UserError(self.env._("This invoice is not reported to Barobill yet. Report it first."))
            raise UserError(self.env._(
                "The selection includes invoices that are not reported to Barobill yet. Report them first: %(moves)s",
                moves=", ".join(unreported_moves.mapped('display_name')),
            ))
        return self.env['l10n_kr_edi.document'].union(move._l10n_kr_edi_get_document() for move in self).action_print()

    def _l10n_kr_edi_get_document(self):
        self.ensure_one()
        return self.l10n_kr_edi_document_ids.filtered(lambda document: document.status in L10N_KR_EDI_ACTIVE_STATES)[:1]

    def _l10n_kr_edi_get_document_type(self):
        self.ensure_one()
        e_invoice_issuance_types = ('tax_invoice', 'tax_exempt_invoice', 'cash_receipt')
        if self.l10n_kr_issuance_type in e_invoice_issuance_types:
            return self.l10n_kr_issuance_type
        if not self.l10n_kr_issuance_type:
            return 'tax_invoice'
        return False

    def _l10n_kr_edi_is_late_issuance(self):
        """ Return whether the e-Tax Invoice is issued after the 10th of the month following the invoice date.

        The deadline is checked in Korean time. Amendments that keep the original invoice date (error in details,
        local L/C opened afterwards and duplicate issuance) are never late, since their date is set by the original
        invoice.
        """
        self.ensure_one()
        if self.l10n_kr_edi_origin_move_id and self.l10n_kr_edi_amendment_code in L10N_KR_EDI_ORIGINAL_DATE_AMENDMENT_CODES:
            return False
        return bool(self.invoice_date) and self.invoice_date + relativedelta(months=1, day=10) < datetime.now(ZoneInfo('Asia/Seoul')).date()

    def _l10n_kr_edi_is_fully_paid(self):
        """ Return whether the invoice is fully paid, including by payments that have no journal entry.

        A payment registered on a journal without an outstanding account has no journal entry, so it is never
        reconciled and the invoice's residual amount stays unchanged. The standard payment state then marks the
        invoice as paid or in payment as soon as one such payment exists, even if it covers only part of the
        amount. Those payments are therefore added up and compared with the residual amount.
        """
        self.ensure_one()
        if self.payment_state not in ('paid', 'in_payment'):
            return False
        unreconciled_payments = self.matched_payment_ids.filtered(lambda payment: not payment.move_id and payment.state == 'paid')
        paid_amount = sum(
            payment.currency_id._convert(payment.amount, self.currency_id, self.company_id, payment.date)
            for payment in unreconciled_payments
        )
        return self.currency_id.compare_amounts(paid_amount, self.amount_residual) >= 0

    def _l10n_kr_edi_get_amendment_issuance_error(self):
        """ Return why this credit note, debit note or replacement invoice cannot be issued, or False.

        An amendment can only be issued when its original invoice was issued through Barobill with the same proof of
        issuance. A credit note needs an amendment reason, unless it cancels a cash receipt, and a replacement credit
        note is issued together with its new invoice rather than on its own.
        """
        self.ensure_one()
        origin = self.l10n_kr_edi_origin_move_id
        document_type = self._l10n_kr_edi_get_document_type()
        if self.l10n_kr_edi_reversal_move_id and self.l10n_kr_edi_reversal_move_id.state != 'posted':
            return self.env._("The credit note %(move)s that cancels the original invoice must be confirmed first.", move=self.l10n_kr_edi_reversal_move_id.display_name)
        if not document_type:
            return False
        if not origin:
            if self.move_type == 'out_refund':
                return self.env._("A credit note can only be issued through Barobill when it is linked to its original invoice.")
            return False
        if origin.l10n_kr_edi_status not in L10N_KR_EDI_ACTIVE_STATES:
            return self.env._("The original invoice %(move)s must be issued through Barobill first.", move=origin.name)
        if origin._l10n_kr_edi_get_document_type() != document_type:
            return self.env._("The proof of issuance must be the same as on the original invoice %(move)s.", move=origin.name)
        if self.move_type == 'out_refund' and document_type != 'cash_receipt' and not self.l10n_kr_edi_amendment_code:
            return self.env._("This credit note has no amendment reason, so it cannot be issued as an amended e-Tax Invoice. Cancel it and reverse the original invoice again with an amendment reason.")
        if document_type == 'cash_receipt' and self.debit_origin_id:
            return self.env._("A debit note cannot be issued as a cash receipt. Create a new invoice for the additional amount instead.")
        if self.move_type == 'out_refund' and self.l10n_kr_edi_amendment_code in L10N_KR_EDI_REPLACEMENT_AMENDMENT_CODES:
            return self.env._("This credit note is issued together with its new invoice. Send the new invoice instead.")
        return False
