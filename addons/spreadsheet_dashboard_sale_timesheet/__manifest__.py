# Part of Odoo. See LICENSE file for full copyright and licensing details.
{
    'name': "Timesheets Dashboard",
    'category': 'Productivity/Dashboard',
    'summary': 'Track billable and non-billable time in a Timesheets dashboard',
    'description': """
Adds a Timesheets dashboard with billable and non-billable time, billing rate, and top employees, projects and tasks.
    """,
    'depends': ['spreadsheet_dashboard', 'sale_timesheet'],
    'data': [
        "data/dashboards.xml",
    ],
    'auto_install': ['sale_timesheet'],
    'author': 'Odoo S.A.',
    'license': 'LGPL-3',
}
