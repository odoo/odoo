# Part of Odoo. See LICENSE file for full copyright and licensing details.

{
    'name': 'Japan - Sale',
    'countries': ['jp'],
    'category': 'Accounting/Localizations',
    'author': 'Odoo S.A.',
    'depends': [
        'l10n_jp',
        'sale',
    ],
    'data': [
        'data/l10n_jp.closing.day.csv',
        'report/ir_actions_report_templates.xml',
        'security/ir.access.csv',
        'views/res_partner_views.xml',
        'views/sale_order_views.xml',
    ],
    'auto_install': True,
    'license': 'LGPL-3',
}
