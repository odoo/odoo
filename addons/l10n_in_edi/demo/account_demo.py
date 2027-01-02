import logging
from odoo import models
from odoo.addons.account.models.chart_template import template

_logger = logging.getLogger(__name__)


class AccountChartTemplate(models.AbstractModel):
    _inherit = 'account.chart.template'

    @template('in', model='res.company', demo=True)
    def _l10n_in_edi_res_company_demo(self):
        return {
            self.env.company.id: {
                'l10n_in_edi_feature': True,
                'l10n_in_edi_username': 'iap_odoo',
                'l10n_in_edi_password': 'odoo',
            },
        }
