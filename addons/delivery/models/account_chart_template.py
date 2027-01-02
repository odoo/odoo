# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import Command, models


class AccountChartTemplate(models.AbstractModel):
    _inherit = "account.chart.template"

    def _post_load_data(self, template_code, company, template_data):
        """Override of `account` to give the default sales tax of the company to the shared delivery
        methods, like on products."""
        super()._post_load_data(template_code, company, template_data)
        if not company.account_sale_tax_id:
            return

        carriers = (
            self
            .env["delivery.carrier"]
            .sudo()
            .search([
                ("company_id", "=", False),
                ("tax_ids", "!=", False),
                ("tax_ids", "not any", [("company_id", "=", company.id)]),
            ])
        )
        carriers.write({"tax_ids": [Command.link(company.account_sale_tax_id.id)]})
