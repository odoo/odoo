# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import models, _
from odoo.addons.account.models.chart_template import template


class AccountChartTemplate(models.AbstractModel):
    _inherit = 'account.chart.template'

    @template('ba_fbih')
    def _get_ba_fbih_template_data(self):
        return {
            'name': _('Federation of BiH'),
            'parent': 'ba',
            'sequence': 0,
        }

    @template('ba_fbih', 'res.company')
    def _get_ba_fbih_res_company(self):
        return {
            self.env.company.id: {
                'bank_account_code_prefix': '200',
                'cash_account_code_prefix': '205',
                'transfer_account_code_prefix': '208',
                'income_account_id': 'account_601100',
                'expense_account_id': 'account_501000',
                'receivable_account_id': 'account_211000',
                'payable_account_id': 'account_432000',
                'account_default_pos_receivable_account_id': 'account_211100',
                'income_currency_exchange_account_id': 'account_662000',
                'expense_currency_exchange_account_id': 'account_562000',
                'account_journal_early_pay_discount_gain_account_id': 'account_669000',
                'account_journal_early_pay_discount_loss_account_id': 'account_569000',
                'default_cash_difference_income_account_id': 'account_676000',
                'default_cash_difference_expense_account_id': 'account_576000',
                'account_stock_valuation_id': 'account_132000',
                'deferred_expense_account_id': 'account_280000',
                'deferred_revenue_account_id': 'account_491000',
            },
        }
