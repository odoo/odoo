{
    'name': "Republic of Korea - Accounting",
    'icon': '/account/static/description/l10n.png',
    'countries': ['kr'],
    'category': 'Accounting/Localizations/Account Charts',
    'description': """
Accounting Module for the Republic of Korea
===========================================
This provides a base chart of accounts and taxes template for use in Odoo.
    """,
    'depends': [
        'account',
        'l10n_account_withholding_tax',
    ],
    'auto_install': ['account'],
    'data': [
        'data/account.account.tag.csv',
        'data/res_country_data.xml',
        'data/general_tax_report.xml',
        'data/simplified_tax_report.xml',
        'views/res_partner_views.xml',
        'views/account_move_views.xml',
        'views/res_config_settings_views.xml',
    ],
    'demo': [
        'demo/demo_company.xml',
    ],
    'author': 'Odoo S.A.',
    'license': 'LGPL-3',
}
