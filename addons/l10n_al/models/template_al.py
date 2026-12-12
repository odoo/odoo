from odoo import models
from odoo.addons.account.models.chart_template import template


class AccountChartTemplate(models.AbstractModel):
    _inherit = 'account.chart.template'

    @template('al')
    def _get_al_template_data(self):
        return {}

    @template('al', 'res.company')
    def _get_al_res_company(self):
        return {
            self.env.company.id: {
                'account_fiscal_country_id': 'base.al',
                'bank_account_code_prefix': '512',
                'cash_account_code_prefix': '53',
                'transfer_account_code_prefix': '58',
                'income_account_id': 'account_705',
                'expense_account_id': 'account_605',
                'receivable_account_id': 'account_411',
                'payable_account_id': 'account_401',
                'income_currency_exchange_account_id': 'account_769',
                'expense_currency_exchange_account_id': 'account_669',
                'account_journal_suspense_account_id': 'account_471',
                'transfer_account_id': 'account_581',
                'account_default_pos_receivable_account_id': 'account_4111',
                'account_stock_valuation_id': 'account_351',
                'deferred_expense_account_id': 'account_486',
                'deferred_revenue_account_id': 'account_488',
                'account_journal_early_pay_discount_gain_account_id': 'account_7681',
                'account_journal_early_pay_discount_loss_account_id': 'account_6681',
                'default_cash_difference_income_account_id': 'account_758',
                'default_cash_difference_expense_account_id': 'account_6581',
                'account_sale_tax_id': 'tax_sale_21_g',
                'account_purchase_tax_id': 'tax_purchase_21_g',
            },
        }

    def _get_account_parent_xmlid(self, code_prefix, template_code):
        # Accounts created from a code prefix (bank, cash, transfer, outstanding) go under their class.
        if template_code == 'al' and code_prefix:
            return f'account_{code_prefix[0]}'
        return super()._get_account_parent_xmlid(code_prefix, template_code)
