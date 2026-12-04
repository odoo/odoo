{
    'name': 'POS Pine Labs',
    'category': 'Sales/Point of Sale',
    'sequence': 6,
    'summary': 'Integrate your POS with Pine Labs payment terminals',
    'description': """
Allow Pine Labs POS payments
==============================

This module is available only for companies that use INR currency.
It enables customers to pay for their orders using debit/credit cards and UPI through Pine Labs POS terminals.
A Pine Labs merchant account is required to process transactions.
Features include:

* Quick payments by swiping, scanning, or tapping your credit/debit card or UPI QR code at the payment terminal.
* Supported cards: Visa, MasterCard, RuPay.
    """,
    'data': [
        'views/pos_payment_views.xml',
        'views/pos_payment_method_views.xml',
    ],
    'depends': ['point_of_sale'],
    'assets': {
        'point_of_sale._assets_pos': [
            'pos_pine_labs/static/src/**/*',
        ],
<<<<<<< a6982c92bd7f2371de5d321abb2f8308a0524a13
        'web.assets_unit_tests': [
            'pos_pine_labs/static/tests/unit/data/**/*',
        ],
||||||| aed5117e111c4dfd64a1265a6b73a0800006049d
=======
        'web.assets_unit_tests': [
            'pos_pine_labs/static/tests/unit/**/*',
        ],
>>>>>>> 7532b3480063feb38d771873d74ae37f30bf16a5
    },
    'author': 'Odoo S.A.',
    'license': 'LGPL-3',
}
