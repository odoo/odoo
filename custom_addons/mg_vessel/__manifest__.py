{
    'author': 'MG Logistics',
    'name': 'MG Vessel Management', 'version': '19.0.1.0.0',
    'summary': 'Marine assets, certificates, crew assignments and operating history',
    'license': 'LGPL-3', 'depends': ['mg_logistics_core', 'maintenance', 'hr', 'analytic', 'stock'],
    'data': ['security/ir.model.access.csv', 'security/rules.xml', 'views/vessel_views.xml'],
    'application': True, 'installable': True,
}
