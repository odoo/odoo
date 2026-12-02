{
    'name': 'MG Land Transport',
    'version': '19.0.1.0.0',
    'author': 'MG Logistics Suite',
    'summary': 'Transport orders, resource dispatch, split loads and proof of delivery',
    'category': 'Inventory/Logistics',
    'license': 'LGPL-3',
    'depends': ['mg_logistics_approval', 'mg_shipment', 'fleet', 'hr', 'account', 'analytic'],
    'data': ['security/security.xml', 'security/ir.model.access.csv', 'views/transport_views.xml'],
    'application': True,
    'installable': True,
}
