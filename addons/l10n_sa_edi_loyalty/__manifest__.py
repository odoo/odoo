{
    'name': 'Saudi Arabia - E-invoicing (Loyalty)',
    'category': 'Accounting/Localizations/EDI',
    'summary': "ZATCA E-Invoicing, support for gift cards and eWallets",
    'description': """
Gift card and eWallet lines are a means of payment, not an allowance: they are left out of the ZATCA e-invoice
and need no tax. An eWallet top-up line needs no tax either.
    """,
    'depends': [
        'l10n_sa_edi',
        'loyalty',
    ],
    'auto_install': True,
    'author': 'Odoo S.A.',
    'license': 'LGPL-3',
}
