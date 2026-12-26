from odoo import api, models


class AccountMoveSend(models.AbstractModel):
    _inherit = 'account.move.send'

    @api.model
    def _get_default_pdf_report_id(self, move):
        # EXTENDS account
        # The Mushak 6.3 takes the place of the standard invoice: a report set on the partner or the journal still wins.
        if (
            move._l10n_bd_is_mushak_invoice()
            and not move.commercial_partner_id.with_company(move.company_id).invoice_template_pdf_report_id
            and not move.journal_id.with_company(move.company_id).invoice_template_pdf_report_id
            and (mushak_report := self.env.ref('l10n_bd.action_report_mushak', raise_if_not_found=False))
        ):
            return mushak_report
        return super()._get_default_pdf_report_id(move)
