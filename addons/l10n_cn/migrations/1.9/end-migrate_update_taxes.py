from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    for company in env['res.company'].search([('chart_template', 'in', ('cn', 'cn_large_bis'))], order='parent_path'):
        ChartTemplate = env['account.chart.template'].with_company(company)
        for xmlid, amount in (('l10n_cn_tax_sales_1_R', -1), ('l10n_cn_tax_sales_1_5_R', -1.5)):
            tax = ChartTemplate.ref(xmlid, raise_if_not_found=False)
            if tax and tax.amount_type == 'percent' and tax.amount == amount:
                tax.write({
                    'amount_type': 'division',
                    'sequence': 0,
                    'include_base_amount': True,
                    'is_base_affected': False,
                })
        ChartTemplate.try_loading(company.chart_template, company)
