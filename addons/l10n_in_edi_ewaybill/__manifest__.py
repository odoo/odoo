# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.
{
    "name": """Indian - E-waybill""",
    "version": "1.03.00",
    "icon": "/l10n_in/static/description/icon.png",
    "category": "Accounting/Localizations/EDI",
    "depends": [
        "l10n_in_edi",
    ],
    "description": """
Indian - E-waybill
==================
Generate e-way bills for the movement of goods from invoices, credit notes and vendor bills
through a GST Suvidha Provider (GSP).

- Generate the e-way bill from the IRN when the invoice has one, otherwise directly.
- Cancel the e-way bill on the portal.
- Print the e-way bill number and validity date on the invoice PDF.

Set the API credentials in Accounting > Configuration > Settings > Indian Electronic WayBill.
""",
    "website": "https://www.odoo.com/documentation/16.0/applications/finance/fiscal_localizations/india.html#india-e-waybill",
    "data": [
        "security/ir.model.access.csv",
        "data/account_edi_data.xml",
        "data/ewaybill_type_data.xml",
        "views/account_move_views.xml",
        "views/edi_pdf_report.xml",
        "views/res_config_settings_views.xml",
    ],
    "demo": [
        "demo/demo_company.xml",
        "demo/res_partner_demo.xml",
        "demo/account_invoice_demo.xml",
    ],
    "installable": True,
    # not applicable when company is related to service industry so auto install is False
    "auto_install": False,
    "license": "LGPL-3",
}
