# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import api, fields, models

from odoo.addons.l10n_kr_edi_barobill.models.account_move import (
    L10N_KR_EDI_ACTIVE_STATES,
    L10N_KR_EDI_AMENDMENT_CODES,
    L10N_KR_EDI_ORIGINAL_DATE_AMENDMENT_CODES,
    L10N_KR_EDI_REPLACEMENT_AMENDMENT_CODES,
)


class AccountMoveReversal(models.TransientModel):
    _inherit = 'account.move.reversal'

    date = fields.Date(default=None, compute='_compute_date', store=True, readonly=False)
    l10n_kr_edi_amendment_code = fields.Selection(selection=L10N_KR_EDI_AMENDMENT_CODES, string="Tax Invoice Amendment Reason")
    l10n_kr_edi_is_amendment = fields.Boolean(compute='_compute_l10n_kr_edi_is_amendment')
    l10n_kr_edi_is_mixed = fields.Boolean(compute='_compute_l10n_kr_edi_is_amendment')
    l10n_kr_edi_is_replacement = fields.Boolean(compute='_compute_l10n_kr_edi_is_replacement')

    @api.depends('move_ids')
    def _compute_l10n_kr_edi_is_amendment(self):
        for wizard in self:
            moves = wizard.move_ids._origin
            amendable_moves = moves.filtered(
                lambda move: move.move_type == 'out_invoice'
                and move._l10n_kr_edi_get_document_type() in ('tax_invoice', 'tax_exempt_invoice')
                and move.l10n_kr_edi_status in L10N_KR_EDI_ACTIVE_STATES
            )
            wizard.l10n_kr_edi_is_amendment = amendable_moves == moves
            wizard.l10n_kr_edi_is_mixed = bool(amendable_moves) and amendable_moves != moves

    @api.depends('l10n_kr_edi_is_amendment', 'l10n_kr_edi_amendment_code')
    def _compute_l10n_kr_edi_is_replacement(self):
        for wizard in self:
            wizard.l10n_kr_edi_is_replacement = wizard.l10n_kr_edi_is_amendment and wizard.l10n_kr_edi_amendment_code in L10N_KR_EDI_REPLACEMENT_AMENDMENT_CODES

    @api.depends('move_ids', 'l10n_kr_edi_is_amendment', 'l10n_kr_edi_amendment_code')
    def _compute_date(self):
        """ Use the original invoice date for amendments that keep it, and today otherwise. """
        for wizard in self:
            invoice_dates = set(wizard.move_ids._origin.mapped('invoice_date'))
            if (
                wizard.l10n_kr_edi_is_amendment
                and wizard.l10n_kr_edi_amendment_code in L10N_KR_EDI_ORIGINAL_DATE_AMENDMENT_CODES
                and len(invoice_dates) == 1
            ):
                wizard.date = invoice_dates.pop()
            else:
                wizard.date = fields.Date.context_today(wizard)

    def _prepare_default_reversal(self, move):
        # EXTENDS 'account'
        values = super()._prepare_default_reversal(move)
        if self.l10n_kr_edi_is_amendment:
            values['l10n_kr_edi_amendment_code'] = self.l10n_kr_edi_amendment_code
        return values

    def _modify_default_reverse_values(self, origin_move):
        # EXTENDS 'account'
        """ Link a replacement invoice to the credit note that cancels its original invoice.

        The new invoice keeps the original invoice date and amendment reason, and is issued together with that credit
        note.
        """
        values = super()._modify_default_reverse_values(origin_move)
        if self.l10n_kr_edi_is_replacement:
            reversal_move = self.env['account.move'].search([('reversed_entry_id', '=', origin_move.id)], order='id desc', limit=1)
            values.update({
                'l10n_kr_edi_reversal_move_id': reversal_move.id,
                'l10n_kr_edi_amendment_code': reversal_move.l10n_kr_edi_amendment_code,
                'invoice_date': origin_move.invoice_date,
                'date': origin_move.invoice_date,
            })
        return values
