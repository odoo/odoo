# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import models, _
from odoo.addons.account.models.chart_template import template


class AccountChartTemplate(models.AbstractModel):
    _inherit = 'account.chart.template'

    @template('ba_rs')
    def _get_ba_rs_template_data(self):
        return {
            'name': _('Republika Srpska'),
            'parent': 'ba',
            'sequence': 1,
        }

    @template('ba_rs', 'res.company')
    def _get_ba_rs_res_company(self):
        return {
            self.env.company.id: {
                'bank_account_code_prefix': '241',
                'cash_account_code_prefix': '246',
                'transfer_account_code_prefix': '248',
                'income_account_id': 'account_601000',
                'expense_account_id': 'account_501000',
                'receivable_account_id': 'account_201000',
                'payable_account_id': 'account_432000',
                'account_default_pos_receivable_account_id': 'account_201100',
                'income_currency_exchange_account_id': 'account_662000',
                'expense_currency_exchange_account_id': 'account_562000',
                'account_journal_early_pay_discount_gain_account_id': 'account_669000',
                'account_journal_early_pay_discount_loss_account_id': 'account_569000',
                'default_cash_difference_income_account_id': 'account_676000',
                'default_cash_difference_expense_account_id': 'account_576000',
                'account_stock_valuation_id': 'account_131000',
                'deferred_expense_account_id': 'account_280000',
                'deferred_revenue_account_id': 'account_491000',
            },
        }
