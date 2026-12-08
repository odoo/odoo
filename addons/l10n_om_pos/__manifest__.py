# Part of Odoo. See LICENSE file for full copyright and licensing details.
{
    'name': 'Oman - Point of Sale',
    'category': 'Accounting/Localizations/Point of Sale',
    'description': """
Oman POS Localization
=====================
Receipts of VAT registered companies are titled "Simplified Tax Invoice" when the
supplies, excluding tax, are below OMR 500, and "Tax Invoice" otherwise.
    """,
    'countries': ['om'],
    'license': 'LGPL-3',
    'depends': [
        'point_of_sale',
        'l10n_om',
    ],
    'assets': {
        'point_of_sale._assets_pos': [
            'l10n_om_pos/static/src/**/*',
        ],
    },
    'auto_install': True,
}
