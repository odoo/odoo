# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import models

from odoo.addons.account.models.chart_template import template


class AccountChartTemplate(models.AbstractModel):
    _inherit = 'account.chart.template'

    @template('pt', 'account.tax')
    def _get_pt_certification_account_tax(self):
        return self._parse_csv('pt', 'account.tax', module='l10n_pt_certification')

    @template('pt', 'account.tax.group')
    def _get_pt_certification_account_tax_group(self):
        return self._parse_csv('pt', 'account.tax.group', module='l10n_pt_certification')

    def _l10n_pt_load_certification_tax_data(self, company):
        """
        Add the certification data (exemption reasons, regions, categories) to ``company``'s existing taxes.

        Rows whose record is not in the chart are skipped: they hold no name to create it with.
        """
        ChartTemplate = self.with_company(company)
        data = {
            'account.tax': ChartTemplate._get_pt_certification_account_tax(),
            'account.tax.group': ChartTemplate._get_pt_certification_account_tax_group(),
        }
        ChartTemplate._load_data({
            model: {
                xmlid: vals for xmlid, vals in records.items()
                if ChartTemplate.ref(xmlid, raise_if_not_found=False)
            }
            for model, records in data.items()
        })
