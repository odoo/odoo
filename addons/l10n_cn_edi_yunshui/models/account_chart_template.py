# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import models

from odoo.addons.account.models.chart_template import template


class AccountChartTemplate(models.AbstractModel):
    _inherit = 'account.chart.template'

    @template('cn_common', 'account.tax')
    def _get_cn_edi_account_tax(self):
        return {
            'l10n_cn_tax_sales_3_R_2': {
                'l10n_cn_vat_special_policy': 'simplified_2',
                'l10n_cn_reduced_tax_code': '03',
            },
            'l10n_cn_tax_sales_3_R_1_5': {
                'l10n_cn_vat_special_policy': 'simplified_3_1_5',
                'l10n_cn_reduced_tax_code': '05',
            },
        }
