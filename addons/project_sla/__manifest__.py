{
    "name": "Project SLA",
    "version": "1.0",
    "author": "Aditya Maurya",
    "category": "Services/Project",
    "summary": "Track Service Level Agreements (First Response & Resolution) on Project Tasks",
    "depends": ["project", "resource"],
    "data": [
        "security/ir.model.access.csv",
        "views/project_sla_views.xml",
        "views/project_task_type_views.xml",
        "views/project_task_views.xml",
    ],
    "installable": True,
    "application": False,
    "license": "LGPL-3",
}
