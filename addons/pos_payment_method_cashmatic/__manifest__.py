{
    "name": "PoS Cashmatic",
    "category": "Sales/Point of Sale",
    "summary": "Integrate your PoS with a Cashmatic cash machine",
    "depends": ["pos_payment_method"],
    "data": [
        "views/electronic_payment_views.xml",
    ],
    "assets": {
        "point_of_sale.payment_terminals": [
            "pos_payment_method_cashmatic/static/src/payment_method_cashmatic.js",
        ],
        "web.assets_unit_tests": [
            "pos_payment_method_cashmatic/static/tests/**/*",
            "pos_payment_method_cashmatic/static/src/payment_method_cashmatic.js",
        ],
    },
    "author": "Odoo S.A.",
    "license": "LGPL-3",
}
