# Part of Odoo. See LICENSE file for full copyright and licensing details.
{
    'name': 'Argentinean - Point of Sale with AR Doc',
    'category': 'Accounting/Localizations/Point of Sale',
    'description': """
This module brings the technical requirement for the Argentinean regulation.
Install this if you are using the Point of Sale app in Argentina.
    """,
    'depends': [
        'l10n_ar',
        'point_of_sale',
    ],
    'data': [
        'views/res_partner_views.xml',
        'views/templates.xml',
    ],
    'assets': {
        'point_of_sale._assets_pos': [
            'l10n_ar_pos/static/src/**/*'
        ],
        'web.assets_unit_tests': [
            'l10n_ar_pos/static/tests/unit/**/*',
        ],
    },
    'auto_install': True,
    'author': 'Odoo S.A.',
    'license': 'LGPL-3',
}
