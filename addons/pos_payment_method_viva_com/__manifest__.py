{
    "name": "PoS Viva.com",
    "category": "Sales/Point of Sale",
    "sequence": 7,
    "summary": "Integrate your PoS with a Viva.com payment terminal",
    "depends": ["pos_payment_method"],
    "data": [
        "security/ir.access.csv",
        "views/electronic_payment_views.xml",
        "wizard/pos_viva_terminal_wizard_views.xml",
    ],
    "assets": {
        "point_of_sale.payment_terminals": [
            "pos_payment_method_viva_com/static/src/payment_method_viva.js",
        ],
    },
    "author": "Odoo S.A.",
    "license": "LGPL-3",
}
