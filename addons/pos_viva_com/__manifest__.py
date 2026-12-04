{
    'name': 'PoS Viva.com app-to-app',
    'category': 'Sales/Point of Sale',
    'sequence': 7,
    'summary': 'Support app-to-app payments for Viva.com in the PoS',
    'depends': ['point_of_sale', 'pos_payment_method_viva_com'],
    'auto_install': True,
    'assets': {
        'point_of_sale._assets_pos': [
            'pos_viva_com/static/src/**/*',
        ],
        'web.assets_tests': [
            'pos_viva_com/static/tests/tours/**/*',
        ],
        'web.assets_unit_tests': [
            'pos_viva_com/static/tests/unit/**/*',
        ],
    },
    'author': 'Odoo S.A.',
    'license': 'LGPL-3',
}
