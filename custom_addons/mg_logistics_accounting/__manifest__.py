{
    'author': 'MG Logistics',
    'name': 'MG Logistics Accounting',
    'version': '19.0.1.0.0',
    'category': 'Accounting/Accounting',
    'summary': 'Logistics dimensions on standard accounting and posted profitability',
    'license': 'LGPL-3',
    'depends': ['mg_shipment', 'mg_voyage', 'mg_land_transport', 'account',
                'sale_management', 'purchase_stock', 'analytic'],
    'data': ['security/ir.model.access.csv', 'views/accounting_views.xml'],
    'installable': True,
    'application': False,
}
