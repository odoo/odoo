from odoo import models


class AccountMoveSendBatchWizard(models.TransientModel):
    _inherit = 'account.move.send.batch.wizard'

    def _compute_summary_data(self):
        # EXTENDS 'account' - add checking of partner's validity
        for wizard in self:
            wizard._refresh_peppol_tax_reported_partners(wizard.move_ids)
            if peppol_moves := wizard.move_ids.filtered(lambda m: wizard._get_default_sending_method(m) == 'peppol'):
                for move in peppol_moves:
                    move.commercial_partner_id.button_account_peppol_check_partner_endpoint(company=move.company_id)
        super()._compute_summary_data()
        for wizard in self:
            if reported_moves := wizard.move_ids.filtered(wizard._is_peppol_reported_by_default):
                sending_methods = dict(self.env['res.partner'].fields_get(['invoice_sending_method'])['invoice_sending_method']['selection'])
                wizard.summary_data = {
                    **(wizard.summary_data or {}),
                    'peppol_report_only': {
                        'count': len(reported_moves),
                        'label': self.env._("%s (tax reporting only)", sending_methods['peppol']),
                    },
                }

    def action_send_and_print(self, force_synchronous=False, allow_fallback_pdf=False):
        # EXTENDS 'account'
        self.ensure_one()
        if peppol_moves := self.move_ids.filtered(lambda m: self._get_default_sending_method(m) == 'peppol'):
            if registration_action := self._do_peppol_pre_send(peppol_moves):
                return registration_action
        return super().action_send_and_print(force_synchronous=force_synchronous, allow_fallback_pdf=allow_fallback_pdf)
