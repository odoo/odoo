from odoo import models
from odoo.addons.account.models.chart_template import template


class AccountChartTemplate(models.AbstractModel):
    _inherit = 'account.chart.template'

    @template('yt')
    def _get_yt_template_data(self):
        return {
            'code_digits': '6',
            'parent': 'fr_comp',
        }

    # def _get_chart_template_data(self, template_code, demo=False, module=None):
    #     data = super()._get_chart_template_data(template_code, demo=demo, module=module)
    #     if template_code == 'yt' and self.env.company.id in data.get('res.company', {}):
    #         data['res.company'][self.env.company.id].update({
    #             'account_sale_tax_id': 'tva_sale_na',
    #             'account_purchase_tax_id': 'tva_purchase_na',
    #         })
    #     return data

    @template('yt', 'res.company')
    def _get_yt_res_company(self):
        return {
            self.env.company.id: {
                'account_sale_tax_id': 'tva_sale_na',
                'account_purchase_tax_id': 'tva_purchase_na',
            },
        }

    def _deref_account_tags(self, template_code, tax_data):
        if template_code == 'yt':
            template_code = 'fr_comp'
        return super()._deref_account_tags(template_code, tax_data)
