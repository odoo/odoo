from odoo import api, models


class AccountMoveSend(models.AbstractModel):
    _inherit = 'account.move.send'

    @api.model
    def _get_default_pdf_report_id(self, move):
        # EXTENDS account
        if (
            move.l10n_bd_is_mushak_invoice
            and not move.commercial_partner_id.with_company(move.company_id).invoice_template_pdf_report_id
            and not move.journal_id.with_company(move.company_id).invoice_template_pdf_report_id
        ):
            mushak_report = self.env.ref('l10n_bd.action_report_mushak_invoice', raise_if_not_found=False)
            if mushak_report and move._is_action_report_available(mushak_report):
                return mushak_report
        return super()._get_default_pdf_report_id(move)
