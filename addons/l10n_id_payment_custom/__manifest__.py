# Part of Odoo. See LICENSE file for full copyright and licensing details.

{
    'name': "Indonesia - Wire Transfer QRIS",
    'category': 'Accounting/Localizations',
    'summary': "Pay online by scanning a QRIS QR code.",
    'description': " ",
    'depends': ['account_payment', 'l10n_id', 'payment_custom'],
    'auto_install': True,
    'data': [
        'data/ir_cron.xml',
        'data/payment_method_data.xml',
        'views/payment_custom_templates.xml',
        'views/payment_provider_views.xml',
    ],
    'post_init_hook': 'post_init_hook',
    'uninstall_hook': 'uninstall_hook',
    'assets': {
        'web.assets_frontend': [
            'l10n_id_payment_custom/static/src/interactions/**/*',
        ],
        'web.assets_unit_tests_setup': [
            'l10n_id_payment_custom/static/src/interactions/**/*',
        ],
        'web.assets_unit_tests': [
            'l10n_id_payment_custom/static/tests/**/*',
        ],
    },
    'author': 'Odoo S.A.',
    'license': 'LGPL-3',
}
