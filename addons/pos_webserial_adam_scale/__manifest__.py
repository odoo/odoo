{
    "name": "POS Web Serial Adam Equipment Scales",
    "category": "Sales/Point of Sale",
    "summary": "Connect Adam Equipment scales to the Point of Sale via Web Serial",
    "description": """
This module adds support for Adam Equipment scales connected directly to the browser.
These scales cannot be identified, so any serial device that is not recognized is
considered to be an Adam Equipment scale. Only install this module if you need it.
""",
    "depends": ["point_of_sale"],
    "author": "Odoo S.A.",
    "license": "LGPL-3",
    "assets": {
        "web.assets_backend": [
            "pos_webserial_adam_scale/static/src/**/*",
        ],
        "point_of_sale._assets_pos": [
            "pos_webserial_adam_scale/static/src/**/*",
        ],
        "web.assets_unit_tests": [
            "pos_webserial_adam_scale/static/tests/**/*",
        ],
    },
}
