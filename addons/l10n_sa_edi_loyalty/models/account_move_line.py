from odoo import models


class AccountMoveLine(models.Model):
    _inherit = 'account.move.line'

    def _l10n_sa_filter_gift_card_and_ewallet_lines(self):
        # Invoicing users may not read rewards; an archived reward still marks the lines of past orders.
        payment_rewards = self.env['loyalty.reward'].sudo().with_context(active_test=False).search([
            ('program_type', 'in', ['gift_card', 'ewallet']),
            ('discount_line_product_id', 'in', self.product_id.ids),
        ])
        return self.filtered(lambda line: line.product_id in payment_rewards.discount_line_product_id)

    def _l10n_sa_is_ewallet_top_up_line(self):
        self.ensure_one()
        LoyaltyProgram = self.env['loyalty.program'].sudo()
        return LoyaltyProgram.search_count([
            *LoyaltyProgram._check_company_domain(self.company_id),
            ('program_type', '=', 'ewallet'),
            ('trigger_product_ids', 'in', self.product_id.ids),
        ], limit=1)

    def _check_edi_line_tax_required(self):
        # EXTENDS account
        res = super()._check_edi_line_tax_required()
        # A taxed line passes the tax check anyway: skip the lookups.
        if not res or self.tax_ids or self.company_id.account_fiscal_country_id.code != 'SA':
            return res
        return not (self._l10n_sa_filter_gift_card_and_ewallet_lines() or self._l10n_sa_is_ewallet_top_up_line())
