{
    'author': 'MG Logistics',
    'name': 'MG Voyage Operations', 'version': '19.0.1.4.0', 'license': 'LGPL-3',
    'summary': 'Approval-controlled voyages, readiness and multimodal cargo allocation',
    'depends': ['mg_logistics_approval', 'mg_vessel', 'mg_shipment'],
    'data': ['security/ir.model.access.csv', 'security/rules.xml', 'data/sequence.xml', 'views/voyage_views.xml', 'views/sp05_views.xml', 'views/port_call_views.xml', 'views/operation_views.xml'],
    'application': True, 'installable': True,
}
