# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import api, models


class AccountPaymentRegister(models.TransientModel):
    _inherit = 'account.payment.register'

    @api.model
    def _get_default_withhold(self, moves):
        """ For Indian moves, default to 'Withhold Only' on a single move and 'Payment Only' on several moves. """
        default = super()._get_default_withhold(moves)
        if not moves or any(move.country_code != 'IN' for move in moves):
            return default
        if len(moves) > 1:
            return 'payment'
        return 'withhold' if default == 'withhold_pay' else default

    def _compute_journal_id(self):
        """ Use the company's TDS journal for 'Withhold Only' payments. """
        super()._compute_journal_id()
        for wizard in self:
            if wizard.company_id.account_fiscal_country_id.code == 'IN' and wizard.withhold == 'withhold' and wizard.company_id.l10n_in_withholding_journal_id:
                wizard.journal_id = wizard.company_id.l10n_in_withholding_journal_id
