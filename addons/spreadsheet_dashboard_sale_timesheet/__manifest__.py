# Part of Odoo. See LICENSE file for full copyright and licensing details.
{
    'name': "Spreadsheet dashboard for time sheets",
    'category': 'Productivity/Dashboard',
    'summary': 'Spreadsheet',
    'description': 'Spreadsheet',
    'depends': ['spreadsheet_dashboard', 'sale_timesheet', 'spreadsheet_dashboard_sale_project'],
    'data': [
        "data/dashboards.xml",
        "data/project_profitability_dashboard.xml",
    ],
    'auto_install': ['sale_timesheet'],
    'author': 'Odoo S.A.',
    'license': 'LGPL-3',
}
