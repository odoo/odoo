# Part of Odoo. See LICENSE file for full copyright and licensing details.
{
    'name': "Project Dashboard",
    'category': 'Productivity/Dashboard',
    'summary': 'Monitor tasks and logged hours in a Project dashboard',
    'description': """
Adds a Project dashboard with tasks by stage, hours logged, time to assign and close tasks, and top assignees and projects.
    """,
    'depends': ['spreadsheet_dashboard', 'hr_timesheet'],
    'data': [
        "data/dashboards.xml",
    ],
    'auto_install': ['hr_timesheet'],
    'author': 'Odoo S.A.',
    'license': 'LGPL-3',
}
