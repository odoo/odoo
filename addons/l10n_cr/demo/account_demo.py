from odoo import models


class AccountChartTemplate(models.AbstractModel):
    _inherit = 'account.chart.template'

    def _post_load_demo_data(self, chart_template):
        # Bill added by account_reports
        if chart_template == 'cr' and (bill := self.ref('account_reports_demo_bill_last_year', raise_if_not_found=False)):
            bill.l10n_latam_document_number = '0000000004'
        super()._post_load_demo_data(chart_template)
        if chart_template != 'cr':
            return
        partner = self.env.ref('l10n_cr.demo_partner_zona_franca', raise_if_not_found=False)
        fiscal_position = self.ref('fiscal_position_cr_zona_franca', raise_if_not_found=False)
        if partner and fiscal_position:
            partner.property_account_position_id = fiscal_position
