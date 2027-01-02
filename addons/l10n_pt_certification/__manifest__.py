# Part of Odoo. See LICENSE file for full copyright and licensing details.
{
    'name': 'Portugal - Accounting (Certification)',
    'website': 'https://www.odoo.com/documentation/master/applications/finance/fiscal_localizations.html',
    'icon': '/account/static/description/l10n.png',
    'category': 'Accounting/Localizations/Account Charts',
    'description': """
Portuguese certified invoicing
==============================
Implements the requirements for certified invoicing software (Portaria 363/2010):

- AT series: documents are issued in series registered with the tax authority (AT).
- Digital signature: documents are signed when they are issued, and their key data can no longer change.
- QR code and ATCUD printed on issued documents.
- Hash integrity report, based on the signatures.
    """,
    'depends': ['l10n_pt'],
    'auto_install': ['l10n_pt'],
    'data': [
        'security/ir.model.access.csv',
        'security/l10n_pt_security.xml',
        'data/res_partner_data.xml',
        'report/l10n_pt_hash_integrity_templates.xml',
        'wizard/account_move_reversal_views.xml',
        'wizard/account_payment_register_views.xml',
        'wizard/l10n_pt_cancel_wizard_views.xml',
        'wizard/l10n_pt_reprint_reason_views.xml',
        'views/account_journal_views.xml',
        'views/account_move_views.xml',
        'views/account_payment_views.xml',
        'views/account_tax_views.xml',
        'views/l10n_pt_at_series_views.xml',
        'views/product_views.xml',
        'views/report_invoice.xml',
        'views/report_payment_receipt_templates.xml',
        'views/report_template.xml',
        'views/res_config_settings_views.xml',
    ],
    'demo': [
        'demo/ir_config_parameter_data.xml',
        'demo/account_demo.xml',
    ],
    'pre_init_hook': '_pre_init_hook',
    'post_init_hook': '_post_init_hook',
    'author': 'Odoo S.A.',
    'license': 'LGPL-3',
}
