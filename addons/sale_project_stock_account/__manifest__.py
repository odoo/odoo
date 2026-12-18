# Part of Odoo. See LICENSE file for full copyright and licensing details.

{
    'name': 'Project Stock Analytics & Sales products',
    'description': """
Skips analytic entries on project transfers for reinvoiced products when Anglo-Saxon accounting is used.
    """,
    'summary': 'Avoid duplicate analytic entries for reinvoiced products on project transfers',
    'category': 'Hidden',
    'depends': ['sale_project', 'project_stock_account'],
    'auto_install': True,
    'author': 'Odoo S.A.',
    'license': 'LGPL-3',
}
