# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import models
from odoo.addons.account.models.chart_template import template


class AccountChartTemplate(models.AbstractModel):
    _inherit = 'account.chart.template'

    @template('in', 'account.journal')
    def _get_in_stock_account_journal(self):
        # Same as the default journals in l10n_in: keep it after the journals created on a branch.
        return {
            'inventory_valuation': {'sequence': 100},
        }
