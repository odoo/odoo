# Part of Odoo. See LICENSE file for full copyright and licensing details.
{
    "name": "Taiwan - E-invoicing",
    "countries": ["tw"],
    'icon': '/account/static/description/l10n.png',
    "category": "Accounting/Localizations/EDI",
    "summary": """E-invoicing using ECpay""",
    "description": """
Taiwan - E-invoicing
=====================
This module allows the user to send their invoices to the Ecpay system.
""",
    'author': 'Odoo S.A.',
    "license": "LGPL-3",
    "depends": ["l10n_tw"],
    "data": [
        "views/res_config_setting_view.xml",
        "views/account_tax.xml",
        "views/account_move_view.xml",
        "views/account_move_reversal_view.xml",
        "views/l10n_tw_edi_invoice_cancel_view.xml",
        "views/l10n_tw_edi_invoice_print_view.xml",
        "views/portal_address_templates.xml",
        "views/res_partner_view.xml",
        'security/ir.access.csv',
    ],
    "assets": {
        "web.assets_frontend": [
            "l10n_tw_edi_ecpay/static/src/interactions/**/*",
        ],
    },
    "uninstall_hook": "uninstall_hook",
}
