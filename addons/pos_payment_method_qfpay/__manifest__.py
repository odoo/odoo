{
    "name": "PoS QFPay",
    "category": "Sales/Point of Sale",
    "sequence": 7,
    "summary": "Integrate your PoS with a QFPay payment terminal",
    "depends": ["pos_payment_method"],
    "data": [
        "views/electronic_payment_views.xml",
    ],
    "assets": {
        "point_of_sale.payment_terminals": [
            "pos_payment_method_qfpay/static/src/payment_method_qfpay.js",
        ],
        "web.assets_unit_tests": [
            "pos_payment_method_qfpay/static/src/payment_method_qfpay.js",
            "pos_payment_method_qfpay/static/tests/*",
        ],
    },
    "author": "Odoo S.A.",
    "license": "LGPL-3",
}
