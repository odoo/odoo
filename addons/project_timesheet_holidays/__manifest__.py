# Part of Odoo. See LICENSE file for full copyright and licensing details.

{
    'name': 'Timesheets and Time Off Automation',
    'category': 'Services/Timesheets',
    'summary': 'Log timesheets automatically for time off and public holidays',
    'description': """
Creates timesheets on a dedicated internal task when time off is validated and for public holidays, and removes them if the time off is canceled.
    """,
    'depends': ['hr_timesheet', 'hr_holidays'],
    'data': [
        'views/res_config_settings_views.xml',
        'views/project_task_views.xml',
        'security/ir.access.csv',

    ],
    'demo': [
        'data/holiday_timesheets_demo.xml',
    ],
    'auto_install': True,
    'post_init_hook': 'post_init',
    'author': 'Odoo S.A.',
    'license': 'LGPL-3',
}
