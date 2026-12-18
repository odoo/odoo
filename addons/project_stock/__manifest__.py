# Part of Odoo. See LICENSE file for full copyright and licensing details.

{
    'name': 'Project Transfers',
    'summary': 'Link transfers to projects',
    'category': 'Services/Project',
    'description': """
Adds a project on transfers and lists a project's receipts and deliveries from the project top bar.
    """,
    'depends': ['stock', 'project'],
    'data': [
        'views/stock_picking_views.xml',
        'views/project_project_views.xml',
        'views/stock_views.xml',
    ],
    'auto_install': True,
    'author': 'Odoo S.A.',
    'license': 'LGPL-3',
}
