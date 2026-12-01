# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import models
from odoo.addons.account.models.chart_template import template


class AccountChartTemplate(models.AbstractModel):
    _inherit = 'account.chart.template'

    @template('ba_rs')
    def _get_ba_rs_template_data(self):
        return {
            'name': self.env._('Republika Srpska'),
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
                'receivable_account_id': 'account_201000',
                'account_default_pos_receivable_account_id': 'account_201100',
                'account_stock_valuation_id': 'account_131000',
            },
        }
