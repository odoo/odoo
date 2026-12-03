{
    "name": "POS Self Order Bancontact Pay bridge",
    "category": "Sales/Point of Sale",
    "sequence": 101,
    "summary": "Additional integrations for Bancontact Pay in the Self Order kiosk.",
    "auto_install": True,
    "depends": ["pos_self_order", "pos_payment_method_bancontact_pay"],
    "assets": {
        "pos_self_order.assets": [
            "pos_self_order_bancontact_pay/static/src/app/self_order/**/*",
        ],
    },
    "author": "Odoo S.A.",
    "license": "LGPL-3",
}
