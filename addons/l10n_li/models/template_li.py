from odoo import models
from odoo.addons.account.models.chart_template import template


class AccountChartTemplate(models.AbstractModel):
    _inherit = 'account.chart.template'

    @template('li')
    def _get_li_template_data(self):
        return {
            'code_digits': '4',
        }

    @template('li', 'res.company')
    def _get_li_res_company(self):
        return {
            self.env.company.id: {
                'account_fiscal_country_id': 'base.li',
                'bank_account_code_prefix': '102',
                'cash_account_code_prefix': '100',
                'transfer_account_code_prefix': '1090',
                'account_default_pos_receivable_account_id': 'li_coa_1101',
                'income_currency_exchange_account_id': 'li_coa_3806',
                'expense_currency_exchange_account_id': 'li_coa_4906',
                'account_journal_early_pay_discount_loss_account_id': 'li_coa_4900',
                'account_journal_early_pay_discount_gain_account_id': 'li_coa_3800',
                'default_cash_difference_expense_account_id': 'li_coa_4991',
                'default_cash_difference_income_account_id': 'li_coa_4992',
                'deferred_expense_account_id': 'li_coa_1300',
                'deferred_revenue_account_id': 'li_coa_2301',
                'account_sale_tax_id': 'li_vat_sale_81',
                'account_purchase_tax_id': 'li_vat_purchase_81',
                'external_report_layout_id': 'l10n_din5008.external_layout_din5008',
                'paperformat_id': 'l10n_din5008.paperformat_euro_din',
                'expense_account_id': 'li_coa_4200',
                'income_account_id': 'li_coa_3200',
                'receivable_account_id': 'li_coa_1100',
                'payable_account_id': 'li_coa_2000',
                'account_stock_valuation_id': 'li_coa_1210',
            },
        }

    @template('li', 'account.account')
    def _get_li_account_account(self):
        return {
            'li_coa_1210': {
                'account_stock_expense_id': 'li_coa_4000',
                'account_stock_variation_id': 'li_coa_4801',
            },
            'li_coa_1500': {
                'depreciation_model_id': 'account_asset.asset_5_year_linear',
                'asset_depreciation_account_id': 'li_coa_1509',
                'asset_expense_account_id': 'li_coa_6800',
            },
            'li_coa_1510': {
                'depreciation_model_id': 'account_asset.asset_5_year_linear',
                'asset_depreciation_account_id': 'li_coa_1519',
                'asset_expense_account_id': 'li_coa_6800',
            },
            'li_coa_1520': {
                'depreciation_model_id': 'account_asset.asset_3_year_linear',
                'asset_depreciation_account_id': 'li_coa_1529',
                'asset_expense_account_id': 'li_coa_6800',
            },
            'li_coa_1530': {
                'depreciation_model_id': 'account_asset.asset_5_year_linear',
                'asset_depreciation_account_id': 'li_coa_1539',
                'asset_expense_account_id': 'li_coa_6800',
            },
            'li_coa_1540': {
                'depreciation_model_id': 'account_asset.asset_5_year_linear',
                'asset_depreciation_account_id': 'li_coa_1549',
                'asset_expense_account_id': 'li_coa_6800',
            },
            'li_coa_1550': {
                'depreciation_model_id': 'account_asset.asset_20_year_linear',
                'asset_depreciation_account_id': 'li_coa_1559',
                'asset_expense_account_id': 'li_coa_6800',
            },
            'li_coa_1570': {
                'depreciation_model_id': 'account_asset.asset_5_year_linear',
                'asset_depreciation_account_id': 'li_coa_1579',
                'asset_expense_account_id': 'li_coa_6800',
            },
            'li_coa_1590': {
                'depreciation_model_id': 'account_asset.asset_5_year_linear',
                'asset_depreciation_account_id': 'li_coa_1599',
                'asset_expense_account_id': 'li_coa_6800',
            },
            'li_coa_1600': {
                'depreciation_model_id': 'account_asset.asset_20_year_linear',
                'asset_depreciation_account_id': 'li_coa_1609',
                'asset_expense_account_id': 'li_coa_6800',
            },
            'li_coa_1680': {
                'depreciation_model_id': 'account_asset.asset_no_depreciation',
            },
            'li_coa_1700': {
                'depreciation_model_id': 'account_asset.asset_3_year_linear',
                'asset_depreciation_account_id': 'li_coa_1709',
                'asset_expense_account_id': 'li_coa_6800',
            },
            'li_coa_1770': {
                'depreciation_model_id': 'account_asset.asset_5_year_linear',
                'asset_depreciation_account_id': 'li_coa_1779',
                'asset_expense_account_id': 'li_coa_6800',
            },
        }
