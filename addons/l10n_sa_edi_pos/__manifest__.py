# Part of Odoo. See LICENSE file for full copyright and licensing details.

{
    'name': 'Saudi Arabia - E-invoicing (Simplified)',
    'countries': ['sa'],
    'version': '0.2',
    'depends': [
        'l10n_sa_pos',
        'l10n_sa_edi',
    ],
    'summary': """
        ZATCA E-Invoicing, support for PoS
    """,
    'description': """
E-invoice implementation for Saudi Arabia; Integration with ZATCA (POS)
    """,
    'category': 'Accounting/Localizations/EDI',
    'license': 'LGPL-3',
    'assets': {
        'point_of_sale._assets_pos': [
<<<<<<< 089ea3e3188ca030945a33043bb1f94867ff88dd
            'l10n_sa_edi_pos/static/src/**/*',
        ],
        'web.assets_tests': [
            'l10n_sa_edi_pos/static/tests/tours/**/*',
||||||| 3aea9b0f8463621fef5543c437c96de0abe5edf4
            'l10n_sa_edi_pos/static/src/overrides/**/*.js',
=======
            'l10n_sa_edi_pos/static/src/**/*',
>>>>>>> ddc4d93dc4cdff2ff4b7c753302cb1ccef9de17d
        ],
    }
}
