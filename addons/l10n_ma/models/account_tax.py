# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import api, models


class AccountTax(models.Model):
    _inherit = 'account.tax'

    @api.model
    def _l10n_ma_get_vat_withholding_taxes(self, company, type_tax_use='purchase'):
        """ Return {tax: (withheld percentage, VAT rate)} for the VAT withholding taxes of the company. """
        chart_template = self.env['account.chart.template'].with_company(company)
        taxes = {}
        for withheld_percentage in (75, 100):
            for vat_rate in (20, 10):
                xmlid = f'ma_wht_vat_{withheld_percentage}_{vat_rate}_{type_tax_use}'
                if tax := chart_template.ref(xmlid, raise_if_not_found=False):
                    taxes[tax] = (withheld_percentage, vat_rate)
        return taxes
