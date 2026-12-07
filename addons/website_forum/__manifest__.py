# Part of Odoo. See LICENSE file for full copyright and licensing details.


{
    'name': 'Forum',
    'category': 'Website/Website',
    'sequence': 265,
    'summary': 'Manage a forum with FAQ and Q&A',
    'version': '1.2',
    'description': """
Ask questions, get answers, no distractions
        """,
    'website': 'https://www.odoo.com/app/forum',
    'depends': [
        'auth_signup',
        'website_mail',
        'website_profile',
    ],
    'data': [
        'data/ir_config_parameter_data.xml',
        'data/forum_forum_template_faq.xml',
        'data/forum_forum_data.xml',
        'data/forum_post_reason_data.xml',
        'data/ir_actions_data.xml',
        'data/mail_message_subtype_data.xml',
        'data/mail_templates.xml',
        'data/website_menu_data.xml',
        'data/website_forum_tour.xml',

        'views/forum_post_views.xml',
        'views/forum_post_reason_views.xml',
        'views/forum_tag_views.xml',
        'views/forum_forum_views.xml',
        'views/gamification_karma_tracking_views.xml',
        'views/forum_menus.xml',

        'views/base_contact_templates.xml',
        'views/forum_forum_templates.xml',
        'views/forum_forum_templates_follow.xml',
        'views/forum_forum_templates_forum_all.xml',
        'views/forum_forum_templates_layout.xml',
        'views/forum_forum_templates_moderation.xml',
        'views/forum_forum_templates_post.xml',
        'views/forum_forum_templates_tools.xml',
        'views/website_profile_templates.xml',

        'data/gamification_badge_data_question.xml',
        'data/gamification_badge_data_answer.xml',
        'data/gamification_badge_data_participation.xml',
        'data/gamification_badge_data_moderation.xml',
        'security/ir.access.csv',
    ],
    'demo': [
        'data/forum_tag_demo.xml',
        'data/forum_post_demo.xml',
    ],
    'assets': {
        'website.assets_editor': [
            'website_forum/static/src/js/systray_items/*.js',
        ],
        'web.assets_tests': [
            'website_forum/static/tests/**/*',
            ('remove', 'website_forum/static/tests/interactions/**/*'),
        ],
        'web.assets_backend': [
            'website_forum/static/src/js/tours/website_forum.js',
        ],
        'web_tour.frontend_tours': [
            'website_forum/static/src/js/tours/website_forum.js',
        ],
        'web.assets_frontend': [
            'website_forum/static/src/interactions/**/*',
            'website_forum/static/src/scss/website_forum.scss',
            'website_forum/static/src/scss/website_forum_wysiwyg.css',
            'website_forum/static/src/xml/public_templates.xml',
            'website_forum/static/src/xml/website_forum_tags_wrapper.xml',
            'website_forum/static/src/components/**/*',
            ('remove', 'website_forum/static/src/components/website_forum_wysiwyg/**/*'),
        ],
        'website_profile.assets_html_editor': [
            'website_forum/static/src/components/website_forum_wysiwyg/**/*',
            'website_forum/static/src/plugins/**/*',
        ],
        'web.assets_unit_tests': [
            'website_forum/static/tests/interactions/**/*',
        ],
        'web.assets_unit_tests_setup': [
            'website_forum/static/src/interactions/website_forum_share.js',
            'website_forum/static/src/interactions/website_forum_spam.js',
            'website_forum/static/src/interactions/website_forum.js',
            'website_forum/static/src/components/**/*',
            'website_forum/static/src/plugins/**/*',
            'website_forum/static/src/xml/public_templates.xml',
        ],
        'website.website_builder_assets': [
            'website_forum/static/src/website_builder/**/*',
        ],
        'web.assets_frontend_minimal': [
            'website_forum/static/src/interactions/loader_loading.js',
        ],
        'web.assets_frontend_lazy': [
            ('remove', 'website_forum/static/src/interactions/loader_loading.js'),
        ],
    },
    'author': 'Odoo S.A.',
    'license': 'LGPL-3',
}
