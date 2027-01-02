{
    'name': 'MG-MMS Maritime Control Center',
    'version': '19.0.1.0.0',
    'author': 'Majestic Global',
    'summary': 'Live company-scoped maritime foundation workspace',
    'license': 'LGPL-3',
    'depends': ['mg_maritime_core', 'web'],
    'data': ['views/dashboard_views.xml'],
    'assets': {
        'web.assets_backend': [
            'mg_maritime_dashboard/static/src/control_center.js',
            'mg_maritime_dashboard/static/src/control_center.xml',
            'mg_maritime_dashboard/static/src/control_center.scss',
        ],
    },
    'installable': True,
}
