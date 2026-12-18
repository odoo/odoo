# Part of Odoo. See LICENSE file for full copyright and licensing details.

{
    'name': 'Project Purchase & Sales ',
    'description': """
Links purchase orders created from sold services to the sales order's project and shows their costs in project profitability.
    """,
    'summary': 'Charge purchased services to the project of the sales order',
    'author': 'Odoo S.A.',
    'license': 'LGPL-3',
    'category': 'Services/Project',
    'depends': ['sale_purchase', 'project_purchase', 'sale_project'],
    'auto_install': True,
}
