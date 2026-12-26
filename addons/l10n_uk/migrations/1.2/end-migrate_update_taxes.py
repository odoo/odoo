# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    # Load the Flat Rate Scheme taxes and fiscal position, and the Flat Rate Scheme tags of the reverse charge taxes
    env = api.Environment(cr, SUPERUSER_ID, {})
    for company in env['res.company'].search([('chart_template', 'in', ('uk', 'xi'))], order='parent_path'):
        env['account.chart.template'].try_loading(company.chart_template, company)
