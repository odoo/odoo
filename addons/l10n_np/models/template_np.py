from odoo import models

from odoo.addons.account.models.chart_template import template


class AccountChartTemplate(models.AbstractModel):
    _inherit = 'account.chart.template'

    @template('np')
    def _get_np_template_data(self):
        return {
            'code_digits': '6',
        }

    @template('np', 'res.company')
    def _get_np_res_company(self):
        return {
            self.env.company.id: {
                'account_fiscal_country_id': 'base.np',
                'account_default_pos_receivable_account_id': 'l10n_np_153001',
                'account_stock_valuation_id': 'l10n_np_151001',
                'bank_account_code_prefix': '1540',
                'cash_account_code_prefix': '1540',
                'default_cash_difference_expense_account_id': 'l10n_np_655001',
                'default_cash_difference_income_account_id': 'l10n_np_420004',
                'deferred_expense_account_id': 'l10n_np_153203',
                'deferred_revenue_account_id': 'l10n_np_252201',
                'expense_account_id': 'l10n_np_510001',
                'expense_currency_exchange_account_id': 'l10n_np_655005',
                'fiscalyear_last_month': '7',
                'fiscalyear_last_day': 15,
                'income_account_id': 'l10n_np_410001',
                'income_currency_exchange_account_id': 'l10n_np_420002',
                'payable_account_id': 'l10n_np_252001',
                'receivable_account_id': 'l10n_np_153001',
                'transfer_account_code_prefix': '1540',
            },
        }

    @template('np', 'account.journal')
    def _get_np_account_journal(self):
        return {
            'bank': {'default_account_id': 'l10n_np_154003'},
            'cash': {
                'name': self.env._("Cash"),
                'type': 'cash',
                'default_account_id': 'l10n_np_154002',
            },
        }

    @template('np', 'account.account')
    def _get_np_account_account(self):
        return {
            'l10n_np_151001': {
                'account_stock_variation_id': 'l10n_np_510002',
            },
        }
