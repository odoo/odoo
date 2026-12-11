{
    "name": "Equipment Operations - Live Dashboard",
    "version": "19.0.1.0.0",
    "author": "Equipment Operations Project",
    "license": "LGPL-3",
    "depends": ["equipment_operations_management"],
    "data": [
        "security/security.xml",
        "security/ir.model.access.csv",
        "views/dashboard_views.xml",
    ],
    "installable": True,
    "assets": {
        "web.assets_backend": [
            "equipment_operations_dashboard/static/src/dashboard.scss"
        ]
    },
}
