# Part of Odoo. See LICENSE file for full copyright and licensing details.

{
    'name': "POS - HR",
    'category': "Sales/Point of Sale",
    'summary': 'Link module between Point of Sale and HR',

    'description': """
This module allows Employees (and not users) to log in to the Point of Sale application using a barcode, a PIN number or both.
The actual till still requires one user but an unlimited number of employees can log on to that till and process sales.
    """,

    'depends': ['point_of_sale', 'hr'],

    'data': [
        'views/pos_config.xml',
        'views/pos_order_view.xml',
        'views/pos_payment_view.xml',
        'views/pos_order_report_view.xml',
        'views/res_config_settings_views.xml',
        'views/point_of_sale_dashboard.xml',
        'views/pos_session_view.xml',
        'report/pos_report_pdf_templates.xml',
    ],
    'auto_install': True,
    'assets': {
        'web.assets_backend': [
            'pos_hr/static/src/pos_reports/**/*',
        ],
        'point_of_sale._assets_pos': [
            'pos_hr/static/src/**/*',
            ('remove', 'pos_hr/static/src/pos_reports/**/*'),
        ],
        'web.assets_tests': [
            'pos_hr/static/tests/tours/**/*',
        ],
        'web.assets_unit_tests_setup': [
            'pos_hr/static/src/pos_reports/**/*',
        ],
        'web.assets_unit_tests': [
            'pos_hr/static/tests/unit/**/*',
        ],
    },
    'author': 'Odoo S.A.',
    'license': 'LGPL-3',
    'uninstall_hook': 'uninstall_hook',
}
