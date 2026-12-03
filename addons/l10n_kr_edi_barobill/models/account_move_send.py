# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import api, models

from .l10n_kr_edi_document import L10N_KR_EDI_CASH_RECEIPT_SELF_ISSUANCE_NUMBER


class AccountMoveSend(models.AbstractModel):
    _inherit = 'account.move.send'

    @api.model
    def _is_kr_edi_sendable(self, move):
        company = move.company_id.sudo()
        return (
            move.state == 'posted'
            and move.l10n_kr_edi_state in (False, 'error', 'canceled')
            and company.l10n_kr_edi_barobill_id
            and company.l10n_kr_edi_certificate_key
        )

    @api.model
    def _is_kr_edi_tax_invoice_applicable(self, move):
        return self._is_kr_edi_sendable(move) and move._l10n_kr_edi_get_document_type() == 'tax_invoice'

    @api.model
    def _is_kr_edi_tax_exempt_invoice_applicable(self, move):
        return self._is_kr_edi_sendable(move) and move._l10n_kr_edi_get_document_type() == 'tax_exempt_invoice'

    @api.model
    def _is_kr_edi_cash_receipt_applicable(self, move):
        return self._is_kr_edi_sendable(move) and move._l10n_kr_edi_get_document_type() == 'cash_receipt'

    def _get_all_extra_edis(self):
        # EXTENDS 'account'
        res = super()._get_all_extra_edis()
        res.update({
            'kr_edi_tax_invoice': {
                'label': self.env._("Issue tax invoice"),
                'is_applicable': self._is_kr_edi_tax_invoice_applicable,
            },
            'kr_edi_tax_exempt_invoice': {
                'label': self.env._("Issue tax-exempt invoice"),
                'is_applicable': self._is_kr_edi_tax_exempt_invoice_applicable,
            },
            'kr_edi_cash_receipt': {
                'label': self.env._("Issue cash receipt"),
                'is_applicable': self._is_kr_edi_cash_receipt_applicable,
            },
        })
        return res

    @api.model
    def _get_selected_kr_edi(self, move_data):
        for edi in move_data['extra_edis']:
            if edi in ('kr_edi_tax_invoice', 'kr_edi_tax_exempt_invoice', 'kr_edi_cash_receipt'):
                return edi
        return False

    def _get_alerts(self, moves, moves_data):
        # EXTENDS 'account'
        alerts = super()._get_alerts(moves, moves_data)
        unsendable_moves = self_issued_moves = late_moves = no_email_moves = self.env['account.move']
        for move in moves:
            selected_kr_edi = self._get_selected_kr_edi(moves_data[move])
            if not selected_kr_edi:
                continue
            if move._l10n_kr_edi_get_amendment_issuance_error():
                unsendable_moves |= move
            if selected_kr_edi == 'kr_edi_cash_receipt':
                if self.env['l10n_kr_edi.document']._get_cash_receipt_identity(move)[1] == L10N_KR_EDI_CASH_RECEIPT_SELF_ISSUANCE_NUMBER:
                    self_issued_moves |= move
                if not move.partner_id.email:
                    no_email_moves |= move
            else:
                if move._l10n_kr_edi_is_late_issuance():
                    late_moves |= move
                if not (move.partner_id.email or move.commercial_partner_id.email):
                    no_email_moves |= move
        if len(moves) == 1 and unsendable_moves:
            alerts['l10n_kr_edi_unsendable_moves'] = {
                'level': 'danger',
                'message': unsendable_moves._l10n_kr_edi_get_amendment_issuance_error(),
            }
        elif unsendable_moves:
            alerts['l10n_kr_edi_unsendable_moves'] = {
                'level': 'warning',
                'message': self.env._("Some documents cannot be issued through Barobill."),
                'action_text': self.env._("View Documents"),
                'action': unsendable_moves._get_records_action(name=self.env._("Check Documents")),
            }
        if self_issued_moves:
            alerts['l10n_kr_edi_self_issued_cash_receipts'] = {
                'level': 'warning',
                'message': self.env._(
                    "The customer has neither a business registration number nor a phone number, "
                    "so the cash receipt will be self-issued with the number 010-000-1234."
                ),
            }
            if len(moves) > 1:
                alerts['l10n_kr_edi_self_issued_cash_receipts'].update({
                    'action_text': self.env._("View Documents"),
                    'action': self_issued_moves._get_records_action(name=self.env._("Check Documents")),
                })
        if late_moves:
            alerts['l10n_kr_edi_late_issuance'] = {
                'level': 'warning',
                'message': self.env._(
                    "The 10th of the month after the invoice date has passed. "
                    "A late issuance incurs additional tax for both the supplier and the customer, so check it before issuing."
                ),
            }
            if len(moves) > 1:
                alerts['l10n_kr_edi_late_issuance'].update({
                    'action_text': self.env._("View Documents"),
                    'action': late_moves._get_records_action(name=self.env._("Check Documents")),
                })
        if no_email_moves:
            alerts['l10n_kr_edi_missing_email'] = {
                'level': 'warning',
                'message': self.env._("The customer has no email address, so Barobill will not be able to email them the official document."),
            }
            if len(moves) > 1:
                alerts['l10n_kr_edi_missing_email'].update({
                    'action_text': self.env._("View Partners"),
                    'action': no_email_moves.partner_id._get_records_action(name=self.env._("Check Partners")),
                })
        return alerts

    @api.model
    def _call_web_service_before_invoice_pdf_render(self, invoices_data):
        # EXTENDS 'account'
        super()._call_web_service_before_invoice_pdf_render(invoices_data)
        for invoice, invoice_data in invoices_data.items():
            selected_kr_edi = self._get_selected_kr_edi(invoice_data)
            if not selected_kr_edi:
                continue
            if error := invoice._l10n_kr_edi_get_amendment_issuance_error():
                errors = [error]
            elif selected_kr_edi == 'kr_edi_cash_receipt':
                errors = self.env['l10n_kr_edi.document']._issue_cash_receipt(invoice)
            else:
                errors = self.env['l10n_kr_edi.document']._issue_tax_invoice(invoice)
            if errors:
                invoice_data['error'] = {
                    'error_title': self.env._("Error when sending the document to Barobill."),
                    'errors': errors,
                }
            if self._can_commit():
                self.env.cr.commit()
