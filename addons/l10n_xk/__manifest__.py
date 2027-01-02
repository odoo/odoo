{
    'name': 'Kosovo - Accounting',
    'icon': '/account/static/description/l10n.png',
    'countries': ['xk'],
    'description': """
Accounting localization for Kosovo.
===================================

* Chart of accounts (IFRS), in English, Albanian and Serbian (Latin)
* VAT taxes at 18% and 8%, exemptions, reverse charge and farmers' flat-rate compensation
* Fiscal positions: domestic, foreign and construction reverse charge
* VAT return (form TV)
* Fiscal number and personal number of partners, fiscal number on invoices
    """,
    'category': 'Accounting/Localizations/Account Charts',
    'depends': [
        'account',
    ],
    'data': [
        'data/tax_report.xml',
        'views/report_invoice.xml',
    ],
    'demo': [
        'demo/demo_company.xml',
    ],
    'auto_install': ['account'],
    'author': 'Odoo S.A.',
    'license': 'LGPL-3',
}
