{
    "name": "Botswana - Accounting",
    "countries": ["bw"],
    "version": "1.0.0",
    "category": "Accounting/Localizations/Account Charts",
    "author": "Odoo S.A.",
    "license": "LGPL-3",
    "description": """
This is the basic localization for Botswana:
================================================================================
    - Chart of Accounts
    - Taxes
    - VAT Return (tax report)
    - Fiscal Positions
    - Tax invoice titles
    """,
    "depends": [
        "account",
    ],
    "auto_install": ["account"],
    "data": [
        "data/account_tax_report_data.xml",
    ],
    "demo": [
        "demo/demo_company.xml",
    ],
}
