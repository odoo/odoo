from odoo import models


class AccountMoveSendWizard(models.TransientModel):
    _inherit = 'account.move.send.wizard'

    def action_send_and_print(self, allow_fallback_pdf=False):
        # EXTENDS account - trigger reprint wizard if needed
        self.ensure_one()
        if (
            self.move_id._l10n_pt_country_ok()
            and self.move_id.l10n_pt_print_version
            and not self.env.context.get('l10n_pt_has_reprint_reason')
        ):
            return self.env['ir.actions.act_window']._for_xml_id('l10n_pt_certification.action_open_reprint_wizard')
        return super().action_send_and_print(allow_fallback_pdf=allow_fallback_pdf)
