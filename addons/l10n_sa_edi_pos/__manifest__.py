# Part of Odoo. See LICENSE file for full copyright and licensing details.

{
    'name': 'Saudi Arabia - E-invoicing (Simplified)',
    'author': 'Odoo S.A.',
    'countries': ['sa'],
    'version': '0.2',
    'depends': [
        'l10n_sa_pos',
        'l10n_sa_edi',
    ],
    'data': [
        'receipt/pos_receipt_common.xml',
        'receipt/pos_order_receipt.xml',
    ],
    'summary': "ZATCA E-Invoicing, support for PoS",
    'description': """
E-invoice implementation for Saudi Arabia; Integration with ZATCA (POS)
    """,
    'category': 'Accounting/Localizations/EDI',
    'license': 'LGPL-3',
    'assets': {
        'point_of_sale._assets_pos': [
            'l10n_sa_edi_pos/static/src/**/*',
        ],
        'web.assets_tests': [
            'l10n_sa_edi_pos/static/tests/tours/**/*',
        ],
        'web.assets_unit_tests': [
            'l10n_sa_edi_pos/static/tests/unit/**/*',
        ],
    }
}
