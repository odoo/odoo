# Part of Odoo. See LICENSE file for full copyright and licensing details.
from . import models, tools, wizard


def _post_init_hook(env):
    # The charts loaded before this module don't have its tax settings yet.
    for company in env['res.company'].search([('chart_template', 'in', ('cn', 'cn_large_bis'))], order='parent_path'):
        Template = env['account.chart.template'].with_company(company)
        Template._load_data({
            'account.tax': {
                xmlid: vals
                for xmlid, vals in Template._get_cn_edi_account_tax().items()
                if Template.ref(xmlid, raise_if_not_found=False)
            },
        })
