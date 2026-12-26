{
    'name': 'MG-MMS Laytime and Commercial Claims',
    'version': '19.0.8.1.0',
    'license': 'LGPL-3',
    'author': 'Majestic Global',
    'category': 'Operations/Maritime',
    'depends': ['mg_maritime_documents'],
    'data': ['security/groups.xml', 'security/ir.model.access.csv', 'security/rules.xml',
             'data/sequence.xml', 'views/statement.xml', 'views/claim.xml', 'data/claim_cron.xml'],
    'installable': True,
}
