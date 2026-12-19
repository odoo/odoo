# Part of Odoo. See LICENSE file for full copyright and licensing details.

{
    "name": "Payment Provider: SSLCOMMERZ",
    "category": "Accounting/Payment Providers",
    "sequence": 350,
    "summary": "A payment provider covering the Bangladeshi market.",
    "description": " ",  # Non-empty string to avoid loading the README file.
    "depends": ["payment"],
    "data": [
        "data/payment_method_data.xml",
        "data/payment_provider_data.xml",
        "views/payment_provider_views.xml",
    ],
    "pre_init_hook": "pre_init_hook",
    "post_init_hook": "post_init_hook",
    "uninstall_hook": "uninstall_hook",
    "author": "Odoo S.A.",
    "license": "LGPL-3",
}
