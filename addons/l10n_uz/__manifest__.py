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
        'base_vat',
    ],
    'auto_install': ['account'],
    'demo': [
        'demo/demo_company.xml'
    ],
    'data': [
        'data/account.account.tag.csv',
        'views/res_company_views.xml',
        'views/res_partner_views.xml',
        'views/report_invoice.xml',
        'views/report_templates.xml',
    ],
    'installable': True,
    'author': 'Odoo S.A.',
    'license': 'LGPL-3',
}
