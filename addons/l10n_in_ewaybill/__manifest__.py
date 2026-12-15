# Part of Odoo. See LICENSE file for full copyright and licensing details.

{
    'name': """Indian - E-waybill""",
    'countries': ['in'],
    'version': '2.0',
    'category': 'Accounting/Localizations',
    'depends': [
        'l10n_in',
    ],
    'description': """
Indian - E-waybill
==================
Generate e-way bills for the movement of goods from invoices, credit notes and vendor bills
through a GST Suvidha Provider (GSP).

- Generate the e-way bill directly, or from the IRN with the "Indian - E-waybill thru IRN" module.
- Cancel the e-way bill on the portal.
- Print the e-way bill number and validity date on the invoice PDF.

Set the API credentials in Accounting > Configuration > Settings > Indian Integration > E-Way bill.
""",
    'website': "https://www.odoo.com/documentation/19.0/applications/finance/fiscal_localizations/india.html#india-e-waybill",
    'data': [
        'security/ir.model.access.csv',
        'security/ir_rules.xml',
        'data/ewaybill_type_data.xml',
        'views/l10n_in_ewaybill_views.xml',
        'views/account_move_views.xml',
        'views/edi_pdf_report.xml',
        'views/res_config_settings_views.xml',
        'wizard/l10n_in_ewaybill_cancel_views.xml',
        'report/ewaybill_report_views.xml',
        'report/ewaybill_report.xml',
    ],
    'demo': [
        'demo/demo_company.xml',
    ],
    'installable': True,
    # not auto_install because the company can be related to the service industry
    'author': 'Odoo S.A.',
    'license': 'LGPL-3',
}
