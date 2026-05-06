# Part of Odoo. See LICENSE file for full copyright and licensing details.
{
    'name': 'POS Razorpay',
    'category': 'Sales/Point of Sale',
    'sequence': 6,
    'summary': 'Integrate your POS with a Razorpay payment terminal',
    'description': """
Allow Razorpay POS payments
==============================

This module allows customers to pay for their orders with debit/credit
cards and UPI. The transactions are processed by Razorpay POS. A Razorpay merchant account is necessary. It allows the
following:

* Fast payment by just swiping/scanning a credit/debit card or a QR code while on the payment screen
* Supported cards: Visa, MasterCard, Rupay, UPI
    """,
    'data': [
        'views/pos_payment_method_views.xml',
    ],
    'depends': ['point_of_sale'],
    'assets': {
        'point_of_sale._assets_pos': [
            'pos_razorpay/static/src/**/*',
        ],
<<<<<<< ad1b5696e9e58684ed84439a8eabc6431db7c7c3
        'web.assets_unit_tests': [
            'pos_razorpay/static/tests/unit/**/*'
        ],
||||||| 46e688e2cf4f03cbe459ea483dd46c46705076fa
        'web.assets_tests': [
            'pos_razorpay/static/tests/tours/**/*',
        ],
        'web.assets_unit_tests': [
            'pos_razorpay/static/tests/unit/data/**/*'
        ],
=======
        'web.assets_tests': [
            'pos_razorpay/static/tests/tours/**/*',
        ],
>>>>>>> 9d9bb9cfaa7ceaf88df357cbf60b0f77291d87e4
    },
    'author': 'Odoo S.A.',
    'license': 'LGPL-3',
}
