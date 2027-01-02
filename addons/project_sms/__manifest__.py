# Part of Odoo. See LICENSE file for full copyright and licensing details.

{
    'name': "Project - SMS",
    'summary': 'Text customers automatically when a task or project reaches a stage',
    'description': """
Set an SMS template on task and project stages to notify the customer when a record enters that stage.
    """,
    'category': 'Services/Project',
    'version': '1.1',
    'depends': ['project', 'sms'],
    'data': [
        'views/project_stage_views.xml',
        'views/project_task_type_views.xml',
        'views/project_project_views.xml',
        'views/project_task_views.xml',
        'security/ir.access.csv',
    ],
    'auto_install': True,
    'author': 'Odoo S.A.',
    'license': 'LGPL-3',
}
