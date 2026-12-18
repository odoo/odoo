# Part of Odoo. See LICENSE file for full copyright and licensing details.

{
    'name': 'Project - Skills',
    'summary': 'Search tasks by the skills of their assignees',
    'description': """
Adds a Skills filter on tasks, based on the skills of the assignees' employee profiles.
    """,
    'category': 'Services/Project',
    'depends': ['project', 'hr'],
    'auto_install': True,
    'data': [
        'views/project_task_views.xml',
        'report/project_report_views.xml',
    ],
    'author': 'Odoo S.A.',
    'license': 'LGPL-3',
}
