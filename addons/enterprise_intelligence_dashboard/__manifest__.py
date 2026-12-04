{
    "name": "Enterprise Intelligence Command Center",
    "summary": "Live native Spreadsheet command center for Odoo 19",
    "version": "19.0.1.1.1",
    "description": "Server addon for Odoo.sh or on-premise Odoo 19. Deploy the extracted module through Git/addons_path, then install from Apps. The Apps ZIP importer does not load this addon's Python models or data/files JSON resources.",
    "category": "Productivity/Dashboard",
    "license": "LGPL-3",
    "author": "Enterprise Intelligence",
    "depends": ["spreadsheet_dashboard", "sale_management", "purchase_stock", "stock_account"],
    "data": ["security/groups.xml", "data/dashboards.xml", "views/menu.xml"],
    "assets": {
        "web.assets_backend": [
            "enterprise_intelligence_dashboard/static/src/action_loader.js",
            "enterprise_intelligence_dashboard/static/src/command_center.scss",
            "enterprise_intelligence_dashboard/static/src/reference_board.scss",
        ],
        "spreadsheet.o_spreadsheet": [
            "enterprise_intelligence_dashboard/static/src/scorecard_drilldown.js",
            "enterprise_intelligence_dashboard/static/src/reference_board.js",
            "enterprise_intelligence_dashboard/static/src/reference_board.xml",
            "enterprise_intelligence_dashboard/static/src/command_center.js",
            "enterprise_intelligence_dashboard/static/src/command_center.xml",
        ],
        "web.assets_unit_tests": [
            "enterprise_intelligence_dashboard/static/tests/**/*.test.js",
        ],
    },
    "application": True,
    "installable": True,
}
