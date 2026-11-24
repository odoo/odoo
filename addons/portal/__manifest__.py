# Part of Odoo. See LICENSE file for full copyright and licensing details.

{
    'name': 'Customer Portal',
    'summary': 'Customer Portal',
    'sequence': 9000,
    'category': 'Hidden',
    'description': """
This module adds required base code for a fully integrated customer portal.
It contains the base controller class and base templates. Business addons
will add their specific templates and controllers to extend the customer
portal.

This module contains most code coming from Odoo v10 website_portal. Purpose
of this module is to allow the display of a customer portal without having
a dependency towards website editing and customization capabilities.""",
    'depends': [
        'auth_signup',
        'base_address_extended',
        'html_editor',
        'http_routing',
        'mail',
        'web',
    ],
    'data': [
        'data/mail_templates.xml',
        'data/portal_entry_data.xml',
        'views/address_templates.xml',
        'views/mail_templates_public.xml',
        'views/portal_templates.xml',
        'views/res_config_settings_views.xml',
        'wizard/portal_share_views.xml',
        'wizard/portal_wizard_views.xml',
        'security/ir.access.csv',
    ],
    'assets': {
        'web._assets_primary_variables': [
            'portal/static/src/scss/primary_variables.scss',
        ],
        'web._assets_frontend_helpers': [
            ('prepend', 'portal/static/src/scss/bootstrap_overridden.scss'),
        ],
        'web.assets_backend': [
            "portal/static/src/core/common/**/*",
            'portal/static/src/views/**/*',
        ],
        "mail.assets_public": [
            "portal/static/src/core/common/**/*",
        ],
        "im_livechat.assets_embed_core": [
            "portal/static/src/core/common/**/*",
        ],
        'web.assets_frontend': [
            'portal/static/src/interactions/**/*',
            'portal/static/src/scss/portal.scss',
            'portal/static/src/js/**/*',
            'portal/static/src/xml/**/*',
            'portal/static/src/signature_form/**/*',
            'portal/static/src/chatter/frontend/**/*',
        ],
        'web.assets_unit_tests_setup': [
            'portal/static/src/interactions/**/*',
            'portal/static/src/js/components/input_confirmation_dialog/*',
            'portal/static/src/xml/**/*',
        ],
        'web.assets_tests': [
            'portal/static/tests/**/*',
        ],
        "portal.assets_chatter_helpers": [
            "portal/static/src/core/common/**/*",
            "web/static/src/core/debug/*",
            "web/static/src/core/commands/command_hook.js",
            "web/static/src/core/domain_selector/**/*",
            "web/static/src/core/emoji_picker/emoji_picker.*",
            "web/static/src/core/emoji_picker/frequent_emoji_plugin.js",
            ("remove", "web/static/src/core/emoji_picker/*.dark.css"),
            "web/static/src/core/domain_selector_dialog/**/*",
            "web/static/src/core/model_field_selector/**/*",
            "web/static/src/core/record_selectors/**/*",
            "web/static/src/core/tree_editor/**/*",
            "web/static/src/model/**/*",
            "web/static/src/search/**/*",
            "web/static/src/views/utils.js",
            "web/static/src/views/fields/formatters.js",
            "web/static/src/views/fields/file_handler.*",
            "mail/static/src/model/**/*",
            # ensure core.scss before any other style
            "mail/static/src/core/common/core.scss",
            "mail/static/src/core/common/**/*",
            "mail/static/src/core/web_portal_project/**/*",
            "mail/static/src/**/common/**/*",
            "mail/static/src/chatter/web_portal_project/**/*",
            ("remove", "mail/static/src/**/*.dark.scss"),
            ("remove", "mail/static/src/**/*.dark.css"),
            "portal/static/src/chatter/portal/portal_chatter_plugin.js",
        ],
        "portal.assets_chatter": [
            ("include", "web._assets_helpers"),
            ("include", "web._assets_frontend_helpers"),
            "web/static/src/scss/pre_variables.scss",
            "web/static/lib/bootstrap/scss/_variables.scss",
            "web/static/lib/bootstrap/scss/_variables-dark.scss",
            ("include", "html_editor.assets_editor"),
            ("include", "portal.assets_chatter_helpers"),
            "portal/static/src/chatter/portal/**/*",
            "portal/static/src/chatter/portal_project/**/*",
            ("remove", "mail/static/src/**/*.scss"),
            ("remove", "mail/static/src/**/*.css"),
        ],
        "portal.assets_chatter_style": [
            ("include", "web._assets_helpers"),
            ("include", "web._assets_backend_helpers"),
            "web/static/src/scss/pre_variables.scss",
            "web/static/lib/bootstrap/scss/_variables.scss",
            "web/static/lib/bootstrap/scss/_variables-dark.scss",
            "web/static/lib/bootstrap/scss/_maps.scss",
            "portal/static/src/chatter/portal/scss/primary_variables.scss",  # to force enterprise primary color
            ("include", "web._assets_bootstrap_backend"),
            "web/static/src/scss/mimetypes.scss",
            'web/static/src/scss/ui.scss',
            'web/static/src/core/utils/text_overflow.css',
            ('include', 'web.icons_fonts'),
            "web/static/src/webclient/webclient.scss",
            "web/static/src/core/dialog/dialog.css",
            ("include", "html_editor.assets_editor"),
            "web/static/src/core/avatar/avatar.css",
            "web/static/src/core/dropdown/dropdown.css",
            "web/static/src/core/emoji_picker/**/*",
            ("remove", "web/static/src/core/emoji_picker/**/*.dark.css"),
            ("remove", "web/static/src/core/emoji_picker/emoji_data.js"),
            # ensure core.scss before any other style
            "mail/static/src/core/common/core.scss",
            "mail/static/src/core/common/**/*.scss",
            "mail/static/src/core/common/**/*.css",
            "mail/static/src/chatter/web_portal_project/**/*.css",
            ("remove", "mail/static/src/**/*.dark.scss"),
            ("remove", "mail/static/src/**/*.dark.css"),
            "portal/static/src/chatter/portal/scss/shadow.scss",
            "portal/static/src/chatter/portal/scss/portal_chatter.scss",
        ],
    },
    'author': 'Odoo S.A.',
    'license': 'LGPL-3',
}
