{
    "name": "School Employees Integration",
    "version": "19.0.1.0.0",
    "category": "Human Resources/Education",
    "summary": "Mirrors University academic staff as HR employees",
    "author": "University Department",
    "license": "LGPL-3",
    "depends": ["hr", "school_management"],
    "data": [
        "security/ir.model.access.csv",
        "views/hr_employee_views.xml",
        "views/teacher_views.xml",
        "views/menu_views.xml",
    ],
    "post_init_hook": "post_init_hook",
    "installable": True,
    "application": False,
    "auto_install": False,
}
