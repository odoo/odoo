# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import api, models
from odoo.exceptions import UserError


class AccountMoveSend(models.AbstractModel):
    _inherit = 'account.move.send'

    @api.model
    def _is_cn_edi_applicable(self, move):
        return (
            move.country_code == 'CN'
            and move.move_type == 'out_invoice'
            and move.state == 'posted'
            and move.l10n_cn_edi_state not in ('issued', 'sent')
        )

    @api.model
    def _get_default_sending_methods(self, move) -> list:
        # EXTENDS 'account'
        # The e-Fapiao is the invoice in China: only email Odoo's PDF when the customer asks for it.
        partner = move.commercial_partner_id.with_company(move.company_id)
        if self._is_cn_edi_applicable(move) and not partner.invoice_sending_method:
            return []
        return super()._get_default_sending_methods(move)

    def _get_all_extra_edis(self):
        # EXTENDS 'account'
        res = super()._get_all_extra_edis()
        res['cn_edi'] = {
            'label': self.env._("e-Fapiao"),
            'is_applicable': self._is_cn_edi_applicable,
            'help': self.env._("Issue the official Chinese e-Fapiao of the invoice."),
        }
        return res

    def _get_alerts(self, moves, moves_data):
        # EXTENDS 'account'
        alerts = super()._get_alerts(moves, moves_data)
        cn_moves = moves.filtered(lambda move: 'cn_edi' in moves_data[move]['extra_edis'])
        errors = {move: move_errors for move in cn_moves if (move_errors := move._l10n_cn_edi_check_invoice())}
        if len(cn_moves) == 1 and errors:
            alerts['l10n_cn_edi_invalid_invoices'] = {'message': "\n".join(errors[cn_moves])}
        elif errors:
            invalid_moves = cn_moves.filtered(lambda move: move in errors)
            alerts['l10n_cn_edi_invalid_invoices'] = {
                'message': self.env._("These invoices can't be issued as they are: %(invoices)s. Open them to see what to fix.",
                                      invoices=", ".join(invalid_moves.mapped('name'))),
                'action_text': self.env._("View Invoice(s)"),
                'action': invalid_moves._get_records_action(name=self.env._("Check Invoice(s)")),
            }
        return alerts

    @api.model
    def _call_web_service_before_invoice_pdf_render(self, invoices_data):
        # EXTENDS 'account'
        super()._call_web_service_before_invoice_pdf_render(invoices_data)
        invoices = self.env['account.move'].union(*(
            invoice
            for invoice, invoice_data in invoices_data.items()
            if 'cn_edi' in invoice_data.get('extra_edis', set())
        ))
        # A batch is sent by a cron: issue as the user who asked for it.
        for user_id, user_invoices in invoices.grouped(lambda invoice: invoices_data[invoice].get('author_user_id')).items():
            for invoice, error in self._l10n_cn_edi_issue_invoices(user_invoices, self.env['res.users'].browse(user_id)).items():
                invoices_data[invoice]['error'] = {
                    'error_title': self.env._("Error when issuing the e-Fapiao:"),
                    'errors': [error],
                }
        for invoice, invoice_data in invoices_data.items():
            if (
                not invoice_data.get('error')
                and invoice.country_code == 'CN'
                and invoice.move_type == 'out_invoice'
                and invoice.l10n_cn_edi_state == 'sent'
            ):
                # Don't send the invoice without its fapiao: try again once it is issued.
                invoice_data['error'] = {
                    'error_title': self.env._("Error when issuing the e-Fapiao:"),
                    'errors': [self.env._("The fapiao is still being issued by the tax bureau. Wait a few minutes, then try again.")],
                    'retry': True,
                }

    @api.model
    def _l10n_cn_edi_issue_invoices(self, invoices, user=None):
        """
        Issue the e-Fapiao of ``invoices`` as ``user``: submit them all, then follow up on them together.

        Return ``{invoice: error message}`` for those that couldn't be issued.
        """
        errors = {}
        for invoice in invoices:
            if invoice_errors := invoice._l10n_cn_edi_check_invoice():
                errors[invoice] = "\n".join(invoice_errors)
        for company, company_invoices in invoices.filtered(lambda invoice: invoice not in errors).grouped('company_id').items():
            if not company._l10n_cn_edi_is_ready():
                errors.update(dict.fromkeys(company_invoices, self.env._(
                    "E-Fapiao isn't set up for %(company)s. Fill in the Aisino Yunshui settings in Settings → Accounting → E-Fapiao.", company=company.name,
                )))
                continue
            client = company._l10n_cn_edi_get_client((user or self.env.user).sudo().with_company(company).l10n_cn_edi_yunshui_username or '')
            try:
                client.ensure_ready()
                session_state = client.get_session_state()
            except UserError as e:
                errors.update(dict.fromkeys(company_invoices, str(e)))
                continue
            if session_state != 'ok':
                # Another send may have submitted some of them meanwhile: leave those alone.
                locked = company_invoices.try_lock_for_update(allow_referencing=True)
                locked.invalidate_recordset(['l10n_cn_edi_state'])
                waiting = locked.filtered(lambda invoice: invoice.l10n_cn_edi_state not in ('sent', 'issued'))
                waiting.l10n_cn_edi_state = 'waiting_login'
                if self._can_commit():
                    self.env.cr.commit()
                error = self._l10n_cn_edi_session_error(company, session_state)
                errors.update(dict.fromkeys(company_invoices - (locked - waiting), error))
                continue
            for invoice in company_invoices:
                if error := invoice._l10n_cn_edi_submit_invoice(client):
                    errors[invoice] = error
                if self._can_commit():
                    # The provider holds the fapiao now: rolling back the send must not forget it.
                    self.env.cr.commit()
            errors.update(company_invoices._l10n_cn_edi_fetch_submitted(client))
            if self._can_commit():
                self.env.cr.commit()
        return errors

    @api.model
    def _l10n_cn_edi_session_error(self, company, session_state):
        if session_state == 'verify':
            return self.env._(
                "The tax bureau asks you to confirm your identity (实名认证). Click Log In on the invoice and follow the steps, then send again.",
            )
        return self.env._("You are logged out of the tax bureau. Click Log In on the invoice, then send again.")
