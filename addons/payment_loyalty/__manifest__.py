# Part of Odoo. See LICENSE file for full copyright and licensing details.

{
    "name": "Payment Providers: Gift Card & eWallet",
    "category": "Accounting/Accounting",
    "summary": "Pay with gift cards and eWallets.",
    "description": " ",  # Non-empty string to avoid loading the README file.
    "depends": ["account_payment", "loyalty"],
    "auto_install": True,
    "data": [
        "security/ir.access.csv",
        "views/payment_loyalty_templates.xml",
        "data/payment_provider_data.xml",
        "data/payment_method_data.xml",
        "wizards/account_payment_register_views.xml",
    ],
    "assets": {
        "web.assets_frontend": ["payment_loyalty/static/src/interactions/**/*"],
        "web.assets_tests": ["payment_loyalty/static/tests/tours/**/*"],
    },
    "post_init_hook": "post_init_hook",
    "uninstall_hook": "uninstall_hook",
    "author": "Odoo S.A.",
    "license": "LGPL-3",
}
