from odoo import models
from odoo.addons.account.models.chart_template import template


class AccountChartTemplate(models.AbstractModel):
    _inherit = 'account.chart.template'

    @template('bh')
    def _get_bh_template_data(self):
        return {
            'code_digits': '6',
        }

    @template('bh', 'res.company')
    def _get_bh_res_company(self):
        return {
            self.env.company.id: {
                'account_fiscal_country_id': 'base.bh',
                'bank_account_code_prefix': '1601',
                'cash_account_code_prefix': '1601',
                'transfer_account_code_prefix': '1701',
                'account_default_pos_receivable_account_id': 'bh_account_150200',
                'income_currency_exchange_account_id': 'bh_account_510200',
                'expense_currency_exchange_account_id': 'bh_account_430700',
                'account_journal_suspense_account_id': 'bh_account_160103',
                'account_journal_early_pay_discount_loss_account_id': 'bh_account_430800',
                'account_journal_early_pay_discount_gain_account_id': 'bh_account_510500',
                'default_cash_difference_income_account_id': 'bh_account_999001',
                'default_cash_difference_expense_account_id': 'bh_account_999002',
                'deferred_expense_account_id': 'bh_account_131500',
                'deferred_revenue_account_id': 'bh_account_230000',
                'expense_account_id': 'bh_account_400100',
                'income_account_id': 'bh_account_500100',
                'receivable_account_id': 'bh_account_150100',
                'payable_account_id': 'bh_account_230100',
                'account_stock_valuation_id': 'bh_account_120500',
                'stock_account_production_cost_id': 'bh_account_120200',
            },
        }

    def _get_account_parent_xmlid(self, code_prefix, template_code):
        if template_code == 'bh':
            return {
                '150': 'bh_account_150000',
                '1601': 'bh_account_160000',
            }.get(code_prefix)
        return super()._get_account_parent_xmlid(code_prefix, template_code)

    @template('bh', 'account.journal')
    def _get_bh_account_journal(self):
        return {
            'bank': {
                'default_account_id': 'bh_account_160100',
            },
        }

    def _create_outstanding_accounts(self, company, bank_prefix, code_digits):
        # Outstanding Receipts/Payments sit under Receivables, not in the bank range
        if company.chart_template == 'bh':
            bank_prefix = '150'
        super()._create_outstanding_accounts(company, bank_prefix, code_digits)
