# Part of Odoo. See LICENSE file for full copyright and licensing details.

{
    'name': 'Sale Project - Sale Stock',
    'description': """
Adds products from project transfers to the project's sales order for reinvoicing and shows them in the project profitability report.
    """,
    'summary': 'Reinvoice products used on projects and track them in profitability',
    'author': 'Odoo S.A.',
    'license': 'LGPL-3',
    'category': 'Services/Project',
    'depends': ['sale_project', 'sale_stock', 'project_stock_account'],
    'auto_install': True,
}
