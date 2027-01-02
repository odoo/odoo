# Part of Odoo. See LICENSE file for full copyright and licensing details.
{
    'name': 'Panama - Postal Codes',
    'icon': '/account/static/description/l10n.png',
    'countries': ['pa'],
    'description': """
Postal codes for Panamanian addresses.

The postal codes of the Sistema de Códigos Postales (Correos de Panamá/COTEL)
encode a cell of a geographic grid, not an administrative division. The code
of a partner or company address is decoded to its coordinates and resolved to
its corregimiento, poblado and barrio, filling in the address. The lookup runs
offline against the boundaries of the official geodata shipped with this
module.
    """,
    'author': 'Odoo S.A.',
    'category': 'Accounting/Localizations',
    'depends': [
        'l10n_pa_address',
    ],
    'data': [
        'data/l10n_pa.res.city.corregimiento.csv',
        'data/l10n_pa.res.city.corregimiento.poblado.csv',
        'data/l10n_pa.res.city.corregimiento.poblado.barrio.csv',
    ],
    'license': 'LGPL-3',
}
