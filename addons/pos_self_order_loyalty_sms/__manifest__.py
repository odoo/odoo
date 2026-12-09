# Part of Odoo. See LICENSE file for full copyright and licensing details.

{
    'name': 'POS Self Order Loyalty SMS',
    'category': 'Sales/Point Of Sale',
    'summary': 'Lets self-order customers identify with their phone number, the code being sent by SMS.',
    'depends': ['pos_self_order_loyalty', 'pos_self_order_sms'],
    'data': [
        'data/sms_template_data.xml',
    ],
    'assets': {
        'pos_self_order.assets': [
            'pos_self_order_loyalty_sms/static/src/**/*',
        ],
    },
    'author': 'Odoo S.A.',
    'license': 'LGPL-3',
    'auto_install': True,
}
