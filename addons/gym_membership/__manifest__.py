{
    "name": "Gym Membership",
    "summary": "Manage gym membership plans and members",
    "version": "1.0",
    "category": "Services",
    "license": "LGPL-3",
    "depends": ["base", "portal"],
    "data": [
        "security/gym_membership_security.xml",
        "security/ir.model.access.csv",
        "data/gym_membership_data.xml",
        "views/gym_membership_views.xml",
        "data/portal_entry_data.xml",
        "views/portal_templates.xml",
    ],
    "application": True,
    "installable": True,
}
