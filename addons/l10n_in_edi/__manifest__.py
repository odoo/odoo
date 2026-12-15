{
    'name': "Indian - E-invoicing",
    'version': "1.03.00",
    'countries': ['in'],
    'category': "Accounting/Localizations/EDI",
    'depends': [
        "l10n_in",
    ],
    'description': """
Indian - E-invoicing
====================
Send invoices, credit notes and debit notes to the Indian Invoice Registration Portal (IRP)
through a GST Suvidha Provider (GSP).

- Get the IRN and print it with the signed QR code on the invoice PDF.
- Cancel the IRN on the portal when cancelling a sent invoice.
- Check the company, partner and line data before sending.

Set the API credentials in Accounting > Configuration > Settings > Indian Integration > E-Invoicing.
""",
    'website': "https://www.odoo.com/documentation/latest/applications/finance/fiscal_localizations/india.html#india-e-invoicing",
    'data': [
        'views/account_move_views.xml',
        'views/edi_pdf_report.xml',
        'views/res_config_settings_views.xml',
        'views/account_journal_dashboard_views.xml',
        'wizard/l10n_in_edi_cancel_views.xml',
        'security/ir.access.csv',
    ],
    'demo': [
        "demo/demo_company.xml",
    ],
    'author': "Odoo S.A.",
    'license': "LGPL-3",
}
