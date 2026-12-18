# Part of Odoo. See LICENSE file for full copyright and licensing details.


{
    'name': 'Project Expenses',
    'category': 'Services/Project',
    'summary': 'Track the expenses charged to your projects',
    'description': """
Adds an Expenses view to the project top bar listing the expenses allocated to the project's analytic account.
    """,
    'depends': ['project', 'hr_expense'],
    'data': [
        'views/project_project_views.xml',
    ],
    'demo': [
        'data/project_hr_expense_demo.xml',
    ],
    'auto_install': True,
    'author': 'Odoo S.A.',
    'license': 'LGPL-3',
}
