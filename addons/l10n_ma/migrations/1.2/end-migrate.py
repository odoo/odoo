# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    for company in env['res.company'].search([('chart_template', '=', 'ma')], order='parent_path'):
        env['account.chart.template'].try_loading('ma', company)
        # Loading the chart template doesn't set the company fields of existing companies.
        if not company.withholding_tax_base_account_id:
            company.withholding_tax_base_account_id = env['account.chart.template'].with_company(company).ref(
                'pcg_44971', raise_if_not_found=False,
            )
