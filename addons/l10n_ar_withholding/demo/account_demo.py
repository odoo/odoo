# -*- coding: utf-8 -*-
from odoo import models
from odoo.addons.account.models.chart_template import template


class AccountChartTemplate(models.AbstractModel):
    _inherit = "account.chart.template"

    @template(template='ar_ri', model='ir.sequence', demo=True)
    def _get_ar_withholding_ir_sequence_demo(self):
        return {
            'earning_wth_sequence': {
                'name': 'Earnings wth sequence',
                'padding': 1,
                'number_increment': 1,
                'implementation': 'standard',
                'company_id': self.env.company.id,
            },
        }

    @template(template='ar_ri', model='account.tax', demo=True)
    def _get_ar_witholding_account_tax_demo(self):
        return {
            'ex_tax_withholding_profits_regimen_119_insc': {'withholding_sequence_id': 'earning_wth_sequence'},
            'ex_tax_withholding_profits_regimen_78_insc': {'withholding_sequence_id': 'earning_wth_sequence'},
        }

    @template(template='ar_ri', model='l10n_ar.partner.tax', demo=True)
    def _get_ar_withholding_partner_tax_demo(self):
        adhoc = self.env.ref('l10n_ar.res_partner_adhoc', raise_if_not_found=False)
        mipyme = self.env.ref('l10n_ar.res_partner_mipyme', raise_if_not_found=False)
        if not adhoc or not mipyme:
            return {}
        return {
            'partner_tax_adhoc_119': {
                'tax_id': 'ex_tax_withholding_profits_regimen_119_insc',
                'partner_id': adhoc.id,
            },
            'partner_tax_adhoc_iibb': {
                'tax_id': 'ex_tax_withholding_iibb_ba_applied',
                'partner_id': adhoc.id,
            },
            'partner_tax_mipyme_78': {
                'tax_id': 'ex_tax_withholding_profits_regimen_78_insc',
                'partner_id': mipyme.id,
            },
            'partner_tax_mipyme_iibb': {
                'tax_id': 'ex_tax_withholding_iibb_ba_applied',
                'partner_id': mipyme.id,
            },
        }

    @template('ar_base', 'account.tax', demo=True)
    def _get_ar_base_withholding_demo_account_tax(self):
        # Archive the default 2% WTH tax, it's misleading for AR
        if not self.ref('withholding_demo_tax', raise_if_not_found=False):
            return {}
        return {'withholding_demo_tax': {'active': False}}
