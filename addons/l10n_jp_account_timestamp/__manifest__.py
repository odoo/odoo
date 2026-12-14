# Part of Odoo. See LICENSE file for full copyright and licensing details.
{
    'name': 'Japan - E-Bookkeeping Act Timestamps',
    'category': 'Accounting/Localizations',
    'summary': 'Preserve and timestamp accounting documents under the Japanese Electronic Bookkeeping Act',
    'description': 'Preserve scanned and electronic accounting documents with their replacements, and timestamp them through IAP.',
    'depends': [
        'account',
        'iap',
        'l10n_jp',
    ],
    'data': [
        'security/ir.access.csv',
        'data/iap_service_data.xml',
        'data/ir_cron_data.xml',
        'views/l10n_jp_account_document_version_views.xml',
        'views/account_move_views.xml',
        'views/res_config_settings_views.xml',
    ],
    'author': 'Odoo S.A.',
    'license': 'LGPL-3',
}
