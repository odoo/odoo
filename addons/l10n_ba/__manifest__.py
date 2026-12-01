# Part of Odoo. See LICENSE file for full copyright and licensing details.
{
    'name': 'Bosnia and Herzegovina - Accounting',
    'website': 'https://www.odoo.com/documentation/latest/applications/finance/fiscal_localizations.html',
    'icon': '/account/static/description/l10n.png',
    'countries': ['ba'],
    'category': 'Accounting/Localizations/Account Charts',
    'description': """
Base module of the Bosnian and Herzegovinian localization: charts of accounts, taxes, fiscal positions and VAT return.

The chart of accounts of the Federation of Bosnia and Herzegovina is based on the "Pravilnik o kontnom okviru i
sadržaju konta za privredna društva" (Službene novine Federacije BiH 81/21).
The chart of accounts of Republika Srpska is based on the "Pravilnik o kontnom okviru i sadržini računa u kontnom
okviru za privredna društva, druga pravna lica i preduzetnike" (Službeni glasnik Republike Srpske 104/21, 59/22).
    """,
    'author': 'Odoo S.A.',
    'depends': [
        'account',
    ],
    'auto_install': ['account'],
    'data': [
        'data/account_tax_report_data.xml',
    ],
    'demo': [
        'demo/demo_company.xml',
    ],
    'license': 'LGPL-3',
}
