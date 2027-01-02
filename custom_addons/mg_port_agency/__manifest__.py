{
    'name': 'MG-MMS Port and Agency Operations',
    'summary': 'Native port appointments, PDA/FDA approvals and accounting references',
    'version': '19.0.7.0.0',
    'author': 'Majestic Global',
    'license': 'LGPL-3',
    'category': 'Operations/Maritime',
    'depends': ['mg_general_cargo', 'account', 'purchase'],
    'data': ['security/groups.xml', 'security/ir.model.access.csv', 'security/rules.xml',
             'data/sequences.xml', 'views/agency_views.xml', 'views/events.xml'],
    'installable': True,
}
