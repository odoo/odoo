{
    'name': 'Uzbekistan - Accounting',
    'icon': '/account/static/description/l10n.png',
    'countries': ['uz'],
    'description': """
Uzbekistan Accounting: Chart of Account.
========================================

Uzbekistan accounting chart and localization.
  """,
    'category': 'Accounting/Localizations/Account Charts',
    'depends': [
        'account',
    ],
    'auto_install': ['account'],
    'demo': [
        'demo/demo_company.xml'
    ],
    'data': [
        'data/account.account.tag.csv',
        'data/ir_config_parameter_data.xml',
        'data/tax_report_vat_12.xml',
        'data/tax_report_vat_6.xml',
        'data/tax_report_turnover.xml',
        'views/report_invoice.xml',
    ],
    'author': 'Odoo S.A.',
    'license': 'LGPL-3',
}
