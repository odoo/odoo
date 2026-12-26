{
    'name': 'Project Profitability Dashboard - Purchase + Timesheet',
    'summary': 'Project profitability dashboard combining: purchase, timesheet',
    'category': 'Productivity/Dashboard',
    'depends': ['spreadsheet_dashboard_sale_project_purchase', 'spreadsheet_dashboard_sale_timesheet'],
    'data': [
        'data/dashboards.xml',
    ],
    'auto_install': ['spreadsheet_dashboard_sale_project_purchase', 'spreadsheet_dashboard_sale_timesheet'],
    'author': 'Odoo S.A.',
    'license': 'LGPL-3',
}
