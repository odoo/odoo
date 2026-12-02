# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import SUPERUSER_ID, api
from odoo.tools import is_html_empty


def migrate(cr, version):
    """Fill the legal notes of the existing taxes that have one in the template, when still empty.

    Reloading the chart template does not update the legal notes of existing taxes.
    """
    env = api.Environment(cr, SUPERUSER_ID, {})
    legal_notes = {
        xmlid: tax_data['invoice_legal_notes']
        for xmlid, tax_data in env['account.chart.template']._parse_csv('ro', 'account.tax').items()
        if tax_data.get('invoice_legal_notes')
    }
    companies = env['res.company'].with_context(active_test=False).search([
        ('chart_template', '=', 'ro'),
        ('parent_id', '=', False),
    ])
    tax_data = env['ir.model.data'].search([
        ('module', '=', 'account'),
        ('model', '=', 'account.tax'),
        ('name', 'in', [f'{company.id}_{xmlid}' for company in companies for xmlid in legal_notes]),
    ])
    for xmlid, data in tax_data.grouped(lambda data: data.name.split('_', 1)[1]).items():
        taxes = env['account.tax'].browse(data.mapped('res_id')).exists()
        taxes.filtered(lambda tax: is_html_empty(tax.invoice_legal_notes)).invoice_legal_notes = legal_notes[xmlid]
