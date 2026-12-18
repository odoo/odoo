# Part of Odoo. See LICENSE file for full copyright and licensing details.

{
    'name': 'Project Expenses Revenues Analytics',
    'summary': 'Track reinvoiced expenses in project profitability',
    'description': """
Charges expenses linked to a sales order to its project and shows them as costs and revenues in the project profitability report.
    """,
    'author': 'Odoo S.A.',
    'license': 'LGPL-3',
    'category': 'Services/Project',
    'depends': ['sale_project', 'sale_expense', 'project_hr_expense'],
    'auto_install': True,
}
