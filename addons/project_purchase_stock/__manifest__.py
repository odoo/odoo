# Part of Odoo. See LICENSE file for full copyright and licensing details.

{
    'name': 'Project - Purchase - Stock',
    'summary': 'Keep the project of purchase orders on receipts and replenishments',
    'description': """
Receipts inherit the project of their purchase order, and replenishment purchases keep the project that triggered them.
""",
    'author': 'Odoo S.A.',
    'license': 'LGPL-3',
    'category': 'Services/Project',
    'depends': ['project_purchase', 'project_stock'],
    'auto_install': True,
}
