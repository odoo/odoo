from odoo import models


class ResCompany(models.Model):
    _inherit = 'res.company'

    def _set_category_defaults(self):
        super()._set_category_defaults()
        for company in self:
            if company.chart_template != 'lu':
                continue
            if (inventory_account := self.env['account.chart.template']
                .with_company(company)
                .ref('lu_2011_account_321', raise_if_not_found=False)
            ):
                self.env['ir.default'].set(
                    'product.category',
                    'property_account_expense_categ_id',
                    inventory_account.id,
                    company_id=company.id)
                self.env['ir.default'].set(
                    'product.category',
                    'property_account_income_categ_id',
                    inventory_account.id,
                    company_id=company.id)
