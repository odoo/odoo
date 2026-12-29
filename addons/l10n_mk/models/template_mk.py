from odoo import models
from odoo.addons.account.models.chart_template import template


class AccountChartTemplate(models.AbstractModel):
    _inherit = 'account.chart.template'

    @template('mk')
    def _get_mk_template_data(self):
        return {
            'code_digits': '6',
        }

    @template('mk', 'res.company')
    def _get_mk_res_company(self):
        return {
            self.env.company.id: {
                'account_fiscal_country_id': 'base.mk',
                'bank_account_code_prefix': '100',
                'cash_account_code_prefix': '102',
                'transfer_account_code_prefix': '108',
                'account_sale_tax_id': 'l10n_mk_tax_18_sale',
                'account_purchase_tax_id': 'l10n_mk_tax_18_purchase',
                'income_account_id': 'l10n_mk_account_740',
                'expense_account_id': 'l10n_mk_account_701',
                'receivable_account_id': 'l10n_mk_account_120',
                'payable_account_id': 'l10n_mk_account_220',
                'account_default_pos_receivable_account_id': 'l10n_mk_account_1201',
                'income_currency_exchange_account_id': 'l10n_mk_account_775',
                'expense_currency_exchange_account_id': 'l10n_mk_account_475',
                'account_journal_early_pay_discount_gain_account_id': 'l10n_mk_account_769',
                'account_journal_early_pay_discount_loss_account_id': 'l10n_mk_account_467',
                'default_cash_difference_income_account_id': 'l10n_mk_account_764',
                'default_cash_difference_expense_account_id': 'l10n_mk_account_464',
                'account_stock_valuation_id': 'l10n_mk_account_660',
                'deferred_expense_account_id': 'l10n_mk_account_190',
                'deferred_revenue_account_id': 'l10n_mk_account_293',
            },
        }
