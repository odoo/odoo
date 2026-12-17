{
    'name': 'United Arab Emirates - UBL PINT eCommerce',
    'category': 'Accounting/Localizations/EDI',
    'description': """
    Bridge between the UAE PINT e-invoicing and eCommerce:
    - Invoices of website orders are supplies through e-commerce.
    - A website customer with a TRN or TIN gets a tax invoice, one without a simplified invoice.
    - The checkout address form explains how to get an e-invoice and accepts a TRN or a TIN.
    """,
    'depends': ['l10n_ae_ubl_pint', 'website_sale'],
    'data': [
        'views/templates.xml',
    ],
    'assets': {
        'web.assets_frontend': [
            'l10n_ae_ubl_pint_website_sale/static/src/**/*',
        ],
    },
    'auto_install': True,
    'license': 'LGPL-3',
}
