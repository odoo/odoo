{
    'name': 'MG-MMS 19 Maritime Foundation',
    'version': '19.0.1.1.0',
    'author': 'Majestic Global',
    'license': 'LGPL-3',
    'summary': 'Company profiles, maritime references and General Cargo vessel masters',
    'depends': ['mg_logistics_core', 'mg_logistics_approval', 'mg_vessel', 'mg_voyage'],
    'data': [
        'security/ir.model.access.csv', 'security/rules.xml',
        'views/master_views.xml', 'views/vessel_views.xml', 'views/menus.xml',
    ],
    'installable': True,
    'application': True,
}
