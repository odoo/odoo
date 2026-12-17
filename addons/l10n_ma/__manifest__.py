# Part of Odoo. See LICENSE file for full copyright and licensing details.

{
    'name': 'Morocco - Accounting',
    'version': '1.2',
    'icon': '/account/static/description/l10n.png',
    'countries': ['ma'],
    'author': 'Odoo S.A.',
    'category': 'Accounting/Localizations/Account Charts',
    'description': """
This is the base module to manage the accounting chart for Morocco.

This module has been built with the help of Caudigef.
""",
    'depends': [
        'base',
        'account',
        'l10n_account_withholding_tax',
    ],
    'auto_install': ['account'],
    'data': [
        'data/account_tax_report_data.xml',
        'data/account_tax_report_withholding_data.xml',
        'views/portal_address_templates.xml',
        'views/res_config_settings_views.xml',
        'views/res_partner_views.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'l10n_ma/static/src/components/**/*',
        ],
    },
    'demo': [
        'demo/demo_company.xml',
    ],
    'license': 'LGPL-3',
}
