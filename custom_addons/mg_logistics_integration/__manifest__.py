{
    "name": "MG Logistics Integration",
    "summary": "Transactional outbox with an explicitly simulated adapter",
    "version": "19.0.1.0.0",
    "license": "LGPL-3",
    "author": "MG Logistics",
    "category": "Services/Logistics",
    "depends": ["mg_logistics_core"],
    "data": [
        "security/security.xml",
        "security/ir.model.access.csv",
        "data/cron.xml",
        "views/integration_views.xml",
    ],
    "installable": True,
    "application": False,
}
