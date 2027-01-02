from odoo import models
from odoo.addons.account.models.chart_template import template


class AccountChartTemplate(models.AbstractModel):
    _inherit = 'account.chart.template'

    @template('xk')
    def _get_xk_template_data(self):
        return {
            'code_digits': 6,
        }

    @template('xk', 'res.company')
    def _get_xk_res_company(self):
        return {
            self.env.company.id: {
                'account_fiscal_country_id': 'base.xk',
                'bank_account_code_prefix': '2502',
                'cash_account_code_prefix': '2501',
                'transfer_account_code_prefix': '2506',
                'income_account_id': 'l10n_xk_account_600100',
                'expense_account_id': 'l10n_xk_account_700100',
                'receivable_account_id': 'l10n_xk_account_210100',
                'payable_account_id': 'l10n_xk_account_500100',
                'income_currency_exchange_account_id': 'l10n_xk_account_630300',
                'expense_currency_exchange_account_id': 'l10n_xk_account_740200',
                'account_journal_suspense_account_id': 'l10n_xk_account_250500',
                'transfer_account_id': 'l10n_xk_account_250600',
                'account_default_pos_receivable_account_id': 'l10n_xk_account_211100',
                'account_stock_valuation_id': 'l10n_xk_account_200700',
                'deferred_expense_account_id': 'l10n_xk_account_260100',
                'deferred_revenue_account_id': 'l10n_xk_account_540100',
                'account_journal_early_pay_discount_loss_account_id': 'l10n_xk_account_740300',
                'account_journal_early_pay_discount_gain_account_id': 'l10n_xk_account_630500',
                'default_cash_difference_income_account_id': 'l10n_xk_account_630600',
                'default_cash_difference_expense_account_id': 'l10n_xk_account_740500',
                'tax_exigibility': True,
                'account_sale_tax_id': 'l10n_xk_tax_18_G_sale',
                'account_purchase_tax_id': 'l10n_xk_tax_18_G_purchase',
                'anglo_saxon_accounting': True,
            },
        }

    @template('xk', 'account.journal')
    def _get_xk_account_journal(self):
        return {'bank': {'default_account_id': 'l10n_xk_account_250200'}}

    def _get_account_parent_xmlid(self, code_prefix, template_code):
        if template_code == 'xk' and code_prefix.startswith('25'):
            return 'l10n_xk_account_group_25'
        return super()._get_account_parent_xmlid(code_prefix, template_code)
