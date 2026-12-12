from odoo import api, fields, models


L10N_IN_TDS_DEDUCTION_SELECTION = [
    ('normal', 'Normal Deduction'),
    ('lower', 'Lower Deduction'),
    ('higher', 'Higher Deduction'),
    ('no', 'No Deduction'),
]


class AccountPayment(models.Model):
    _inherit = "account.payment"

    l10n_in_tds_deduction = fields.Selection(
        selection=L10N_IN_TDS_DEDUCTION_SELECTION,
        string="TDS Deduction",
        compute='_compute_l10n_in_tds_deduction',
    )

    @api.depends('state', 'withhold', 'partner_id')
    def _compute_l10n_in_tds_deduction(self):
        for payment in self:
            # Show TDS deduction intimation while creating vendor payments with withhold
            if (
                payment.state == 'draft'
                and payment.withhold in ('withhold', 'withhold_pay')
                and payment.partner_type == 'supplier'
            ):
                payment.l10n_in_tds_deduction = payment.partner_id._l10n_in_get_tds_deduction(payment.company_id.l10n_in_tds_feature)
            else:
                payment.l10n_in_tds_deduction = False

    def _prepare_move_counterpart_lines(self, default_values):
        self.ensure_one()
        lines = super()._prepare_move_counterpart_lines(default_values)
        if self.company_id.account_fiscal_country_id.code == 'IN' and self.withhold == 'withhold_pay':
            lines[0]['name'] += self.env._(' TDS amount: %s', self.withholding_amount)
        return lines
