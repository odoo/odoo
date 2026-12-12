{
    "name": "Sale Discount Approval",
    "version": "1.0",
    "category": "Sales/Sales",
    "author": "Gautam",
    "depends": ["sale", "mail"],
    "data": [
        "security/ir.model.access.csv",
        "security/sale_discount_security.xml",
        "wizard/sale_discount_reject_wizard_views.xml",
        "views/res_config_settings_views.xml",
        "views/sale_order_views.xml",
    ],
    "auto_install": True,
    "licence": "LGPL-3",
}
