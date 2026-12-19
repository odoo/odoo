# Part of Odoo. See LICENSE file for full copyright and licensing details.

{
    'name': 'Warnings',
    'category': 'Hidden/Tools',
    'summary': 'Configurable checks whose issues are shown on the records to fix',
    'description': """
Configurable warnings
=====================
A warning checks the records of a model with a domain and/or Python code. The issues it
finds are shown, with a button to fix them, on the records of the models displaying the
warning (see ``warning.display.mixin``). An issue can block the record showing it.
""",
    'depends': ['mail'],
    'data': [
        'security/ir.access.csv',
        'views/warning_warning_views.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'warning/static/src/**/*',
        ],
    },
    'author': 'Odoo S.A.',
    'license': 'LGPL-3',
}
