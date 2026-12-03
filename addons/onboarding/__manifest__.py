# Part of Odoo. See LICENSE file for full copyright and licensing details.

{
    'name': 'Onboarding Toolbox',
    'version': '1.2',
    'category': 'Hidden',
    'sequence': 9001,
    'description': """
This module allows to manage onboardings and their progress
================================================================================
    """,
    'depends': ['web'],
    'data': [
        'views/onboarding_templates.xml',
        'views/onboarding_views.xml',
        'views/onboarding_menus.xml',
        'security/ir.access.csv',
    ],
    'assets': {
        'web.assets_backend': [
            'onboarding/static/src/**/*',
            # Don't include dark mode files in light mode
            ('remove', 'onboarding/static/src/**/*.dark.css'),
        ],
        'web.assets_web_dark': [
            'onboarding/static/src/**/*.dark.css',
        ],
    },
    'author': 'Odoo S.A.',
    'license': 'LGPL-3',
}
