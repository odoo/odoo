# Part of Odoo. See LICENSE file for full copyright and licensing details.
{
    'name': 'Indonesian - Accounting',
    'icon': '/account/static/description/l10n.png',
    'countries': ['id'],
    'version': '1.3',
    'category': 'Accounting/Localizations/Account Charts',
    'description': """
This is the latest Indonesian Odoo localisation necessary to run Odoo accounting for SMEs with:
=================================================================================================
    - generic Indonesian chart of accounts
    - tax structure""",
    'author': 'vitraining.com',
    'website': 'https://www.odoo.com/documentation/latest/applications/finance/fiscal_localizations/indonesia.html',
    'depends': [
        'account',
    ],
    'auto_install': ['account'],
    'data': [
        'data/account.account.tag.csv',
        'data/account_tax_report_data.xml',
        'data/ir_cron.xml',
        'views/account_move_views.xml',
        'views/account_portal_templates.xml',
        'views/res_bank.xml',
        'views/res_config_settings_views.xml',
        'views/res_partner_views.xml',
        'security/ir.access.csv',
    ],
    'assets': {
        'web.assets_frontend': [
            'l10n_id/static/src/interactions/**/*',
        ],
    },
    'demo': [
        'demo/demo_company.xml',
    ],
    'post_init_hook': 'post_init',
    'license': 'LGPL-3',
}
