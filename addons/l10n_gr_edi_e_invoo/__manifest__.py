# Part of Odoo. See LICENSE file for full copyright and licensing details.

{
    'name': 'Greece - myDATA E-invoicing through e-invoo',
    'author': 'Odoo',
    'category': 'Accounting/Localizations/EDI',
    'depends': [
        'l10n_gr_edi',
    ],
    'data': [
        'data/config_parameter.xml',
        'views/account_move_views.xml',
        'views/report_invoice.xml',
        'views/res_company_views.xml',
        'views/res_config_settings_views.xml',
    ],
    'auto_install': ['l10n_gr_edi'],
    'license': 'LGPL-3',
}
