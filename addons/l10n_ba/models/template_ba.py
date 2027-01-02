# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import models
from odoo.addons.account.models.chart_template import template


class AccountChartTemplate(models.AbstractModel):
    _inherit = 'account.chart.template'

    @template('ba')
    def _get_ba_template_data(self):
        return {
            'name': self.env._('Common'),
            'visible': 0,
        }

    @template('ba', 'res.company')
    def _get_ba_res_company(self):
        return {
            self.env.company.id: {
                'account_fiscal_country_id': 'base.ba',
                'anglo_saxon_accounting': True,
                'account_sale_tax_id': 'tax_sale_17_g',
                'account_purchase_tax_id': 'tax_purchase_17_g',
                'expense_account_id': 'account_501000',
                'payable_account_id': 'account_432000',
                'income_currency_exchange_account_id': 'account_662000',
                'expense_currency_exchange_account_id': 'account_562000',
                'account_journal_early_pay_discount_gain_account_id': 'account_669000',
                'account_journal_early_pay_discount_loss_account_id': 'account_569000',
                'default_cash_difference_income_account_id': 'account_676000',
                'default_cash_difference_expense_account_id': 'account_576000',
                'deferred_expense_account_id': 'account_280000',
                'deferred_revenue_account_id': 'account_491000',
            },
        }

    def _get_account_parent_xmlid(self, code_prefix, template_code):
        # Bank, cash and transfer accounts created at install go under the cash group of the chart
        if template_code == 'ba_fbih' and code_prefix in ('200', '205', '208'):
            return 'account_group_20'
        if template_code == 'ba_rs' and code_prefix in ('241', '246', '248'):
            return 'account_group_24'
        return super()._get_account_parent_xmlid(code_prefix, template_code)
