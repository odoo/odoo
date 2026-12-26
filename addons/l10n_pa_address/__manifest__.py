# Part of Odoo. See LICENSE file for full copyright and licensing details.
{
    'name': 'Panama - Poblados and Barrios',
    'icon': '/account/static/description/l10n.png',
    'countries': ['pa'],
    'description': """
Poblados and barrios for Panamanian addresses.

Poblados (populated places) and barrios (neighborhoods) of the official
administrative division (INEC/DGI), each identified by its DGI code and
selectable on partner and company addresses below the corregimiento.
    """,
    'author': 'Odoo S.A.',
    'category': 'Accounting/Localizations',
    'depends': [
        'l10n_pa',
    ],
    'data': [
        'security/ir.access.csv',
        'views/res_city_corregimiento_poblado_views.xml',
        'views/res_city_corregimiento_poblado_barrio_views.xml',
        'views/res_partner_views.xml',
        'views/res_company_views.xml',
        'data/l10n_pa.res.city.corregimiento.poblado.csv',
        'data/l10n_pa.res.city.corregimiento.poblado.barrio.csv',
    ],
    'license': 'LGPL-3',
}
