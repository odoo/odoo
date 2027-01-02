# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import models
from odoo.addons.account.models.chart_template import template


class AccountChartTemplate(models.AbstractModel):
    _inherit = 'account.chart.template'

    @template('ba_fbih')
    def _get_ba_fbih_template_data(self):
        return {
            'name': self.env._('Federation of BiH'),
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
                'receivable_account_id': 'account_211000',
                'account_default_pos_receivable_account_id': 'account_211100',
                'account_stock_valuation_id': 'account_132000',
            },
        }
