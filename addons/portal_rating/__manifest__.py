# Part of Odoo. See LICENSE file for full copyright and licensing details.

{
    'name': 'Portal Rating',
    'category': 'Services',
    'description': """
Bridge module adding rating capabilities on portal. It includes notably
inclusion of rating directly within the customer portal discuss widget.
        """,
    'depends': [
        'portal',
        'rating',
    ],
    'data': [
        'views/rating_rating_views.xml',
        'views/portal_templates.xml',
        'views/rating_templates.xml',
    ],
    'auto_install': True,
    'assets': {
        "web.assets_backend": [
            "portal_rating/static/src/core/common/**/*",
        ],
        "mail.assets_public": [
            "portal_rating/static/src/core/common/**/*",
        ],
        "im_livechat.assets_embed_core": [
            "portal_rating/static/src/core/common/**/*",
        ],
        "portal.assets_chatter_helpers": [
            "portal_rating/static/src/core/common/**/*",
        ],
        'web.assets_frontend': [
            'portal_rating/static/src/scss/portal_rating.css',
            'portal_rating/static/src/xml/portal_chatter.xml',
            'portal_rating/static/src/interactions/**/*',
            'portal_rating/static/src/xml/portal_rating_composer.xml',
            'portal_rating/static/src/xml/portal_tools.xml',
        ],
        'web.assets_unit_tests_setup': [
            'portal_rating/static/src/interactions/**/*',
            'portal_rating/static/src/xml/**/*',
        ],
        'portal.assets_chatter': [
            'portal_rating/static/src/chatter/portal/**/*',
            ('remove', 'portal.assets_chatter_composer'),
        ],
        'portal.assets_chatter_composer': [
            'portal_rating/static/src/chatter/portal/composer_patch.js',
        ],
        'portal.assets_chatter_style': [
            'portal_rating/static/src/scss/portal_rating.css',
        ]
    },
    'author': 'Odoo S.A.',
    'license': 'LGPL-3',
}
