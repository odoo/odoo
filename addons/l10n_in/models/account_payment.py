from odoo import api, models


class AccountPayment(models.Model):
    _inherit = "account.payment"

    @api.depends('state', 'withhold', 'partner_id')
    def _compute_alerts(self):
        super()._compute_alerts()
        for payment in self:
            # Intimate the TDS deduction rate while creating vendor payments with withhold
            if (
                payment.company_id.l10n_in_tds_feature
                and payment.state == 'draft'
                and payment.partner_type == 'supplier'
                and payment.withhold in ('withhold', 'withhold_pay')
            ):
                payment.alerts = {
                    **(payment.alerts or {}),
                    **payment.partner_id._l10n_in_get_tds_deduction_alert(),
                }

    def _prepare_move_counterpart_lines(self, default_values):
        self.ensure_one()
        lines = super()._prepare_move_counterpart_lines(default_values)
        if self.company_id.account_fiscal_country_id.code == 'IN' and self.withhold == 'withhold_pay':
            lines[0]['name'] += self.env._(' TDS amount: %s', self.withholding_amount)
        return lines
