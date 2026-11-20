from odoo import models
from odoo.addons.account.models.chart_template import template


class AccountChartTemplate(models.AbstractModel):
    _inherit = 'account.chart.template'

    @template('re')
    def _get_re_template_data(self):
        return {
            'code_digits': '6',
            'parent': 'fr_comp',
        }

    def _deref_account_tags(self, template_code, tax_data):
        if template_code == 're':
            template_code = 'fr_comp'
        return super()._deref_account_tags(template_code, tax_data)

    def _get_chart_template_data(self, template_code, demo=False, module=None):
        data = super()._get_chart_template_data(template_code, demo=demo, module=module)
        if template_code == 're' and self.env.company.id in data.get('res.company', {}):
            data['res.company'][self.env.company.id].update({
                'account_sale_tax_id': 'tva_specifique',
                'account_purchase_tax_id': 'tva_acq_specifique',
            })
        return data
