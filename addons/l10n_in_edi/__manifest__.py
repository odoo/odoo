# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.
{
    "name": """Indian - E-invoicing""",
    "version": "1.03.00",
    "icon": "/l10n_in/static/description/icon.png",
    "category": "Accounting/Localizations/EDI",
    "depends": [
        "account_edi",
        "l10n_in",
        "iap",
    ],
    "description": """
Indian - E-invoicing
====================
Send invoices, credit notes and debit notes to the Indian Invoice Registration Portal (IRP)
through a GST Suvidha Provider (GSP).

- Get the IRN and print it with the signed QR code on the invoice PDF.
- Cancel the IRN on the portal when cancelling a sent invoice.
- Check the company, partner and line data before sending.

Set the API credentials in Accounting > Configuration > Settings > Indian Electronic Invoicing.
""",
    "website": "https://www.odoo.com/documentation/16.0/applications/finance/fiscal_localizations/india.html#india-e-invoicing",
    "data": [
        "data/account_edi_data.xml",
        "views/res_config_settings_views.xml",
        "views/edi_pdf_report.xml",
        "views/account_move_views.xml",
    ],
    "demo": [
        "demo/demo_company.xml",
    ],
    "installable": True,
    # only applicable for taxpayers turnover higher than Rs.50 crore so auto_install is False
    "license": "LGPL-3",
}
