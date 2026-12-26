# Part of Odoo. See LICENSE file for full copyright and licensing details.
{
    'name': "Project Analytic Items",
    'summary': 'Review the analytic items of your projects from the Project app',
    'description': """
Adds an Analytic Items view to the project top bar to review the costs and revenues posted on the project's analytic account.
""",
    'category': 'Services/Project',
    'depends': ['account', 'project'],
    'auto_install': True,
    'author': 'Odoo S.A.',
    'license': 'LGPL-3',
    'data': [
        'views/project_project_views.xml',
        'views/project_task_views.xml',
        'views/project_sharing_project_task_views.xml',
    ],
}
