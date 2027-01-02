# Part of Odoo. See LICENSE file for full copyright and licensing details.

{
    'name': "Project Manufacturing",
    'summary': 'Link bills of materials and manufacturing orders to projects',
    'category': 'Services/Project',
    'depends': ['mrp', 'project', 'project_stock'],
    'data': [
        'views/mrp_bom_views.xml',
        'views/mrp_production_views.xml',
        'views/project_project_views.xml',
        'security/ir.access.csv',
    ],
    'auto_install': True,
    'author': 'Odoo S.A.',
    'license': 'LGPL-3',
}
