# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import models

from odoo.addons.account.models.chart_template import template


class AccountChartTemplate(models.AbstractModel):
    _inherit = 'account.chart.template'

    @template('mc')
    def _get_mc_template_data(self):
        return {'code_digits': 6}

    @template('mc', 'res.company')
    def _get_mc_res_company(self):
        return {
            self.env.company.id: {
                'account_fiscal_country_id': 'base.mc',
                'bank_account_code_prefix': '512',
                'cash_account_code_prefix': '53',
                'transfer_account_code_prefix': '58',
                'account_default_pos_receivable_account_id': 'fr_pcg_recv_pos',
                'income_currency_exchange_account_id': 'pcg_766',
                'expense_currency_exchange_account_id': 'pcg_666',
                'account_journal_suspense_account_id': 'pcg_471',
                'account_journal_early_pay_discount_loss_account_id': 'pcg_665',
                'account_journal_early_pay_discount_gain_account_id': 'pcg_765',
                'deferred_expense_account_id': 'pcg_486',
                'deferred_revenue_account_id': 'pcg_487',
                'l10n_mc_rounding_difference_loss_account_id': 'pcg_4768',
                'l10n_mc_rounding_difference_profit_account_id': 'pcg_4778',
                'account_sale_tax_id': 'tva_normale',
                'account_purchase_tax_id': 'tva_acq_normale',
                'expense_account_id': 'pcg_607_account',
                'income_account_id': 'pcg_707_account',
                'receivable_account_id': 'fr_pcg_recv',
                'payable_account_id': 'fr_pcg_pay',
                'downpayment_account_id': 'pcg_4191',
                'account_stock_valuation_id': 'pcg_31_account',
            },
        }

    @template('mc', 'account.journal')
    def _get_mc_account_journal(self):
        return {
            'sale': {'refund_sequence': True},
            'purchase': {'refund_sequence': True},
        }

    @template('mc', 'account.account')
    def _get_mc_account_account(self):
        asset_accounts = {
            ('pcg_68111', 'pcg_2801'): ('pcg_2011',),
            ('pcg_68111', 'pcg_2803'): ('pcg_203',),
            ('pcg_68111', 'pcg_2805'): ('pcg_205',),
            ('pcg_68111', 'pcg_2806'): ('pcg_206',),
            ('pcg_68111', 'pcg_2807'): ('pcg_207',),
            ('pcg_68111', 'pcg_2808'): ('pcg_208',),
            ('pcg_68112', 'pcg_2812'): ('pcg_212',),
            ('pcg_68112', 'pcg_2813'): ('pcg_2113', 'pcg_2131', 'pcg_2135', 'pcg_2138_account'),
            ('pcg_68112', 'pcg_2814'): ('pcg_214',),
            ('pcg_68112', 'pcg_2815'): ('pcg_21511', 'pcg_21514', 'pcg_21531', 'pcg_21534', 'pcg_2154', 'pcg_2155', 'pcg_2157'),
            ('pcg_68112', 'pcg_2818'): ('pcg_2181', 'pcg_2182', 'pcg_2183', 'pcg_2184', 'pcg_2185', 'pcg_2186'),
        }
        return {
            'pcg_31_account': {
                'account_stock_expense_id': 'pcg_601_account',
                'account_stock_variation_id': 'pcg_6031',
            },
            **{
                account: {'asset_expense_account_id': expense_account, 'asset_depreciation_account_id': depreciation_account}
                for (expense_account, depreciation_account), accounts in asset_accounts.items()
                for account in accounts
            },
        }
