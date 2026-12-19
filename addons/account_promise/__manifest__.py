{
    "name": "Accounting Promises",
    "summary": "Manage Customer Payment Promises",
    "description": """
    Track customer promises to pay outstanding invoices.
    """,
    "version": "19.0.1.0.0",
    "depends": ["account"],
    "data": [
        "security/account_promise_security.xml",
        "security/ir.model.access.csv",
        "security/account_promise_rules.xml",
        "data/ir_cron.xml",
        "wizard/account_payment_promise_wizard.xml",
        "views/account_payment_promise.xml",
        "views/account_move_view.xml",
        "views/res_partner_view.xml",
        "views/res_config_settings_views.xml",
        "views/account_move_promise_menu.xml",
    ],
    "author": "Smit Patel",
    "installable": True,
    "license": "LGPL-3",
}
