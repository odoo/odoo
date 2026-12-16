{
    "name": "PoS SumUp",
    "category": "Sales/Point of Sale",
    "sequence": 7,
    "summary": "Integrate your PoS with a SumUp payment terminal",
    "depends": ["pos_payment_method"],
    "data": [
        "security/ir.access.csv",
        "views/electronic_payment_views.xml",
        "wizard/pos_sumup_reader_wizard_views.xml",
    ],
    "assets": {
        "point_of_sale.payment_terminals": [
            "pos_payment_method_sumup/static/src/payment_method_sumup.js",
        ],
    },
    "author": "Odoo S.A.",
    "license": "LGPL-3",
}
