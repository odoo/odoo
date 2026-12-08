# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import api, models

# Share of the VAT withheld (CGI art. 117-V) and VAT rates for which the chart template has a VAT withholding tax.
VAT_WITHHOLDING_PERCENTAGES = (75, 100)
VAT_WITHHOLDING_RATES = (20, 10)


class AccountTax(models.Model):
    _inherit = 'account.tax'

    @api.model
    def _l10n_ma_get_vat_withholding_tax(self, company, withheld_percentage: int, vat_rate: float, type_tax_use: str = 'purchase'):
        """ Return the tax withholding the given percentage of the VAT at the given rate, or nothing if the company
        has none.
        """
        xmlid = f'ma_wht_vat_{withheld_percentage}_{vat_rate:g}_{type_tax_use}'
        chart_template = self.env['account.chart.template'].with_company(company)
        return chart_template.ref(xmlid, raise_if_not_found=False) or self.browse()

    @api.model
    def _l10n_ma_get_vat_withholding_taxes(self, company, type_tax_use: str = 'purchase') -> dict:
        """ Return {tax: (withheld percentage, VAT rate)} for the VAT withholding taxes of the company. """
        taxes = {}
        for withheld_percentage in VAT_WITHHOLDING_PERCENTAGES:
            for vat_rate in VAT_WITHHOLDING_RATES:
                if tax := self._l10n_ma_get_vat_withholding_tax(company, withheld_percentage, vat_rate, type_tax_use):
                    taxes[tax] = (withheld_percentage, vat_rate)
        return taxes
