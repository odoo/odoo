{
    "name": "PoS Safaricom",
    "category": "Sales/Point of Sale",
    "summary": "Integrate your PoS with the Safaricom Payment Provider",
    "depends": ["pos_payment_method"],
    "data": [
        "views/electronic_payment_views.xml",
        "security/ir.access.csv",
    ],
    "assets": {
        "point_of_sale.payment_terminals": [
            "pos_payment_method_safaricom/static/src/payment_method_safaricom.js",
            "pos_payment_method_safaricom/static/src/components/*/**",
        ],
        "web.assets_unit_tests": [
            "pos_payment_method_safaricom/static/src/payment_method_safaricom.js",
            "pos_payment_method_safaricom/static/src/components/*/**",
            "pos_payment_method_safaricom/static/tests/*.js",
        ],
    },
    "author": "Odoo S.A.",
    "license": "LGPL-3",
}
