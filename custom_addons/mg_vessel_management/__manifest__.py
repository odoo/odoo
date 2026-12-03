{
    'name': 'MG-MMS Vessel 360 and Management Agreements',
    'summary': 'Versioned vessel responsibilities and native operational drilldowns',
    'version': '19.0.3.0.0',
    'author': 'Majestic Global',
    'license': 'LGPL-3',
    'category': 'Operations/Maritime',
    'depends': ['mg_maritime_governance', 'mg_maritime_security'],
    'data': ['security/groups.xml', 'security/ir.model.access.csv', 'security/rules.xml',
             'views/agreement_views.xml', 'views/vessel_views.xml', 'views/amendment_views.xml'],
    'assets': {'web.assets_backend': ['mg_vessel_management/static/src/scss/vessel_360.scss']},
    'installable': True,
}
