from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    for company in env['res.company'].search([('chart_template', '=', 'mt'), ('parent_id', '=', False)]):
        ChartTemplate = env['account.chart.template'].with_company(company)
        if ChartTemplate.ref('VAT_P_IN_MT_18_CG', raise_if_not_found=False):
            continue
        data = {
            'account.tax': {
                'VAT_P_IN_MT_18_CG': ChartTemplate._get_account_tax('mt')['VAT_P_IN_MT_18_CG'],
            },
            'account.fiscal.position': {
                xmlid: {'tax_ids': values['tax_ids']}
                for xmlid, values in ChartTemplate._get_account_fiscal_position('mt').items()
                if values.get('tax_ids') and ChartTemplate.ref(xmlid, raise_if_not_found=False)
            },
        }
        ChartTemplate._pre_reload_data(company, {}, data)
        ChartTemplate._load_data(data)
