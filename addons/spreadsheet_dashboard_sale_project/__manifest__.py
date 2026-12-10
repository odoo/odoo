{
    'name': 'Project Profitability Dashboard',
    'summary': 'Spreadsheet dashboard to follow the profitability of projects',
    'category': 'Productivity/Dashboard',
    'depends': ['spreadsheet_dashboard', 'sale_project'],
    'data': [
        'data/dashboards.xml',
        'security/ir.access.csv',
    ],
    'auto_install': ['sale_project'],
    'author': 'Odoo S.A.',
    'license': 'LGPL-3',
}
