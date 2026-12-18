# Part of Odoo. See LICENSE file for full copyright and licensing details.
{
    'name': "Projects from Sales Orders",
    'summary': 'Create projects and tasks automatically from confirmed sales orders',
    'description': """
Generates a project and/or task when a sales order with service products is confirmed, and links sales, invoices and margins to the project.
    """,
    'category': 'Sales/Sales',
    'depends': ['sale_management', 'sale_service', 'project_account'],
    'auto_install': ['sale_management', 'project_account'],
    'data': [
        'views/product_views.xml',
        'views/project_task_views.xml',
        'views/sale_order_line_views.xml',
        'views/sale_order_views.xml',
        'views/sale_project_portal_templates.xml',
        'views/project_update_template.xml',
        'views/project_sharing_views.xml',
        'views/project_views.xml',
        'views/project_task_type_views.xml',
        'data/sale_project_data.xml',
        'wizard/project_template_create_wizard.xml',
        'report/account_analytic_line_views.xml',
        'report/sale_report_views.xml',
        'views/project_menus.xml',
    ],
    'demo': [
        'data/sale_project_demo.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'sale_project/static/src/fields/**/*',
            'sale_project/static/src/core/**/*',
            'sale_project/static/src/views/**/*',
        ],
        'web.assets_tests': [
            'sale_project/static/tests/tours/**/*',
        ],
        'web.assets_unit_tests': [
            'sale_project/static/tests/*',
        ],
    },
    'post_init_hook': '_set_allow_billable_in_project',
    'uninstall_hook': 'uninstall_hook',
    'author': 'Odoo S.A.',
    'license': 'LGPL-3',
}
