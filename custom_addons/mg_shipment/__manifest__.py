{
    'name': 'MG Unified Shipments',
    'version': '19.0.1.0.0',
    'summary': 'Unified multimodal shipment register and operational milestones',
    'category': 'Operations/Logistics',
    'author': 'MG Logistics',
    'license': 'LGPL-3',
    'depends': ['mg_logistics_core', 'product', 'analytic'],
    'data': ['security/ir.model.access.csv', 'security/rules.xml',
             'data/sequence.xml', 'views/shipment_views.xml'],
    'application': True,
    'installable': True,
}
